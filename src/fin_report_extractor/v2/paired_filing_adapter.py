"""#22 — Paired-filing adapter for bilingual (zh + en) PDFs.

HK-listed companies often file both Chinese and English versions of
their annual reports.  ``PairedFilingAdapter`` wraps two ``SourceAdapter``
instances and merges them into a single ``FilingPackage``.

The reconciliation function ``reconcile_paired_facts()`` merges two
``NormalizedReport`` instances by preferring higher-confidence facts.
"""

from __future__ import annotations

import dataclasses
import uuid
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from fin_report_extractor.v2.contracts import (
    FilingMetadata,
    FilingPackage,
    FilingSource,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
)
from fin_report_extractor.v2.source_adapter import SourceAdapter

# Keys stored in ``page_text_samples`` to preserve the secondary report id.
_PAIRED_EN_PATH = "__paired_en_path"
_PAIRED_ZH_PATH = "__paired_zh_path"
_PAIRED_ZH_RID = "__paired_zh_report_id"
_PAIRED_EN_RID = "__paired_en_report_id"


class PairedFilingAdapter(SourceAdapter):
    """Wraps two ``SourceAdapter`` instances (zh + en) into one filing.

    The Chinese adapter is treated as the primary; the English adapter's
    PDF path and report_id are stored in ``page_text_samples`` with
    ``__paired_*`` keys.
    """

    def __init__(
        self,
        zh_adapter: SourceAdapter,
        en_adapter: SourceAdapter,
    ) -> None:
        self._zh = zh_adapter
        self._en = en_adapter

    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        zh_pkg = self._zh.fetch_filing_package(conn)
        en_pkg = self._en.fetch_filing_package(conn)

        # Fetch the sqlite report_id that was created for each
        zh_report_id = self._resolve_report_id(conn, zh_pkg.source.source_path)
        en_report_id = self._resolve_report_id(conn, en_pkg.source.source_path)

        return FilingPackage(
            filing_id=zh_pkg.filing_id,
            source=FilingSource(
                source_type="paired_zh_en",
                source_path=zh_pkg.source.source_path,
                file_hash=zh_pkg.source.file_hash,
            ),
            metadata=dataclasses.replace(
                zh_pkg.metadata,
                language="zh_en",
            ),
            raw_pdf_path=zh_pkg.raw_pdf_path,
            page_count=zh_pkg.page_count,
            page_text_samples={
                **zh_pkg.page_text_samples,
                _PAIRED_EN_PATH: en_pkg.raw_pdf_path or "",
                _PAIRED_ZH_PATH: zh_pkg.raw_pdf_path or "",
                _PAIRED_ZH_RID: zh_report_id,
                _PAIRED_EN_RID: en_report_id,
            },
            table_snippets=zh_pkg.table_snippets,
        )

    @staticmethod
    def _resolve_report_id(conn: Connection, source_path: str) -> str:
        """Look up the report_id from the SQLite ``reports`` table."""
        row = conn.execute(
            "select report_id from reports where stored_pdf_path = ?",
            (source_path,),
        ).fetchone()
        if row is None:
            return "unknown"
        return str(row[0])


# ═════════════════════════════════════════════════════════════════════
#  Fact reconciliation
# ═════════════════════════════════════════════════════════════════════


def reconcile_paired_facts(
    report_zh: NormalizedReport,
    report_en: NormalizedReport,
) -> NormalizedReport:
    """Merge two ``NormalizedReport`` instances into one.

    For each ``(table_role, concept_id)`` pair, the fact with higher
    ``mapping_confidence`` is kept.  Complementary facts (present in
    only one report) are included as-is.

    The filing metadata is taken from ``report_zh``.
    """
    # Build a map: (table_role, concept_id) -> NormalizedFact
    merged: dict[tuple[str, str], NormalizedFact] = {}

    for fact in _all_facts(report_zh):
        key = (fact.source_table_role, fact.concept_id)
        merged[key] = fact

    for fact in _all_facts(report_en):
        key = (fact.source_table_role, fact.concept_id)
        existing = merged.get(key)
        if existing is None or fact.mapping_confidence > existing.mapping_confidence:
            merged[key] = fact

    # Re-group by table_role
    role_order = [
        "statement.balance_sheet",
        "statement.income_statement",
        "statement.cash_flow",
    ]
    statements: list[NormalizedStatementGroup] = []
    for role in role_order:
        role_facts = [
            f for (r, _), f in merged.items() if r == role
        ]
        if not role_facts:
            continue

        # Take page_range and statement_scope from the matching group in
        # either report (prefer zh)
        meta_group = _find_group(report_zh, role) or _find_group(report_en, role)
        if meta_group:
            statements.append(
                NormalizedStatementGroup(
                    table_role=role,
                    statement_type=meta_group.statement_type,
                    statement_scope=meta_group.statement_scope,
                    facts=role_facts,
                    page_range=meta_group.page_range,
                )
            )
        else:
            # Fallback: use the role short name as statement_type
            stype = role.split(".")[-1] if "." in role else role
            statements.append(
                NormalizedStatementGroup(
                    table_role=role,
                    statement_type=stype,
                    statement_scope="consolidated",
                    facts=role_facts,
                    page_range=(0, 0),
                )
            )

    return NormalizedReport(
        extraction_run_id=report_zh.extraction_run_id,
        filing=report_zh.filing,
        statements=statements,
        extraction_errors=list(
            set(report_zh.extraction_errors + report_en.extraction_errors)
        ),
    )


# ═════════════════════════════════════════════════════════════════════
#  Internal helpers
# ═════════════════════════════════════════════════════════════════════


def _all_facts(report: NormalizedReport) -> list[NormalizedFact]:
    """Yield all facts across all statement groups."""
    return [f for g in report.statements for f in g.facts]


def _find_group(
    report: NormalizedReport,
    table_role: str,
) -> NormalizedStatementGroup | None:
    for g in report.statements:
        if g.table_role == table_role:
            return g
    return None
