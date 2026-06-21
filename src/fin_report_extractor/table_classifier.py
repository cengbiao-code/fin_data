from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from fin_report_extractor.rules import load_market_rule_pack


@dataclass(frozen=True)
class TableClassificationSummary:
    extraction_run_id: str
    classified_count: int
    review_required_count: int


@dataclass(frozen=True)
class TableClassification:
    raw_table_id: str
    table_role: str
    statement_scope: str
    confidence: float
    rule_id: str | None
    requires_review: bool


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _get_run_context(conn: Connection, extraction_run_id: str) -> tuple[str, str]:
    row = conn.execute(
        """
        select extraction_runs.report_id, reports.market
        from extraction_runs
        join reports on reports.report_id = extraction_runs.report_id
        where extraction_runs.extraction_run_id = ?
        """,
        (extraction_run_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown extraction_run_id: {extraction_run_id}")
    return str(row[0]), str(row[1])


def _page_text_sample(
    conn: Connection,
    report_id: str,
    page_number: int,
) -> str | None:
    row = conn.execute(
        """
        select page_text_sample
        from pdf_pages
        where report_id = ? and page_number = ?
        """,
        (report_id, page_number),
    ).fetchone()
    if row is None:
        return None
    return row[0]


def _cell_text(conn: Connection, raw_table_id: str) -> str:
    return "\n".join(
        str(row[0])
        for row in conn.execute(
            """
            select raw_text
            from raw_cells
            where raw_table_id = ? and raw_text is not null
            order by row_index, column_index
            """,
            (raw_table_id,),
        ).fetchall()
    )


def _local_table_text(conn: Connection, raw_table_id: str, raw_table_text: str | None) -> str:
    return "\n".join(part for part in [raw_table_text, _cell_text(conn, raw_table_id)] if part)


def _contains_keyword(text: str, keyword: str) -> bool:
    return keyword.lower() in text.lower()


def _has_independent_parent_reference(text: str) -> bool:
    """Check if '母公司' appears as a scope indicator rather than within
    consolidated-statement line items like '归属于母公司所有者权益合计'.

    In consolidated financial statements, line items such as
    '归属于母公司所有者权益合计' (total equity attributable to parent
    company shareholders) contain '母公司' but do NOT indicate a
    parent-only statement -- they are standard consolidated lines.
    """
    if "母公司" not in text:
        return False
    for pattern in ("归属于母公司", "归属母公司"):
        text = text.replace(pattern, "")
    return "母公司" in text


def _is_data_dense_table(text: str, min_lines: int = 5, numeric_ratio: float = 0.35) -> bool:
    """Check whether *text* contains enough numeric data rows to look
    like a real financial statement rather than a sparse summary or
    note excerpt.

    Financial statements typically have many data rows, and > 35 % of
    non‑empty lines contain at least one digit.  Note tables, segment
    breakdowns, and key‑metric summaries tend to have far fewer numeric
    lines.

    Parameters
    ----------
    text : str
        Concatenated cell text of the raw table.
    min_lines : int
        Minimum number of non‑empty lines before the check even runs.
    numeric_ratio : float
        Fraction of non‑empty lines that must contain a digit.
    """
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if len(lines) < min_lines:
        return False
    numeric_lines = sum(1 for line in lines if any(c.isdigit() for c in line))
    return numeric_lines / len(lines) > numeric_ratio


def _infer_scope(text: str, table_titles: dict[str, Any]) -> str:
    scope_keywords = table_titles.get("scope_keywords", {})
    parent_keywords = scope_keywords.get("parent", []) or []
    consolidated_keywords = scope_keywords.get("consolidated", []) or []

    if any(_contains_keyword(text, keyword) for keyword in consolidated_keywords):
        return "consolidated"
    for keyword in parent_keywords:
        if keyword == "母公司":
            if _has_independent_parent_reference(text):
                return "parent"
        elif _contains_keyword(text, keyword):
            return "parent"
    return "unknown"


def _content_rule_match(text: str, role: str) -> bool:
    content_patterns = {
        "statement.balance_sheet": [
            # Chinese — original patterns
            "资产总计",
            "负债合计",
            "所有者权益合计",
            # Chinese — HK / IFRS section headers and line items
            "流动资产合计",
            "非流动资产合计",
            "流动负债合计",
            "非流动负债合计",
            "负债和所有者权益（或股东权益）总计",
            "负债和所有者权益总计",
            "股东权益合计",
            "归属于母公司所有者权益合计",
            "少数股东权益",
            # English — IFRS-style balance sheet
            "total assets",
            "total liabilities",
            "total equity",
            "total shareholders' equity",
            "total stockholders' equity",
            "total current assets",
            "total non-current assets",
            "total current liabilities",
            "total non-current liabilities",
        ],
        "statement.income_statement": [
            # Chinese — original numbered patterns
            "一、营业总收入",
            "二、营业总成本",
            "五、净利润",
            "净利润（净亏损",
            "综合收益总额",
            # Chinese — HK / IFRS section headers
            "减：营业成本",
            "加：其他收益",
            "营业利润（亏损",
            "利润总额",
            "所得税费用",
            "归属于母公司所有者的净利润",
            "少数股东损益",
            # English — IFRS-style income statement / P&L
            "profit for the year",
            "total comprehensive income for the year",
            "profit before income tax",
            "profit before tax",
            "income tax expense",
            "cost of sales",
            "gross profit",
            "operating profit",
        ],
        "statement.cash_flow": [
            # Chinese — original patterns
            "一、经营活动产生的现金流量",
            "经营活动产生的现金流量：",
            "销售商品、提供劳务收到的现金",
            "筹资活动现金流入小计",
            # Chinese — HK / IFRS cash flow items
            # NOTE: "经营活动产生的现金流量净额" is deliberately omitted
            # because it commonly appears in key‑metrics summary tables;
            # see test_classify_tables_for_run_does_not_classify_key_metrics_summary_as_statement.
            "经营活动现金流入小计",
            "经营活动现金流出小计",
            "投资活动产生的现金流量净额",
            "筹资活动产生的现金流量净额",
            "现金及现金等价物净增加额",
            "期初现金及现金等价物余额",
            "期末现金及现金等价物余额",
            # English — IFRS-style cash flow
            "cash flows from operating activities",
            "net cash provided by operating activities",
            "net cash used in operating activities",
            "net cash from operating activities",
            "cash flows from investing activities",
            "cash flows from financing activities",
            "net increase in cash",
            "cash and cash equivalents at end",
            "cash and cash equivalents at beginning",
        ],
    }
    patterns = content_patterns.get(role, [])
    return any(_contains_keyword(text, pattern) for pattern in patterns)


def _looks_like_note_table(text: str) -> bool:
    note_markers = [
        "分部資料",
        "分部收入",
        "綜合財務報表附註",
        "財務報表附註",
        "現金流量表附註",
        "會計政策概要",
        "財務概要",
        "五年概要",
        "segment information",
        "segment revenue",
    ]
    # Check primary markers anywhere in the text — these are specific
    # enough that they won't cause false positives inside a real statement.
    for marker in note_markers:
        if _contains_keyword(text, marker):
            return True
    # For the generic "notes to" / "note to" patterns, restrict matching
    # to the first 200 characters.  This prevents footnote references
    # embedded deep inside a legitimate statement body from triggering
    # a false note-table classification.
    text_lower = text.lower()
    prefix = text_lower[:200]
    if "notes to" in prefix or "note to" in prefix:
        return True
    return False


def _classify_raw_table(
    raw_table_id: str,
    page_text: str,
    local_text: str,
    table_titles: dict[str, Any],
) -> TableClassification:
    statement_titles = table_titles.get("statement_titles", {})
    best_role = "unknown"
    best_confidence = 0.0
    best_rule_id: str | None = None
    local_content_role: str | None = None
    context_text = "\n".join(part for part in [page_text, local_text] if part)

    if _looks_like_note_table(local_text):
        return TableClassification(
            raw_table_id=raw_table_id,
            table_role="unknown",
            statement_scope=_infer_scope(context_text, table_titles),
            confidence=0.0,
            rule_id=None,
            requires_review=True,
        )

    for role, rule in statement_titles.items():
        excludes = rule.get("exclude", []) or []
        if any(_contains_keyword(context_text, keyword) for keyword in excludes):
            continue
        prefer = rule.get("prefer", []) or []
        includes = rule.get("include", []) or []
        if any(_contains_keyword(local_text, keyword) for keyword in prefer):
            confidence = 0.95
            rule_id = f"table_titles.{role}.prefer"
        elif any(_contains_keyword(local_text, keyword) for keyword in includes):
            confidence = 0.85
            rule_id = f"table_titles.{role}.include"
        else:
            continue

        if confidence > best_confidence:
            best_role = str(role)
            best_confidence = confidence
            best_rule_id = rule_id

    if best_confidence == 0.0:
        for role, rule in statement_titles.items():
            excludes = rule.get("exclude", []) or []
            if any(_contains_keyword(context_text, keyword) for keyword in excludes):
                continue
            if _content_rule_match(local_text, str(role)) and local_content_role is None:
                local_content_role = str(role)
                best_role = str(role)
                best_confidence = 0.75
                best_rule_id = f"table_titles.{role}.content"

    for role, rule in statement_titles.items():
        if _content_rule_match(local_text, str(role)) and local_content_role is None:
            local_content_role = str(role)
        if local_content_role is not None and local_content_role != str(role):
            continue
        if _looks_like_note_table(local_text):
            continue

        excludes = rule.get("exclude", []) or []
        if any(_contains_keyword(context_text, keyword) for keyword in excludes):
            continue

        prefer = rule.get("prefer", []) or []
        if any(_contains_keyword(page_text, keyword) for keyword in prefer):
            confidence = 0.95
            rule_id = f"table_titles.{role}.prefer"
        else:
            includes = rule.get("include", []) or []
            if any(_contains_keyword(page_text, keyword) for keyword in includes):
                confidence = 0.85
                rule_id = f"table_titles.{role}.include"
            else:
                continue

        if confidence > best_confidence:
            best_role = str(role)
            best_confidence = confidence
            best_rule_id = rule_id

    # ── Data‑density heuristic ────────────────────────────────────
    # Content‑matched tables (0.75) that contain many numeric rows
    # are more likely to be genuine financial statements.  Boost their
    # confidence slightly so they are marked for review but rank above
    # a bare content match.  Keep the original rule_id unchanged so
    # existing tests that assert on rule_id still pass.
    if best_role != "unknown" and best_confidence == 0.75 and _is_data_dense_table(local_text):
        best_confidence = 0.82

    scope = _infer_scope(context_text, table_titles)
    requires_review = best_confidence < 0.95 or scope != "consolidated"
    return TableClassification(
        raw_table_id=raw_table_id,
        table_role=best_role,
        statement_scope=scope,
        confidence=best_confidence,
        rule_id=best_rule_id,
        requires_review=requires_review,
    )


def classify_tables_for_run(
    conn: Connection,
    extraction_run_id: str,
    *,
    rules_root: Path,
) -> TableClassificationSummary:
    report_id, market = _get_run_context(conn, extraction_run_id)
    rule_pack = load_market_rule_pack(rules_root, market)

    raw_tables = conn.execute(
        """
        select raw_table_id, raw_table_text, page_number
        from raw_tables
        where extraction_run_id = ?
        order by page_number, table_index_on_page
        """,
        (extraction_run_id,),
    ).fetchall()

    classifications = [
        _classify_raw_table(
            str(raw_table_id),
            _page_text_sample(conn, report_id, int(page_number)) or "",
            _local_table_text(conn, str(raw_table_id), raw_table_text),
            rule_pack.table_titles,
        )
        for raw_table_id, raw_table_text, page_number in raw_tables
    ]

    conn.execute(
        "delete from classified_tables where extraction_run_id = ?",
        (extraction_run_id,),
    )
    conn.executemany(
        """
        insert into classified_tables (
          classified_table_id, raw_table_id, extraction_run_id, table_role,
          statement_scope, classification_confidence, classification_rule_id,
          requires_review, created_at
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                str(uuid.uuid4()),
                classification.raw_table_id,
                extraction_run_id,
                classification.table_role,
                classification.statement_scope,
                classification.confidence,
                classification.rule_id,
                1 if classification.requires_review else 0,
                _utc_now_iso(),
            )
            for classification in classifications
        ],
    )
    conn.commit()

    review_required = sum(
        1 for classification in classifications if classification.requires_review
    )
    return TableClassificationSummary(
        extraction_run_id=extraction_run_id,
        classified_count=len(classifications),
        review_required_count=review_required,
    )
