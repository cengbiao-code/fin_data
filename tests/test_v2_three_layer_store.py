"""Tests for Issue #23 — Three-layer DuckDB storage."""

from __future__ import annotations


class TestInitializeAnalyticsDb:
    def test_new_tables_created(self, tmp_path):
        """After init, raw_cells_layer, extracted_facts_layer,
        layer_metadata should exist."""
        from fin_report_extractor.analytics_db import initialize_analytics_db

        db = tmp_path / "test.duckdb"
        initialize_analytics_db(db)

        import duckdb

        conn = duckdb.connect(str(db))
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "select table_name from information_schema.tables "
                    "where table_schema = 'main'"
                ).fetchall()
            }
            assert "raw_cells_layer" in tables
            assert "extracted_facts_layer" in tables
            assert "layer_metadata" in tables
            assert "trusted_facts" in tables  # existing table still present
        finally:
            conn.close()


class TestStoreRawLayer:
    def test_copies_raw_cells(self, tmp_path):
        import sqlite3
        import uuid

        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.three_layer_store import store_raw_layer

        audit_db = tmp_path / "audit.sqlite"
        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        audit_conn = sqlite3.connect(str(audit_db))
        initialize_audit_db(audit_conn)

        run_id = str(uuid.uuid4())
        report_id = str(uuid.uuid4())
        table_id = str(uuid.uuid4())
        cell_id = str(uuid.uuid4())

        audit_conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'sha', 'test.pdf', '/tmp/t.pdf', 'hk', 'pdf', 1, 'now')",
            (report_id,),
        )
        audit_conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, 'now', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_tables (raw_table_id, extraction_run_id, report_id, "
            "extractor_name, page_number, table_index_on_page, created_at) "
            "values (?, ?, ?, 'test', 1, 0, 'now')",
            (table_id, run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_cells (raw_cell_id, raw_table_id, extraction_run_id, "
            "report_id, row_index, column_index, raw_text, normalized_text, "
            "page_number, is_header_candidate, created_at) "
            "values (?, ?, ?, ?, 0, 0, 'Revenue', 'Revenue', 1, 0, 'now')",
            (cell_id, table_id, run_id, report_id),
        )
        audit_conn.commit()

        count = store_raw_layer(audit_conn, analytics_db, run_id)
        assert count == 1

        import duckdb

        ddb = duckdb.connect(str(analytics_db))
        try:
            row = ddb.execute(
                "select raw_text from raw_cells_layer"
            ).fetchone()
            assert row is not None
            assert row[0] == "Revenue"
        finally:
            ddb.close()

    def test_empty_run_inserts_zero_rows(self, tmp_path):
        import sqlite3
        import uuid

        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.three_layer_store import store_raw_layer

        audit_db = tmp_path / "audit.sqlite"
        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        audit_conn = sqlite3.connect(str(audit_db))
        initialize_audit_db(audit_conn)

        count = store_raw_layer(audit_conn, analytics_db, "nonexistent-run")
        assert count == 0


class TestStoreNormalizedLayer:
    def test_copies_extracted_facts(self, tmp_path):
        import sqlite3
        import uuid
        from decimal import Decimal

        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.three_layer_store import (
            store_normalized_layer,
        )

        audit_db = tmp_path / "audit.sqlite"
        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        audit_conn = sqlite3.connect(str(audit_db))
        initialize_audit_db(audit_conn)

        run_id = str(uuid.uuid4())
        report_id = str(uuid.uuid4())
        table_id = str(uuid.uuid4())

        audit_conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'sha', 'test.pdf', '/tmp/t.pdf', 'hk', 'pdf', 1, 'now')",
            (report_id,),
        )
        audit_conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, 'now', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_tables (raw_table_id, extraction_run_id, report_id, "
            "extractor_name, page_number, table_index_on_page, created_at) "
            "values (?, ?, ?, 'test', 1, 0, 'now')",
            (table_id, run_id, report_id),
        )
        # Insert an extracted fact
        fact_id = str(uuid.uuid4())
        audit_conn.execute(
            """
            insert into extracted_facts (
              fact_id, extraction_run_id, report_id, raw_table_id,
              source_type, market, statement_scope, table_role,
              period_basis, raw_label, normalized_concept_id,
              mapping_confidence, raw_unit, unit_confidence,
              normalized_value, extractor_name, fact_status, created_at,
              page_number
            ) values (
              ?, ?, ?, ?, 'pdf', 'hk', 'consolidated', 'statement.balance_sheet',
              'point_in_time', 'Total Assets', 'total_assets',
              0.95, 'HKD', 0.99, '300000', 'test', 'normalized', 'now', 5
            )
            """,
            (fact_id, run_id, report_id, table_id),
        )
        audit_conn.commit()

        count = store_normalized_layer(audit_conn, analytics_db, run_id)
        assert count == 1

        import duckdb

        ddb = duckdb.connect(str(analytics_db))
        try:
            row = ddb.execute(
                "select normalized_concept_id, normalized_value "
                "from extracted_facts_layer limit 1"
            ).fetchone()
            assert row is not None
            assert row[0] == "total_assets"
        finally:
            ddb.close()

    def test_empty_run_inserts_zero_rows(self, tmp_path):
        import sqlite3

        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.three_layer_store import (
            store_normalized_layer,
        )

        audit_db = tmp_path / "audit.sqlite"
        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        audit_conn = sqlite3.connect(str(audit_db))
        initialize_audit_db(audit_conn)

        count = store_normalized_layer(audit_conn, analytics_db, "nonexistent")
        assert count == 0


class TestStoreApprovalMetadata:
    def test_inserts_approval_decision(self, tmp_path):
        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.v2.contracts import ApprovalDecision
        from fin_report_extractor.v2.three_layer_store import (
            store_approval_metadata,
        )

        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        decision = ApprovalDecision(
            status="approved",
            qa_flags=[],
            completeness={"balance_sheet": True},
        )

        store_approval_metadata(
            analytics_db, "run-001", decision
        )

        import duckdb

        ddb = duckdb.connect(str(analytics_db))
        try:
            row = ddb.execute(
                "select extraction_run_id, layer_type, approval_status "
                "from layer_metadata where layer_type = 'approved' limit 1"
            ).fetchone()
            assert row is not None
            assert row[0] == "run-001"
            assert row[2] == "approved"
        finally:
            ddb.close()


class TestCombinedView:
    def test_view_contains_all_three_layers(self, tmp_path):
        import sqlite3
        import uuid

        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.three_layer_store import (
            create_combined_view,
            store_raw_layer,
            store_normalized_layer,
            store_approval_metadata,
        )
        from fin_report_extractor.v2.contracts import ApprovalDecision

        audit_db = tmp_path / "audit.sqlite"
        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        audit_conn = sqlite3.connect(str(audit_db))
        initialize_audit_db(audit_conn)

        run_id = str(uuid.uuid4())
        report_id = str(uuid.uuid4())
        table_id = str(uuid.uuid4())
        cell_id = str(uuid.uuid4())
        fact_id = str(uuid.uuid4())

        # Populate SQLite
        audit_conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'sha', 't.pdf', '/tmp/t.pdf', 'hk', 'pdf', 1, 'now')",
            (report_id,),
        )
        audit_conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, 'now', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_tables (raw_table_id, extraction_run_id, report_id, "
            "extractor_name, page_number, table_index_on_page, created_at) "
            "values (?, ?, ?, 'test', 1, 0, 'now')",
            (table_id, run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_cells (raw_cell_id, raw_table_id, extraction_run_id, "
            "report_id, row_index, column_index, raw_text, normalized_text, "
            "page_number, is_header_candidate, created_at) "
            "values (?, ?, ?, ?, 0, 0, 'Revenue', 'Revenue', 1, 0, 'now')",
            (cell_id, table_id, run_id, report_id),
        )
        audit_conn.execute(
            """
            insert into extracted_facts (
              fact_id, extraction_run_id, report_id, raw_table_id,
              source_type, market, statement_scope, table_role,
              period_basis, raw_label, normalized_concept_id,
              mapping_confidence, raw_unit, unit_confidence,
              normalized_value, extractor_name, fact_status, created_at,
              page_number
            ) values (?, ?, ?, ?, 'pdf', 'hk', 'consolidated',
              'statement.balance_sheet', 'point_in_time', 'Total Assets',
              'total_assets', 0.95, 'HKD', 0.99, '300000', 'test',
              'normalized', 'now', 5)
            """,
            (fact_id, run_id, report_id, table_id),
        )
        audit_conn.commit()

        # Also insert into DuckDB trusted_facts for approved layer
        import duckdb

        ddb = duckdb.connect(str(analytics_db))
        try:
            ddb.execute(
                """
                insert into trusted_facts (
                  trusted_version_id, fact_id, report_id, extraction_run_id,
                  company_id, market, fiscal_year, report_type,
                  statement_scope, statement_type, table_role, period_basis,
                  effective_concept_id, raw_label, effective_value,
                  effective_unit, currency, source_page, trusted_status
                ) values (
                  'tv-1', ?, ?, ?, '03690', 'hk', 2025, 'annual',
                  'consolidated', 'balance_sheet', 'statement.balance_sheet',
                  'point_in_time', 'total_assets', 'Total Assets', 300000,
                  'HKD millions', 'HKD', 5, 'verified'
                )
                """,
                (fact_id, report_id, run_id),
            )
        finally:
            ddb.close()

        store_raw_layer(audit_conn, analytics_db, run_id)
        store_normalized_layer(audit_conn, analytics_db, run_id)
        store_approval_metadata(
            analytics_db,
            run_id,
            ApprovalDecision(status="approved"),
        )
        create_combined_view(analytics_db, run_id)

        ddb = duckdb.connect(str(analytics_db))
        try:
            layers = {
                row[0]
                for row in ddb.execute(
                    "select distinct layer from v_three_layer_facts"
                ).fetchall()
            }
            assert "raw" in layers
            assert "normalized" in layers
            assert "approved" in layers
        finally:
            ddb.close()


class TestStoreThreeLayers:
    def test_full_orchestration(self, tmp_path):
        import sqlite3
        import uuid

        from fin_report_extractor.analytics_db import initialize_analytics_db
        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.three_layer_store import (
            store_three_layers,
        )
        from fin_report_extractor.v2.contracts import ApprovalDecision

        audit_db = tmp_path / "audit.sqlite"
        analytics_db = tmp_path / "analytics.duckdb"
        initialize_analytics_db(analytics_db)

        audit_conn = sqlite3.connect(str(audit_db))
        initialize_audit_db(audit_conn)

        run_id = str(uuid.uuid4())
        report_id = str(uuid.uuid4())
        table_id = str(uuid.uuid4())

        audit_conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'sha', 't.pdf', '/tmp/t.pdf', 'hk', 'pdf', 1, 'now')",
            (report_id,),
        )
        audit_conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, 'now', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_tables (raw_table_id, extraction_run_id, report_id, "
            "extractor_name, page_number, table_index_on_page, created_at) "
            "values (?, ?, ?, 'test', 1, 0, 'now')",
            (table_id, run_id, report_id),
        )
        audit_conn.execute(
            "insert into raw_cells (raw_cell_id, raw_table_id, extraction_run_id, "
            "report_id, row_index, column_index, raw_text, normalized_text, "
            "page_number, is_header_candidate, created_at) "
            "values ('rc1', ?, ?, ?, 0, 0, 'Cell A', 'Cell A', 1, 0, 'now')",
            (table_id, run_id, report_id),
        )
        audit_conn.execute(
            """
            insert into extracted_facts (
              fact_id, extraction_run_id, report_id, raw_table_id,
              source_type, market, statement_scope, table_role,
              period_basis, raw_label, normalized_concept_id,
              mapping_confidence, raw_unit, unit_confidence,
              normalized_value, extractor_name, fact_status, created_at,
              page_number
            ) values ('ef1', ?, ?, ?, 'pdf', 'hk', 'consolidated',
              'statement.balance_sheet', 'point_in_time', 'TA',
              'total_assets', 0.95, 'HKD', 0.99, '100', 'test',
              'normalized', 'now', 1)
            """,
            (run_id, report_id, table_id),
        )
        audit_conn.commit()

        summary = store_three_layers(
            audit_conn,
            analytics_db,
            run_id,
            approval_decision=ApprovalDecision(status="approved"),
        )

        assert summary.extraction_run_id == run_id
        assert summary.raw_fact_count == 1
        assert summary.normalized_fact_count == 1
        assert summary.approved_fact_count == 0  # no trusted_facts in DuckDB
        assert summary.combined_view_name == "v_three_layer_facts"
