from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from fin_report_extractor.rules import load_market_rule_pack


@dataclass(frozen=True)
class FactExtractionSummary:
    extraction_run_id: str
    fact_count: int
    needs_review_count: int


@dataclass(frozen=True)
class ConceptMatch:
    concept_id: str
    confidence: float
    rule_id: str


@dataclass(frozen=True)
class UnitResolution:
    raw_unit: str | None
    currency: str | None
    scale_factor: Decimal | None
    unit_confidence: float


@dataclass(frozen=True)
class SourceTable:
    raw_table_id: str
    table_role: str
    statement_scope: str
    page_number: int
    table_index_on_page: int
    extractor_name: str
    raw_table_text: str


@dataclass(frozen=True)
class StatementGroup:
    table_role: str
    statement_scope: str
    tables: list[SourceTable]


STATEMENT_METADATA = {
    "statement.balance_sheet": ("balance_sheet", "point_in_time"),
    "statement.income_statement": ("income_statement", "cumulative"),
    "statement.cash_flow": ("cash_flow", "cumulative"),
}


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _normalize_label(value: str) -> str:
    result = " ".join(value.strip().lower().split())
    # Normalize common full-width punctuation to half-width
    # NOTE: 、 (ideographic comma / 、) is intentionally NOT converted,
    # because _concept_label_candidates relies on it for prefix-stripping regex.
    for fw, hw in [
        ("：", ":"),
        ("；", ";"),
        ("，", ","),
        ("．", "."),
        ("！", "!"),
        ("？", "?"),
        ("（", "("),
        ("）", ")"),
        ("。", "."),
    ]:
        result = result.replace(fw, hw)
    # Remove trailing punctuation that doesn't affect meaning
    result = result.rstrip(":*。．.")
    return result


def _concept_label_candidates(raw_label: str) -> list[str]:
    normalized = _normalize_label(raw_label)
    candidates = [normalized]
    without_prefix = re.sub(r"^(?:其中[:：]|[一二三四五六七八九十]+[、.．])\s*", "", normalized)
    if without_prefix != normalized:
        candidates.append(without_prefix)
    without_paren = re.sub(r"[（(].*?[）)]", "", without_prefix).strip()
    if without_paren and without_paren not in candidates:
        candidates.append(without_paren)
    # Strip trailing number suffixes like " 1", " 2" (parenthesised notes already handled above)
    without_trailing_num = re.sub(r"\s+\d+$", "", without_paren).strip()
    if without_trailing_num and without_trailing_num not in candidates:
        candidates.append(without_trailing_num)
    return candidates


def _match_concept(raw_label: str, concept_aliases: dict[str, Any]) -> ConceptMatch | None:
    candidates = set(_concept_label_candidates(raw_label))
    for concept_id, rule in concept_aliases.get("concepts", {}).items():
        for alias in rule.get("aliases", []) or []:
            if _normalize_label(str(alias)) in candidates:
                return ConceptMatch(
                    concept_id=str(concept_id),
                    confidence=float(rule.get("confidence", 0.0)),
                    rule_id=f"concept_aliases.{concept_id}",
                )
    return None


def _contains_pattern(text: str, pattern: str) -> bool:
    return pattern.lower() in text.lower()


def _resolve_unit(text: str, unit_patterns: dict[str, Any], *, market: str) -> UnitResolution:
    currency = None
    raw_currency_pattern = None
    for currency_code, patterns in unit_patterns.get("currency_patterns", {}).items():
        for pattern in patterns or []:
            if _contains_pattern(text, str(pattern)):
                currency = str(currency_code)
                raw_currency_pattern = str(pattern)
                break
        if currency is not None:
            break

    scale_factor = None
    raw_scale_pattern = None
    for scale, patterns in unit_patterns.get("scale_patterns", {}).items():
        for pattern in patterns or []:
            if _contains_pattern(text, str(pattern)):
                scale_factor = Decimal(str(scale))
                raw_scale_pattern = str(pattern)
                break
        if scale_factor is not None:
            break

    if currency is None and market == "a_share" and scale_factor is not None:
        currency = "CNY"

    if (
        raw_currency_pattern is not None
        and raw_scale_pattern is not None
        and raw_currency_pattern.lower() in raw_scale_pattern.lower()
    ):
        raw_unit_parts = [raw_scale_pattern]
    else:
        raw_unit_parts = [
            part for part in [raw_currency_pattern, raw_scale_pattern] if part is not None
        ]
    return UnitResolution(
        raw_unit=" ".join(raw_unit_parts) if raw_unit_parts else None,
        currency=currency,
        scale_factor=scale_factor,
        unit_confidence=0.99 if currency is not None and scale_factor is not None else 0.0,
    )


def _parse_decimal(raw_value: str | None) -> Decimal | None:
    if raw_value is None:
        return None
    cleaned = raw_value.strip().replace(",", "")
    if cleaned in {"", "-", "--"}:
        return None
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = f"-{cleaned[1:-1]}"
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if match is None:
        return None
    try:
        return Decimal(match.group(0))
    except InvalidOperation:
        return None


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


def _get_run_report(conn: Connection, extraction_run_id: str) -> dict[str, Any]:
    row = conn.execute(
        """
        select reports.report_id, reports.market, reports.company_id,
               reports.fiscal_year, reports.report_type
        from extraction_runs
        join reports on reports.report_id = extraction_runs.report_id
        where extraction_runs.extraction_run_id = ?
        """,
        (extraction_run_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown extraction_run_id: {extraction_run_id}")
    return {
        "report_id": str(row[0]),
        "market": str(row[1]),
        "company_id": row[2],
        "fiscal_year": row[3],
        "report_type": row[4],
    }


def _table_context(conn: Connection, report_id: str, raw_table_id: str, page_number: int) -> str:
    parts = []
    page = conn.execute(
        """
        select page_text_sample
        from pdf_pages
        where report_id = ? and page_number = ?
        """,
        (report_id, page_number),
    ).fetchone()
    if page is not None and page[0]:
        parts.append(str(page[0]))

    table = conn.execute(
        "select raw_table_text from raw_tables where raw_table_id = ?",
        (raw_table_id,),
    ).fetchone()
    if table is not None and table[0]:
        parts.append(str(table[0]))

    return "\n".join(parts)


def _cells_by_row(conn: Connection, raw_table_id: str) -> dict[int, dict[int, dict[str, Any]]]:
    rows: dict[int, dict[int, dict[str, Any]]] = {}
    for row in conn.execute(
        """
        select raw_cell_id, row_index, column_index, raw_text, bbox_json, page_number
        from raw_cells
        where raw_table_id = ?
        order by row_index, column_index
        """,
        (raw_table_id,),
    ).fetchall():
        rows.setdefault(int(row[1]), {})[int(row[2])] = {
            "raw_cell_id": str(row[0]),
            "raw_text": row[3],
            "bbox_json": row[4],
            "page_number": int(row[5]),
        }
    return rows


def _has_header_row(rows: dict[int, dict[int, dict[str, Any]]]) -> bool:
    header_text = "\n".join(
        str(cell["raw_text"])
        for cell in rows.get(0, {}).values()
        if cell["raw_text"] is not None
    )
    return any(
        marker in header_text.lower()
        for marker in ["项目", "余额", "金额", "本期", "上期", "amount", "period"]
    )


def _header_label(
    rows: dict[int, dict[int, dict[str, Any]]],
    column_index: int,
    *,
    fallback_rows: dict[int, dict[int, dict[str, Any]]] | None = None,
) -> str | None:
    header_rows = rows if _has_header_row(rows) else fallback_rows or rows
    header_row = header_rows.get(0, {})
    exact = header_row.get(column_index)
    if exact is not None and exact["raw_text"]:
        return str(exact["raw_text"])

    for offset in [1, -1, 2, -2, 3, -3]:
        nearby = header_row.get(column_index + offset)
        if nearby is not None and nearby["raw_text"]:
            return str(nearby["raw_text"])
    return None


def _first_label_cell(cells: dict[int, dict[str, Any]]) -> tuple[int, dict[str, Any]] | None:
    for column_index, cell in sorted(cells.items()):
        raw_text = cell["raw_text"]
        if raw_text is None:
            continue
        text = str(raw_text).strip()
        if not text or _parse_decimal(text) is not None:
            continue
        return column_index, cell
    return None


def _first_value_cell(
    cells: dict[int, dict[str, Any]],
    *,
    after_column: int,
) -> tuple[int, dict[str, Any]] | None:
    for column_index, cell in sorted(cells.items()):
        if column_index <= after_column:
            continue
        if _parse_decimal(cell["raw_text"]) is not None:
            return column_index, cell
    return None


def _find_best_value_column(
    rows: dict[int, dict[int, dict[str, Any]]],
) -> int | None:
    """Find the most common numeric value column index across data rows."""
    value_columns: list[int] = []
    for row_index, cells in sorted(rows.items()):
        label_match = _first_label_cell(cells)
        if label_match is None:
            continue
        label_col = label_match[0]
        value_match = _first_value_cell(cells, after_column=label_col)
        if value_match is not None:
            value_columns.append(value_match[0])
    if not value_columns:
        return None
    return max(set(value_columns), key=value_columns.count)


def _is_summary_table_text(raw_table_text: str) -> bool:
    text = raw_table_text.lower()
    summary_markers = [
        "summary",
        "概要",
        "highlights",
        "data",
        "overview",
        "精选",
        "financial summary",
        "主要财务",
    ]
    return any(marker in text for marker in summary_markers)


def _source_tables(conn: Connection, extraction_run_id: str) -> list[SourceTable]:
    return [
        SourceTable(
            raw_table_id=str(row[0]),
            table_role=str(row[1] or "unknown"),
            statement_scope=str(row[2] or "unknown"),
            page_number=int(row[3]),
            table_index_on_page=int(row[4]),
            extractor_name=str(row[5]),
            raw_table_text=str(row[6] or ""),
        )
        for row in conn.execute(
            """
            select raw_tables.raw_table_id,
                   coalesce(classified_tables.table_role, 'unknown'),
                   coalesce(classified_tables.statement_scope, 'unknown'),
                   raw_tables.page_number,
                   raw_tables.table_index_on_page,
                   raw_tables.extractor_name,
                   raw_tables.raw_table_text
            from raw_tables
            left join classified_tables
              on classified_tables.raw_table_id = raw_tables.raw_table_id
            where raw_tables.extraction_run_id = ?
            order by raw_tables.page_number, raw_tables.table_index_on_page
            """,
            (extraction_run_id,),
        ).fetchall()
    ]


def _looks_like_statement_continuation(table: SourceTable, table_role: str) -> bool:
    text = table.raw_table_text.lower()
    role_markers = {
        "statement.balance_sheet": [
            "资产",
            "負債",
            "负债",
            "權益",
            "权益",
            "assets",
            "liabilities",
            "equity",
        ],
        "statement.income_statement": [
            "净利润",
            "淨利潤",
            "期內盈利",
            "年內溢利",
            "全面收益",
            "每股盈利",
            "profit",
            "earnings per share",
        ],
        "statement.cash_flow": [
            "经营活动",
            "經營活動",
            "投资活动",
            "投資活動",
            "筹资活动",
            "融資活動",
            "现金及现金等价物",
            "現金及現金等價物",
            "cash flow",
            "cash flows",
        ],
    }
    return any(marker.lower() in text for marker in role_markers.get(table_role, []))


def _statement_groups(tables: list[SourceTable]) -> list[StatementGroup]:
    groups: list[StatementGroup] = []
    consumed_table_ids: set[str] = set()

    for index, table in enumerate(tables):
        if table.raw_table_id in consumed_table_ids:
            continue
        if table.table_role not in STATEMENT_METADATA:
            continue

        group_tables = [table]
        consumed_table_ids.add(table.raw_table_id)
        for next_table in tables[index + 1 :]:
            previous_page = group_tables[-1].page_number
            if next_table.table_role in STATEMENT_METADATA:
                if next_table.table_role == table.table_role:
                    group_tables.append(next_table)
                    consumed_table_ids.add(next_table.raw_table_id)
                break
            if next_table.table_role == "unknown":
                if next_table.page_number - previous_page > 1:
                    break
                if not _looks_like_statement_continuation(next_table, table.table_role):
                    break
                group_tables.append(next_table)
                consumed_table_ids.add(next_table.raw_table_id)
                continue
            break

        groups.append(
            StatementGroup(
                table_role=table.table_role,
                statement_scope=table.statement_scope,
                tables=group_tables,
            )
        )
    return groups


def _group_context(
    conn: Connection,
    report_id: str,
    tables: list[SourceTable],
) -> str:
    return "\n".join(
        _table_context(conn, report_id, table.raw_table_id, table.page_number)
        for table in tables
    )


def _report_unit_context(conn: Connection, report_id: str) -> str:
    return "\n".join(
        str(row[0])
        for row in conn.execute(
            """
            select page_text_sample
            from pdf_pages
            where report_id = ?
              and page_text_sample is not null
            order by page_number
            """,
            (report_id,),
        ).fetchall()
    )


def extract_facts_for_run(
    conn: Connection,
    extraction_run_id: str,
    *,
    rules_root: Path,
) -> FactExtractionSummary:
    report = _get_run_report(conn, extraction_run_id)
    rule_pack = load_market_rule_pack(rules_root, report["market"])

    conn.execute(
        "delete from extracted_facts where extraction_run_id = ?",
        (extraction_run_id,),
    )

    facts: list[tuple[object, ...]] = []
    summary_table_ids: set[str] = set()
    report_unit_context = _report_unit_context(conn, report["report_id"])
    for group in _statement_groups(_source_tables(conn, extraction_run_id)):
        statement_type, period_basis = STATEMENT_METADATA[group.table_role]
        group_header_rows = _cells_by_row(conn, group.tables[0].raw_table_id)
        unit = _resolve_unit(
            "\n".join(
                [
                    _group_context(conn, report["report_id"], group.tables),
                    report_unit_context,
                ]
            ),
            rule_pack.unit_patterns,
            market=report["market"],
        )

        for table in group.tables:
            rows = _cells_by_row(conn, table.raw_table_id)
            if _is_summary_table_text(table.raw_table_text):
                summary_table_ids.add(table.raw_table_id)
            best_value_column = _find_best_value_column(rows)
            for row_index, cells in rows.items():
                label_match = _first_label_cell(cells)
                if label_match is None:
                    continue
                label_column, label_cell = label_match

                raw_label = label_cell["raw_text"]
                if raw_label is None:
                    continue

                concept = _match_concept(str(raw_label), rule_pack.concept_aliases)
                if concept is None:
                    continue

                value_match = _first_value_cell(cells, after_column=label_column)
                # Column offset correction: if this row's first value column
                # deviates from the table-wide common column, prefer the mode column
                if best_value_column is not None and value_match is not None:
                    if value_match[0] != best_value_column and best_value_column in cells:
                        best_cell = cells[best_value_column]
                        if _parse_decimal(best_cell["raw_text"]) is not None:
                            value_match = (best_value_column, best_cell)
                value_column = value_match[0] if value_match is not None else label_column + 1
                value_cell = value_match[1] if value_match is not None else None
                raw_value = value_cell["raw_text"] if value_cell is not None else None
                parsed_decimal = _parse_decimal(raw_value)
                normalized_value = (
                    parsed_decimal * unit.scale_factor
                    if parsed_decimal is not None and unit.scale_factor is not None
                    else None
                )
                fact_status = (
                    "normalized"
                    if parsed_decimal is not None and unit.unit_confidence >= 0.95
                    else "needs_review"
                )
                facts.append(
                    (
                        str(uuid.uuid4()),
                        extraction_run_id,
                        report["report_id"],
                        table.raw_table_id,
                        value_cell["raw_cell_id"] if value_cell is not None else None,
                        "pdf",
                        report["market"],
                        report["company_id"],
                        report["fiscal_year"],
                        report["report_type"],
                        group.statement_scope,
                        statement_type,
                        group.table_role,
                        period_basis,
                        None,
                        None,
                        None,
                        str(raw_label),
                        concept.concept_id,
                        concept.confidence,
                        concept.rule_id,
                        raw_value,
                        _decimal_text(parsed_decimal),
                        unit.raw_unit,
                        unit.currency,
                        _decimal_text(unit.scale_factor),
                        _decimal_text(normalized_value),
                        unit.unit_confidence,
                        str(raw_label),
                        _header_label(rows, value_column, fallback_rows=group_header_rows),
                        table.page_number,
                        value_cell["bbox_json"] if value_cell is not None else None,
                        table.extractor_name,
                        None,
                        fact_status,
                        _utc_now_iso(),
                    )
                )

    # Deduplicate facts by (concept_id, statement_scope) to avoid duplicates
    # when the same concept appears in multiple tables (e.g. Financial Summary
    # and formal Balance Sheet both having total_assets).
    # Precedence: more formal table_role (balance_sheet > income_statement > cash_flow),
    # then non-summary tables, then first occurrence.
    role_priorities = {
        "statement.balance_sheet": 3,
        "statement.income_statement": 2,
        "statement.cash_flow": 1,
    }
    seen: dict[tuple[str, str], tuple[tuple[int, int], int]] = {}
    for i, fact in enumerate(facts):
        key = (fact[18], fact[10])
        role_priority = role_priorities.get(fact[12], 0)
        is_not_summary = 0 if fact[3] in summary_table_ids else 1
        priority = (role_priority, is_not_summary)
        if key not in seen or priority > seen[key][0]:
            seen[key] = (priority, i)
    facts = [facts[idx] for _, idx in sorted(seen.values(), key=lambda x: x[1])]

    conn.executemany(
        """
        insert into extracted_facts (
          fact_id, extraction_run_id, report_id, raw_table_id, raw_cell_id,
          source_type, market, company_id, fiscal_year, report_type,
          statement_scope, statement_type, table_role, period_basis,
          period_start, period_end, instant_date, raw_label,
          normalized_concept_id, mapping_confidence, mapping_rule_id, raw_value,
          parsed_decimal, raw_unit, currency, scale_factor, normalized_value,
          unit_confidence, row_label, column_label, page_number, cell_bbox_json,
          extractor_name, extractor_confidence, fact_status, created_at
        ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        facts,
    )
    conn.commit()

    needs_review = sum(1 for fact in facts if fact[-2] == "needs_review")
    return FactExtractionSummary(
        extraction_run_id=extraction_run_id,
        fact_count=len(facts),
        needs_review_count=needs_review,
    )
