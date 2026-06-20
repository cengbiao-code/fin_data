"""#16 — Adapter between existing ``extracted_facts`` and ``NormalizedReport``.

This module does NOT replace any existing extraction logic — it reads
from the already-populated ``extracted_facts`` SQLite table and projects
a contract-based view (``NormalizedReport``) on top.

Use cases
---------
- Deterministic testing: build a NormalizedReport from fixture SQL data
  and compare against expected output.
- Downstream consumers: ``double_layer_workbook``, ``approval_gate``,
  and the DuckDB publisher can all consume NormalizedReport.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from fin_report_extractor.fact_extractor import (
    STATEMENT_METADATA,
    _get_run_report,
    _source_tables,
    _statement_groups,
)
from fin_report_extractor.v2.contracts import (
    FilingMetadata,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
)


def extracted_facts_to_normalized_report(
    conn: Connection,
    extraction_run_id: str,
    *,
    rules_root: Path | str | None = None,
) -> NormalizedReport:
    """Read ``extracted_facts`` and build a ``NormalizedReport``.

    Parameters
    ----------
    conn:
        Open SQLite audit-database connection.
    extraction_run_id:
        UUID of the extraction run to read.
    rules_root:
        Optional — only needed when ``_statement_groups`` is called fresh.
    """
    report = _get_run_report(conn, extraction_run_id)
    filing_meta = FilingMetadata(
        market=str(report.get("market", "")),
        company_id=str(report.get("company_id") or ""),
        company_name=str(_get_company_name(conn, report["report_id"]) or ""),
        fiscal_year=int(report.get("fiscal_year") or 0),
        report_type=str(report.get("report_type") or ""),
    )

    # Reuse existing statement-grouping logic.
    source_tables = _source_tables(conn, extraction_run_id)
    groups = _statement_groups(source_tables)

    statement_groups: list[NormalizedStatementGroup] = []
    for group in groups:
        facts = _query_facts_for_role(conn, extraction_run_id, group.table_role)
        page_numbers = [t.page_number for t in group.tables if t.page_number]
        page_range = (min(page_numbers), max(page_numbers)) if page_numbers else (0, 0)
        statement_type, _ = STATEMENT_METADATA.get(
            group.table_role, ("unknown", "unknown")
        )

        statement_groups.append(
            NormalizedStatementGroup(
                table_role=group.table_role,
                statement_type=statement_type,
                statement_scope=group.statement_scope,
                facts=facts,
                page_range=page_range,
            )
        )

    return NormalizedReport(
        extraction_run_id=extraction_run_id,
        filing=filing_meta,
        statements=statement_groups,
        extraction_errors=[],
    )


# ─────────────────────────────────────────────────────────────────────
#  Internal helpers
# ─────────────────────────────────────────────────────────────────────


def _get_company_name(conn: Connection, report_id: str) -> str | None:
    row = conn.execute(
        "select company_name from reports where report_id = ?",
        (report_id,),
    ).fetchone()
    return str(row[0]) if row and row[0] else None


def _query_facts_for_role(
    conn: Connection,
    extraction_run_id: str,
    table_role: str,
) -> list[NormalizedFact]:
    rows = conn.execute(
        """
        select
          normalized_concept_id, raw_label, normalized_value,
          currency, scale_factor, unit_confidence, period_basis,
          period_end, page_number, mapping_confidence, fact_status,
          table_role
        from extracted_facts
        where extraction_run_id = ?
          and table_role = ?
          and normalized_concept_id is not null
        order by page_number, rowid
        """,
        (extraction_run_id, table_role),
    ).fetchall()

    result: list[NormalizedFact] = []
    for row in rows:
        val: Decimal | None = None
        try:
            if row[2] is not None:
                val = Decimal(str(row[2]))
        except Exception:
            val = None

        sf: Decimal | None = None
        try:
            if row[4] is not None:
                sf = Decimal(str(row[4]))
        except Exception:
            sf = None

        result.append(
            NormalizedFact(
                concept_id=str(row[0] or ""),
                raw_label=str(row[1] or ""),
                value=val,
                currency=str(row[3]) if row[3] else None,
                scale_factor=sf,
                unit_confidence=float(row[5] or 0),
                period_basis=str(row[6] or ""),
                period_value=str(row[7]) if row[7] else None,
                page_number=int(row[8] or 0),
                mapping_confidence=float(row[9] or 0),
                fact_status=str(row[10] or ""),
                source_table_role=str(row[11] or ""),
            )
        )
    return result
