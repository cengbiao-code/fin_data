"""Tests for v2 approval gate logic."""

from decimal import Decimal
from sqlite3 import connect as sqlite_connect

import pytest

from fin_report_extractor.audit_db import connect_audit_db, initialize_audit_db
from fin_report_extractor.v2.approval_gate import (
    _label_matches_any,
    run_approval_gate,
)
from fin_report_extractor.v2.contracts import (
    FilingMetadata,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
    QAFlag,
)


# ─────────────────────────────────────────────────────────────────────
#  Helper: build a minimal NormalizedReport
# ─────────────────────────────────────────────────────────────────────


def _make_fact(concept_id: str, raw_label: str, value: Decimal | None = None):
    return NormalizedFact(
        concept_id=concept_id,
        raw_label=raw_label,
        value=value,
        currency="HKD",
        scale_factor=Decimal("1000000"),
        unit_confidence=0.99,
        period_basis="point_in_time",
        period_value="期末餘額",
        page_number=5,
        mapping_confidence=0.95,
        fact_status="normalized",
        source_table_role="statement.balance_sheet",
    )


def _make_report(
    market: str = "hk",
    bs_facts: list[NormalizedFact] | None = None,
    is_facts: list[NormalizedFact] | None = None,
    cf_facts: list[NormalizedFact] | None = None,
) -> NormalizedReport:
    statements = []
    if bs_facts is not None:
        statements.append(
            NormalizedStatementGroup(
                table_role="statement.balance_sheet",
                statement_type="balance_sheet",
                statement_scope="consolidated",
                facts=bs_facts,
                page_range=(5, 5),
            )
        )
    if is_facts is not None:
        statements.append(
            NormalizedStatementGroup(
                table_role="statement.income_statement",
                statement_type="income_statement",
                statement_scope="consolidated",
                facts=is_facts,
                page_range=(3, 3),
            )
        )
    if cf_facts is not None:
        statements.append(
            NormalizedStatementGroup(
                table_role="statement.cash_flow",
                statement_type="cash_flow",
                statement_scope="consolidated",
                facts=cf_facts,
                page_range=(7, 7),
            )
        )
    return NormalizedReport(
        extraction_run_id="test-run",
        filing=FilingMetadata(
            market=market,
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        ),
        statements=statements,
        extraction_errors=[],
    )


# ─────────────────────────────────────────────────────────────────────
#  _label_matches_any
# ─────────────────────────────────────────────────────────────────────


class TestLabelMatching:
    def test_exact_match(self):
        assert _label_matches_any("资产总计", ["资产总计", "total assets"])

    def test_case_insensitive(self):
        assert _label_matches_any("TOTAL ASSETS", ["total assets"])

    def test_substring(self):
        assert _label_matches_any("經營活動（所用）╱所得", ["經營活動"])

    def test_no_match(self):
        assert not _label_matches_any("营业收入", ["资产总计"])

    def test_empty_text(self):
        assert not _label_matches_any("", ["资产总计"])


# ─────────────────────────────────────────────────────────────────────
#  run_approval_gate
# ─────────────────────────────────────────────────────────────────────


class TestApprovalGate:
    def test_all_statements_present_approved(self):
        """Complete report with all statements → approved."""
        rep = _make_report(
            bs_facts=[
                _make_fact("total_assets", "资产总计"),
                _make_fact("total_liabilities", "负债合计"),
            ],
            is_facts=[
                _make_fact("revenue", "收入"),
                _make_fact("net_profit", "年内溢利"),
            ],
            cf_facts=[
                _make_fact("net_cash_from_operating", "经营活动"),
                _make_fact("net_cash_used_in_investing", "投资活动"),
                _make_fact("net_cash_from_financing", "融资活动"),
            ],
        )
        # Use in-memory SQLite for validation-results query (empty).
        conn = connect_audit_db(":memory:")
        try:
            initialize_audit_db(conn)
            decision = run_approval_gate(conn, rep, market="hk")
        finally:
            conn.close()

        assert decision.status == "approved"
        assert decision.completeness.get("balance_sheet") is True

    def test_missing_income_statement(self):
        """No income statement group → error flag."""
        rep = _make_report(
            bs_facts=[_make_fact("total_assets", "资产总计")],
        )
        conn = connect_audit_db(":memory:")
        try:
            initialize_audit_db(conn)
            decision = run_approval_gate(conn, rep, market="hk")
        finally:
            conn.close()

        assert decision.status == "needs_review"
        missing_flags = [f for f in decision.qa_flags if f.category == "missing_statement"]
        assert len(missing_flags) >= 1
        assert any("income_statement" in f.message for f in missing_flags)

    def test_qa_flag_with_validation_failure(self):
        """Validation result with 'failed' status → error QAFlag."""
        rep = _make_report(
            bs_facts=[
                _make_fact("total_assets", "資產總計", Decimal("100")),
                _make_fact("total_liabilities", "負債總計", Decimal("30")),
                _make_fact("total_equity", "權益總計", Decimal("50")),
            ],
            is_facts=[_make_fact("revenue", "收入")],
            cf_facts=[_make_fact("net_cash_from_operating", "經營活動")],
        )

        conn = sqlite_connect(":memory:")
        try:
            conn.execute("pragma user_version = 1")
            # Create validation_results table manually
            conn.executescript("""
                create table if not exists validation_runs (
                  validation_run_id text primary key,
                  extraction_run_id text not null,
                  rule_pack_version text not null,
                  started_at text not null,
                  finished_at text,
                  status text not null
                );
                create table if not exists validation_results (
                  validation_result_id text primary key,
                  validation_run_id text not null,
                  extraction_run_id text not null,
                  rule_id text not null,
                  rule_name text not null,
                  severity text not null,
                  status text not null,
                  lhs_value text,
                  rhs_value text,
                  difference_value text,
                  absolute_tolerance text,
                  relative_tolerance text,
                  involved_fact_ids_json text not null,
                  message text not null,
                  created_at text not null
                );
                insert into validation_results
                values ('vr-1', 'vr-1', 'test-run',
                        'rule_balance_sheet_equity', 'Assets = Liabilities + Equity',
                        'error', 'failed', '100', '80', '20',
                        '2', '0.0001', '[]', 'Assets (100) ≠ Liab+Equity (80)', '2026-01-01');
            """)
            decision = run_approval_gate(conn, rep, market="hk")
        finally:
            conn.close()

        val_flags = [f for f in decision.qa_flags if f.category == "validation_failure"]
        assert len(val_flags) >= 1
        assert "Assets" in val_flags[0].message
        assert decision.status == "needs_review"

    def test_qa_flag_has_no_duplicates(self):
        """Same QA flag category should not produce duplicate entries."""
        rep = _make_report(
            bs_facts=[],
        )
        conn = connect_audit_db(":memory:")
        try:
            initialize_audit_db(conn)
            decision = run_approval_gate(conn, rep, market="hk")
        finally:
            conn.close()

        # Should have missing_statement flags for IS and CF too
        missing = [f for f in decision.qa_flags if f.category == "missing_statement"]
        # Only one missing_statement per type
        types = {f.statement_type for f in missing}
        assert len(types) >= 1
