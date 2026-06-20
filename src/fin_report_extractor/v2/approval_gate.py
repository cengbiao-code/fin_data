"""#17 — Statement approval gate with QA flags.

Reads a ``NormalizedReport`` (already built from extracted facts)
and an open SQLite connection, then returns an ``ApprovalDecision``
with completeness checks per statement and validation-failure mapping.

This consolidates two concerns that were previously scattered:

1. **Concept completeness** — adapted from
   ``statement_workbook._check_completeness()``.
2. **Validation results** — reads from ``validation_results`` and maps
   failures/successes onto the report's statements.
"""

from __future__ import annotations

from sqlite3 import Connection
from typing import Any

from fin_report_extractor.v2.contracts import (
    ApprovalDecision,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
    QAFlag,
)

# ─────────────────────────────────────────────────────────────────────
#  Completeness templates  (from statement_workbook)
# ─────────────────────────────────────────────────────────────────────

_REQUIRED_STATEMENT_ROLES = [
    "statement.balance_sheet",
    "statement.income_statement",
    "statement.cash_flow",
]

_STATEMENT_SHEET_NAMES = {
    "statement.balance_sheet": "balance_sheet",
    "statement.income_statement": "income_statement",
    "statement.cash_flow": "cash_flow",
}

_REQUIRED_LABEL_PATTERNS_BY_MARKET: dict[str, dict[str, list[list[str]]]] = {
    "a_share": {
        "statement.balance_sheet": [
            ["资产总计"],
            ["负债合计"],
            ["所有者权益合计", "股东权益合计", "负债和所有者权益总计"],
        ],
        "statement.income_statement": [
            ["一、营业总收入", "营业总收入"],
            ["五、净利润", "净利润（净亏损", "净利润"],
            ["综合收益总额"],
        ],
        "statement.cash_flow": [
            ["一、经营活动产生的现金流量", "经营活动产生的现金流量"],
            ["二、投资活动产生的现金流量", "投资活动产生的现金流量"],
            ["三、筹资活动产生的现金流量", "筹资活动产生的现金流量"],
        ],
    },
    "hk": {
        "statement.balance_sheet": [
            ["资产总计", "總計", "assets"],
            ["负债合计", "負債總計", "total liabilities"],
        ],
        "statement.income_statement": [
            ["收入", "收益", "revenue"],
            ["年内溢利", "年內利润", "净利润", "net profit", "net loss"],
        ],
        "statement.cash_flow": [
            ["经营活动", "經營活動", "operating"],
            ["投资活动", "投資活動", "investing"],
            ["融资活动", "融資活動", "籌資活動", "financing"],
        ],
    },
    "us": {
        "statement.balance_sheet": [
            ["total assets", "total current assets"],
            ["total liabilities", "total current liabilities"],
            ["total equity", "total stockholders"],
        ],
        "statement.income_statement": [
            ["revenue", "net revenue", "total revenue"],
            ["net income", "net earnings", "net loss"],
        ],
        "statement.cash_flow": [
            ["operating", "operating activities"],
            ["investing", "investing activities"],
            ["financing", "financing activities"],
        ],
    },
}


def run_approval_gate(
    conn: Connection,
    report: NormalizedReport,
    *,
    market: str | None = None,
) -> ApprovalDecision:
    """Produce an ``ApprovalDecision`` from a ``NormalizedReport``.

    Parameters
    ----------
    conn:
        Open SQLite audit-database connection (for validation results).
    report:
        The normalised report to evaluate.
    market:
        Market key for completeness pattern selection.  Falls back to
        ``report.filing.market``.
    """
    market = market or report.filing.market
    required_patterns = _REQUIRED_LABEL_PATTERNS_BY_MARKET.get(
        market,
        _REQUIRED_LABEL_PATTERNS_BY_MARKET["a_share"],
    )

    flags: list[QAFlag] = []

    # ── 1. Completeness per statement ────────────────────────────────
    statement_map: dict[str, NormalizedStatementGroup] = {
        s.table_role: s for s in report.statements
    }
    completeness: dict[str, bool] = {}

    for role in _REQUIRED_STATEMENT_ROLES:
        group = statement_map.get(role)
        if group is None:
            completeness[_STATEMENT_SHEET_NAMES.get(role, role)] = False
            flags.append(
                QAFlag(
                    severity="error",
                    category="missing_statement",
                    message=f"Missing statement: {_STATEMENT_SHEET_NAMES.get(role, role)}",
                    statement_type=role,
                )
            )
            continue

        all_concepts = {f.concept_id for f in group.facts}
        label_texts = [f.raw_label for f in group.facts]
        missing_groups: list[str] = []

        for pattern_group in required_patterns.get(role, []):
            matched = any(
                _label_matches_any(text, pattern_group)
                for text in label_texts
            )
            if not matched:
                patterns_str = " / ".join(pattern_group)
                missing_groups.append(patterns_str)
                flags.append(
                    QAFlag(
                        severity="error",
                        category="missing_concept",
                        message=(
                            f"{_STATEMENT_SHEET_NAMES.get(role, role)} "
                            f"missing: {patterns_str}"
                        ),
                        statement_type=role,
                        involved_concepts=pattern_group,
                    )
                )

        completeness[_STATEMENT_SHEET_NAMES.get(role, role)] = (
            len(missing_groups) == 0
        )

    # ── 2. Validation results ────────────────────────────────────────
    val_rows = conn.execute(
        """
        select rule_id, rule_name, severity, status, message
        from validation_results
        where extraction_run_id = ?
        """,
        (report.extraction_run_id,),
    ).fetchall()

    for row in val_rows:
        val_status = str(row[3])
        if val_status in ("failed",):
            flags.append(
                QAFlag(
                    severity="error",
                    category="validation_failure",
                    message=str(row[4] or ""),
                    statement_type=_find_role_for_rule(
                        str(row[0]),
                        statement_map,
                    ),
                )
            )
        elif val_status in (
            "verified_with_rounding",
            "blocked_unit_unknown",
            "requires_manual_review",
        ):
            flags.append(
                QAFlag(
                    severity="warning",
                    category=f"validation_{val_status}",
                    message=str(row[4] or ""),
                    statement_type=_find_role_for_rule(
                        str(row[0]),
                        statement_map,
                    ),
                )
            )

    # ── 3. Derive final status ───────────────────────────────────────
    errors = [f for f in flags if f.severity == "error"]
    warnings = [f for f in flags if f.severity == "warning"]

    if not errors and not warnings:
        status: str = "approved"
    elif not errors:
        status = "approved"
    else:
        status = "needs_review"

    return ApprovalDecision(
        status=status,  # type: ignore[arg-type]
        qa_flags=flags,
        completeness=completeness,
    )


# ─────────────────────────────────────────────────────────────────────
#  Internal helpers
# ─────────────────────────────────────────────────────────────────────


def _label_matches_any(text: str, patterns: list[str]) -> bool:
    """Check if *text* matches any pattern in the group.

    Tries exact match first (case-insensitive), then substring match
    (for compound HK labels like 經營活動（所用）╱所得).
    """
    t = text.strip().lower()
    for p in patterns:
        if t == p.strip().lower():
            return True
    for p in patterns:
        if p.strip().lower() in t:
            return True
    return False


def _find_role_for_rule(
    rule_id: str,
    statement_map: dict[str, Any],
) -> str | None:
    """Heuristic: map a validation rule to a statement role.

    Currently only one rule (balance-sheet A=L+E), so we hard-code
    the mapping.  Expand when more rules are added.
    """
    if "equity" in rule_id or "balance" in rule_id:
        return "statement.balance_sheet"
    return None
