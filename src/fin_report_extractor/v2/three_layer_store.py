"""#23 — Three-layer DuckDB storage (raw / normalized / approved).

Copies extraction data from the SQLite audit database into dedicated
DuckDB tables for each layer and creates a combined view.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from sqlite3 import Connection
from typing import Any

import duckdb

from fin_report_extractor.v2.contracts import ApprovalDecision

# ─────────────────────────────────────────────────────────────────────
#  Result type
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ThreeLayerSummary:
    """Counts for each layer in a three-layer store operation."""

    extraction_run_id: str
    raw_fact_count: int
    normalized_fact_count: int
    approved_fact_count: int
    combined_view_name: str = "v_three_layer_facts"


# ─────────────────────────────────────────────────────────────────────
#  Per-layer store functions
# ─────────────────────────────────────────────────────────────────────


def store_raw_layer(
    audit_conn: Connection,
    analytics_path: str | Path,
    extraction_run_id: str,
) -> int:
    """Copy ``raw_cells`` for the given run into DuckDB ``raw_cells_layer``.

    Returns the number of rows inserted.
    """
    rows = audit_conn.execute(
        """
        select raw_cell_id, raw_table_id, extraction_run_id, report_id,
               row_index, column_index, raw_text, normalized_text,
               page_number, is_header_candidate, created_at
        from raw_cells
        where extraction_run_id = ?
        """,
        (extraction_run_id,),
    ).fetchall()

    if not rows:
        return 0

    analytics_conn = duckdb.connect(str(analytics_path))
    try:
        analytics_conn.executemany(
            """
            insert into raw_cells_layer values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    finally:
        analytics_conn.close()

    return len(rows)


def store_normalized_layer(
    audit_conn: Connection,
    analytics_path: str | Path,
    extraction_run_id: str,
) -> int:
    """Copy ``extracted_facts`` for the given run into DuckDB
    ``extracted_facts_layer``.

    Returns the number of rows inserted.
    """
    rows = audit_conn.execute(
        """
        select fact_id, extraction_run_id, report_id, fact_status,
               table_role, statement_scope, normalized_concept_id, raw_label,
               normalized_value, currency, scale_factor, unit_confidence,
               mapping_confidence, period_basis, period_end, page_number,
               created_at
        from extracted_facts
        where extraction_run_id = ?
        """,
        (extraction_run_id,),
    ).fetchall()

    if not rows:
        return 0

    analytics_conn = duckdb.connect(str(analytics_path))
    try:
        analytics_conn.executemany(
            """
            insert into extracted_facts_layer
            values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    finally:
        analytics_conn.close()

    return len(rows)


def store_approval_metadata(
    analytics_path: str | Path,
    extraction_run_id: str,
    decision: ApprovalDecision,
) -> None:
    """Store the ``ApprovalDecision`` summary in DuckDB ``layer_metadata``."""
    now_iso = datetime.now(UTC).replace(microsecond=0).isoformat()

    analytics_conn = duckdb.connect(str(analytics_path))
    try:
        # Count facts from the existing trusted_facts table
        count_row = analytics_conn.execute(
            """
            select count(*) from trusted_facts
            where extraction_run_id = ?
            """,
            (extraction_run_id,),
        ).fetchone()
        approved_fact_count = count_row[0] if count_row else 0

        analytics_conn.execute(
            """
            insert into layer_metadata values (?, ?, ?, ?, ?, ?)
            """,
            (
                extraction_run_id,
                "approved",
                now_iso,
                approved_fact_count,
                decision.status,
                len(decision.qa_flags),
            ),
        )

        # Also store raw and normalized layer metadata
        raw_count = analytics_conn.execute(
            """
            select count(*) from raw_cells_layer
            where extraction_run_id = ?
            """,
            (extraction_run_id,),
        ).fetchone()
        analytics_conn.execute(
            """
            insert into layer_metadata values (?, ?, ?, ?, ?, ?)
            """,
            (
                extraction_run_id,
                "raw",
                now_iso,
                raw_count[0] if raw_count else 0,
                None,
                None,
            ),
        )

        norm_count = analytics_conn.execute(
            """
            select count(*) from extracted_facts_layer
            where extraction_run_id = ?
            """,
            (extraction_run_id,),
        ).fetchone()
        analytics_conn.execute(
            """
            insert into layer_metadata values (?, ?, ?, ?, ?, ?)
            """,
            (
                extraction_run_id,
                "normalized",
                now_iso,
                norm_count[0] if norm_count else 0,
                None,
                None,
            ),
        )
    finally:
        analytics_conn.close()


# ─────────────────────────────────────────────────────────────────────
#  Combined view
# ─────────────────────────────────────────────────────────────────────


_COMBINED_VIEW_SQL = """
create or replace view v_three_layer_facts as

select extraction_run_id, report_id, 'raw' as layer,
       cast(row_index as varchar) as fact_ref,
       raw_text as label,
       '' as value,
       '' as currency,
       '' as unit_confidence,
       cast(page_number as varchar) as source_location
from raw_cells_layer

union all

select extraction_run_id, report_id, 'normalized' as layer,
       fact_id as fact_ref,
       coalesce(normalized_concept_id, '') as label,
       coalesce(normalized_value, '') as value,
       coalesce(currency, '') as currency,
       cast(coalesce(unit_confidence, 0) as varchar) as unit_confidence,
       cast(page_number as varchar) as source_location
from extracted_facts_layer

union all

select extraction_run_id, report_id, 'approved' as layer,
       fact_id as fact_ref,
       effective_concept_id as label,
       cast(effective_value as varchar) as value,
       coalesce(currency, '') as currency,
       '1.0' as unit_confidence,
       cast(source_page as varchar) as source_location
from trusted_facts
"""


def create_combined_view(
    analytics_path: str | Path,
    extraction_run_id: str | None = None,
) -> None:
    """Create or replace ``v_three_layer_facts``.

    The view shows all runs. If *extraction_run_id* is provided it
    is ignored since DuckDB views cannot use prepared parameters.
    """
    analytics_conn = duckdb.connect(str(analytics_path))
    try:
        analytics_conn.execute(_COMBINED_VIEW_SQL)
    finally:
        analytics_conn.close()


# ─────────────────────────────────────────────────────────────────────
#  Orchestrator
# ─────────────────────────────────────────────────────────────────────


def store_three_layers(
    audit_conn: Connection,
    analytics_path: str | Path,
    extraction_run_id: str,
    *,
    approval_decision: ApprovalDecision | None = None,
) -> ThreeLayerSummary:
    """Orchestrate the three-layer store operation.

    1. Copy raw cells from SQLite → DuckDB ``raw_cells_layer``
    2. Copy extracted facts from SQLite → DuckDB ``extracted_facts_layer``
    3. Store approval metadata from the decision (or a default)
    4. Create the combined view ``v_three_layer_facts``
    """
    raw_count = store_raw_layer(audit_conn, analytics_path, extraction_run_id)
    norm_count = store_normalized_layer(
        audit_conn, analytics_path, extraction_run_id
    )

    decision = approval_decision or ApprovalDecision(status="unknown")
    store_approval_metadata(analytics_path, extraction_run_id, decision)

    create_combined_view(analytics_path, extraction_run_id)

    # Count approved facts from DuckDB
    analytics_conn = duckdb.connect(str(analytics_path))
    try:
        approved_count_row = analytics_conn.execute(
            """
            select count(*) from trusted_facts
            where extraction_run_id = ?
            """,
            (extraction_run_id,),
        ).fetchone()
        approved_count = approved_count_row[0] if approved_count_row else 0
    finally:
        analytics_conn.close()

    return ThreeLayerSummary(
        extraction_run_id=extraction_run_id,
        raw_fact_count=raw_count,
        normalized_fact_count=norm_count,
        approved_fact_count=approved_count,
    )
