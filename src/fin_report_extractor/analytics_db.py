from __future__ import annotations

from pathlib import Path

import duckdb


def initialize_analytics_db(path: str | Path) -> None:
    conn = duckdb.connect(str(path))
    try:
        conn.execute(
            """
            create table if not exists trusted_facts (
              trusted_version_id varchar,
              fact_id varchar,
              report_id varchar,
              extraction_run_id varchar,
              company_id varchar,
              company_name varchar,
              market varchar,
              fiscal_year integer,
              report_type varchar,
              statement_scope varchar,
              statement_type varchar,
              table_role varchar,
              period_basis varchar,
              period_end date,
              instant_date date,
              effective_concept_id varchar,
              raw_label varchar,
              effective_value decimal(38, 6),
              effective_unit varchar,
              currency varchar,
              source_page integer,
              trusted_status varchar
            )
            """
        )

        # ── Three-layer storage (Milestone 2, #23) ────────────────────
        conn.execute(
            """
            create table if not exists raw_cells_layer (
              raw_cell_id varchar,
              raw_table_id varchar,
              extraction_run_id varchar,
              report_id varchar,
              row_index integer,
              column_index integer,
              raw_text varchar,
              normalized_text varchar,
              page_number integer,
              is_header_candidate integer,
              created_at varchar
            )
            """
        )

        conn.execute(
            """
            create table if not exists extracted_facts_layer (
              fact_id varchar,
              extraction_run_id varchar,
              report_id varchar,
              fact_status varchar,
              table_role varchar,
              statement_scope varchar,
              normalized_concept_id varchar,
              raw_label varchar,
              normalized_value varchar,
              currency varchar,
              scale_factor varchar,
              unit_confidence double,
              mapping_confidence double,
              period_basis varchar,
              period_end varchar,
              page_number integer,
              created_at varchar
            )
            """
        )

        conn.execute(
            """
            create table if not exists layer_metadata (
              extraction_run_id varchar,
              layer_type varchar,
              stored_at varchar,
              fact_count integer,
              approval_status varchar,
              qa_flag_count integer
            )
            """
        )
    finally:
        conn.close()
