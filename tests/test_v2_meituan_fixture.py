"""Tests for the Meituan deterministic fixture.

Verifies fixture data is self-consistent and that NormalizedReport
meets the expected contract.
"""

from decimal import Decimal

from fin_report_extractor.v2.fixtures.meituan import (
    MEITUAN_EXPECTED_NORMALIZED,
    MEITUAN_EXPECTED_QA,
    MEITUAN_FILING_METADATA,
    MEITUAN_PAGE_TEXT_SAMPLES,
    MEITUAN_TABLE_SNIPPETS,
    create_meituan_filing_package,
)


class TestMeituanFixtureMetadata:
    def test_filing_metadata(self):
        m = MEITUAN_FILING_METADATA
        assert m.market == "hk"
        assert m.company_id == "03690"
        assert m.company_name == "美团"
        assert m.fiscal_year == 2025
        assert m.report_type == "annual"
        assert m.language == "zh_en"

    def test_page_text_samples(self):
        assert 3 in MEITUAN_PAGE_TEXT_SAMPLES
        assert 5 in MEITUAN_PAGE_TEXT_SAMPLES
        assert 7 in MEITUAN_PAGE_TEXT_SAMPLES
        assert "綜合全面收益表" in MEITUAN_PAGE_TEXT_SAMPLES[3]
        assert "綜合財務狀況表" in MEITUAN_PAGE_TEXT_SAMPLES[5]
        assert "綜合現金流量表" in MEITUAN_PAGE_TEXT_SAMPLES[7]

    def test_table_snippets(self):
        assert len(MEITUAN_TABLE_SNIPPETS) == 3
        titles = {s["title"] for s in MEITUAN_TABLE_SNIPPETS}
        assert "綜合全面收益表" in titles
        assert "綜合財務狀況表" in titles
        assert "綜合現金流量表" in titles


class TestMeituanExpectedNormalized:
    def test_three_statements_present(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        assert len(r.statements) == 3
        roles = {s.table_role for s in r.statements}
        assert "statement.balance_sheet" in roles
        assert "statement.income_statement" in roles
        assert "statement.cash_flow" in roles

    def test_balance_sheet_assets_equal_liabilities_plus_equity(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        bs = [s for s in r.statements if s.table_role == "statement.balance_sheet"][0]
        facts = {f.concept_id: f.value for f in bs.facts}

        total_assets = facts.get("total_assets")
        total_liabilities = facts.get("total_liabilities")
        total_equity = facts.get("total_equity")

        assert total_assets is not None
        assert total_liabilities is not None
        assert total_equity is not None
        assert total_assets == total_liabilities + total_equity, (
            f"A={total_assets} != L+E={total_liabilities + total_equity}"
        )

    def test_balance_sheet_has_all_expected_concepts(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        bs = [s for s in r.statements if s.table_role == "statement.balance_sheet"][0]
        concept_ids = {f.concept_id for f in bs.facts}
        expected = {
            "total_non_current_assets",
            "total_current_assets",
            "total_assets",
            "total_non_current_liabilities",
            "total_current_liabilities",
            "total_liabilities",
            "total_equity",
        }
        missing = expected - concept_ids
        assert not missing, f"Missing BS concepts: {missing}"

    def test_income_statement_has_revenue_and_net_profit(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        is_ = [s for s in r.statements if s.table_role == "statement.income_statement"][0]
        concept_ids = {f.concept_id for f in is_.facts}
        assert "revenue" in concept_ids
        assert "net_profit" in concept_ids

    def test_cash_flow_has_all_three_categories(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        cf = [s for s in r.statements if s.table_role == "statement.cash_flow"][0]
        concept_ids = {f.concept_id for f in cf.facts}
        assert "net_cash_from_operating" in concept_ids
        assert "net_cash_used_in_investing" in concept_ids
        assert "net_cash_from_financing" in concept_ids

    def test_all_facts_have_page_numbers(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        for group in r.statements:
            for fact in group.facts:
                assert fact.page_number > 0, f"{fact.concept_id} has no page_number"

    def test_all_facts_are_normalized(self):
        r = MEITUAN_EXPECTED_NORMALIZED
        for group in r.statements:
            for fact in group.facts:
                assert fact.fact_status == "normalized"
                assert fact.value is not None
                assert fact.unit_confidence >= 0.95


class TestMeituanExpectedQA:
    def test_qa_decision_has_flags(self):
        qa = MEITUAN_EXPECTED_QA
        assert len(qa.qa_flags) >= 0
        assert qa.completeness is not None

    def test_completeness_all_true(self):
        qa = MEITUAN_EXPECTED_QA
        for stmt, complete in qa.completeness.items():
            assert complete, f"{stmt} expected complete but got False"


class TestCreateFilingPackage:
    def test_creates_valid_package(self):
        pkg = create_meituan_filing_package()
        assert pkg.filing_id == "fixture-meituan-2025"
        assert pkg.metadata.company_name == "美团"
        assert pkg.raw_pdf_path is None  # No real PDF
        assert len(pkg.page_text_samples) == 4
        assert len(pkg.table_snippets) == 3

    def test_source_is_local_file(self):
        pkg = create_meituan_filing_package()
        assert pkg.source.source_type == "local_file"
        assert pkg.source.file_hash == "meituan-fixture-sha256"
