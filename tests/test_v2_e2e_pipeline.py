"""Tests for Issue #20 — E2E pipeline orchestrator."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest


class TestE2EPipeline:
    """E2E pipeline with mocked extraction layers for fast testing."""

    def test_e2e_run_from_pdf_path(self, tmp_path):
        """Mock all extraction stages, verify pipeline steps execute in order."""
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        pdf = tmp_path / "test.pdf"
        pdf.write_bytes(b"%PDF-1.4 mock")

        # Mock profile to avoid PyMuPDF trying to open the fake PDF
        with patch(
            "fin_report_extractor.v2.e2e_pipeline.profile_pdf_for_report"
        ):
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.extract_tables_for_report"
            ) as mock_extract:
                mock_extract.return_value.table_count = 3
                mock_extract.return_value.extraction_run_id = "mock-run-id"

                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
                ):
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
                    ):
                        with patch(
                            "fin_report_extractor.v2.e2e_pipeline.validate_extraction_run"
                        ):
                            with patch(
                                "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report"
                            ) as mock_normalize:
                                with patch(
                                    "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                                ) as mock_gate:
                                    from fin_report_extractor.v2.contracts import (
                                        ApprovalDecision,
                                        FilingMetadata,
                                        NormalizedReport,
                                    )

                                    mock_normalize.return_value = NormalizedReport(
                                        extraction_run_id="mock-run-id",
                                        filing=FilingMetadata(
                                            market="hk",
                                            company_id="03690",
                                            company_name="美团",
                                            fiscal_year=2025,
                                            report_type="annual",
                                        ),
                                        statements=[],
                                        extraction_errors=[],
                                    )
                                    mock_gate.return_value = ApprovalDecision(
                                        status="approved"
                                    )

                                    result = e2e_run(
                                        conn,
                                        pdf_path=pdf,
                                        market="hk",
                                        company_id="03690",
                                        company_name="美团",
                                        fiscal_year=2025,
                                        report_type="annual",
                                    )

        assert result.extraction_run_id == "mock-run-id"
        assert mock_extract.called

    def test_e2e_run_from_existing_run_id(self, tmp_path):
        """Start from an already-created extraction run."""
        import sqlite3
        import uuid

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        report_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'sha256', 'test.pdf', '/tmp/test.pdf', 'hk', "
            "'pdf', 1, '2025-01-01')",
            (report_id,),
        )
        conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, '2025-01-01', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        conn.commit()

        with patch(
            "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
        ):
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
            ):
                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report"
                ) as mock_n:
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                    ) as mock_g:
                        from fin_report_extractor.v2.contracts import (
                            ApprovalDecision,
                            FilingMetadata,
                            NormalizedReport,
                        )

                        mock_n.return_value = NormalizedReport(
                            extraction_run_id=run_id,
                            filing=FilingMetadata(
                                market="hk",
                                company_id="03690",
                                company_name="美团",
                                fiscal_year=2025,
                                report_type="annual",
                            ),
                            statements=[],
                            extraction_errors=[],
                        )
                        mock_g.return_value = ApprovalDecision(status="approved")

                        result = e2e_run(conn, extraction_run_id=run_id)

        assert result.extraction_run_id == run_id

    def test_e2e_run_invalid_input(self, tmp_path):
        """Both pdf_path and extraction_run_id is an error."""
        import sqlite3

        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        conn = sqlite3.connect(":memory:")

        with pytest.raises(ValueError, match="Provide either"):
            e2e_run(conn)
        with pytest.raises(ValueError, match="not both"):
            e2e_run(conn, pdf_path=Path("x"), extraction_run_id="y")
        with pytest.raises(ValueError, match="required"):
            e2e_run(conn, pdf_path=Path("x"))

    def test_e2e_run_fallback_to_pymupdf(self, tmp_path):
        """pdfplumber returns 0 tables → pymupdf is tried."""
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        pdf = tmp_path / "fallback.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        calls = []

        def _mock_extract(conn, report_id, *, extractor=None, **_kw):
            name = type(extractor).__name__ if extractor else "none"
            calls.append(name)
            if "PdfPlumber" in name:
                return type(
                    "summary",
                    (object,),
                    {"table_count": 0, "extraction_run_id": f"run-{name}"},
                )()
            else:
                return type(
                    "summary",
                    (object,),
                    {"table_count": 3, "extraction_run_id": f"run-{name}"},
                )()

        with patch(
            "fin_report_extractor.v2.e2e_pipeline.profile_pdf_for_report"
        ):
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.extract_tables_for_report",
                side_effect=_mock_extract,
            ):
                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
                ):
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
                    ):
                        with patch(
                            "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report"
                        ) as mock_n:
                            with patch(
                                "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                            ) as mock_g:
                                from fin_report_extractor.v2.contracts import (
                                    ApprovalDecision,
                                    FilingMetadata,
                                    NormalizedReport,
                                )

                                mock_n.return_value = NormalizedReport(
                                    extraction_run_id="run-PyMuPDFExtractor",
                                    filing=FilingMetadata(
                                        market="hk",
                                        company_id="03690",
                                        company_name="美团",
                                        fiscal_year=2025,
                                        report_type="annual",
                                    ),
                                    statements=[],
                                    extraction_errors=[],
                                )
                                mock_g.return_value = ApprovalDecision(
                                    status="approved"
                                )

                                result = e2e_run(
                                    conn,
                                    pdf_path=pdf,
                                    market="hk",
                                    company_id="03690",
                                    company_name="美团",
                                    fiscal_year=2025,
                                    report_type="annual",
                                )

        assert "PdfPlumberExtractor" in calls
        assert "PyMuPDFExtractor" in calls
        assert result.extraction_run_id == "run-PyMuPDFExtractor"

    def test_e2e_run_workbook_output(self, tmp_path):
        """With --output, workbook should be created."""
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        pdf = tmp_path / "wb_test.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        output = tmp_path / "result.xlsx"

        with patch(
            "fin_report_extractor.v2.e2e_pipeline.profile_pdf_for_report"
        ):
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.extract_tables_for_report"
            ) as mock_extract:
                mock_extract.return_value.table_count = 1
                mock_extract.return_value.extraction_run_id = "mock-run"
                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
                ):
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
                    ):
                        with patch(
                            "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report"
                        ) as mock_n:
                            with patch(
                                "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                            ) as mock_g:
                                with patch(
                                    "fin_report_extractor.v2.e2e_pipeline.export_double_layer_workbook"
                                ) as mock_wb:
                                    from fin_report_extractor.v2.contracts import (
                                        ApprovalDecision,
                                        FilingMetadata,
                                        NormalizedReport,
                                    )

                                    mock_n.return_value = NormalizedReport(
                                        extraction_run_id="mock-run",
                                        filing=FilingMetadata(
                                            market="hk",
                                            company_id="03690",
                                            company_name="美团",
                                            fiscal_year=2025,
                                            report_type="annual",
                                        ),
                                        statements=[],
                                        extraction_errors=[],
                                    )
                                    mock_g.return_value = ApprovalDecision(
                                        status="approved"
                                    )
                                    mock_wb.return_value = output

                                    result = e2e_run(
                                        conn,
                                        pdf_path=pdf,
                                        market="hk",
                                        company_id="03690",
                                        company_name="美团",
                                        fiscal_year=2025,
                                        report_type="annual",
                                        output_path=output,
                                    )

        assert result.workbook_path == output
        assert mock_wb.called

    def test_e2e_run_publish(self, tmp_path):
        """With analytics_db_path, publish is called."""
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        pdf = tmp_path / "pub_test.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        analytics_db = tmp_path / "analytics.duckdb"

        with patch(
            "fin_report_extractor.v2.e2e_pipeline.profile_pdf_for_report"
        ):
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.extract_tables_for_report"
            ) as mock_extract:
                mock_extract.return_value.table_count = 1
                mock_extract.return_value.extraction_run_id = "mock-run"
                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
                ):
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
                    ):
                        with patch(
                            "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report"
                        ) as mock_n:
                            with patch(
                                "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                            ) as mock_g:
                                # Patch the *target module* of the import, not the
                                # local variable inside e2e_run
                                with patch(
                                    "fin_report_extractor.trusted_publish.publish_trusted_version"
                                ) as mock_publish:
                                    from fin_report_extractor.v2.contracts import (
                                        ApprovalDecision,
                                        FilingMetadata,
                                        NormalizedReport,
                                    )

                                    mock_n.return_value = NormalizedReport(
                                        extraction_run_id="mock-run",
                                        filing=FilingMetadata(
                                            market="hk",
                                            company_id="03690",
                                            company_name="美团",
                                            fiscal_year=2025,
                                            report_type="annual",
                                        ),
                                        statements=[],
                                        extraction_errors=[],
                                    )
                                    mock_g.return_value = ApprovalDecision(
                                        status="approved"
                                    )
                                    mock_publish.return_value = "pub-ver-id"

                                    result = e2e_run(
                                        conn,
                                        pdf_path=pdf,
                                        market="hk",
                                        company_id="03690",
                                        company_name="美团",
                                        fiscal_year=2025,
                                        report_type="annual",
                                        analytics_db_path=analytics_db,
                                    )

        assert result.published_version_id == "pub-ver-id"
        assert mock_publish.called

    def test_e2e_run_fixture_compare_match(self, tmp_path):
        """Fixture comparison against Meituan should match when data is correct."""
        import sqlite3
        import uuid
        from decimal import Decimal

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.contracts import (
            FilingMetadata,
            NormalizedFact,
            NormalizedReport,
            NormalizedStatementGroup,
        )
        from fin_report_extractor.v2.e2e_pipeline import e2e_run
        from fin_report_extractor.v2.fixtures.meituan import (
            MEITUAN_EXPECTED_NORMALIZED,
        )

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        report_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'fixture-sha', 'test.pdf', '/tmp/test.pdf', 'hk', "
            "'pdf', 1, '2025-01-01')",
            (report_id,),
        )
        conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, '2025-01-01', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        conn.commit()

        # Use the exact fixture data so comparison passes
        match_report = NormalizedReport(
            extraction_run_id=run_id,
            filing=FilingMetadata(
                market="hk",
                company_id="03690",
                company_name="美团",
                fiscal_year=2025,
                report_type="annual",
                language="zh_en",
                filing_date="2026-04-24",
            ),
            statements=MEITUAN_EXPECTED_NORMALIZED.statements,
            extraction_errors=[],
        )

        with patch(
            "fin_report_extractor.v2.e2e_pipeline.extract_tables_for_report"
        ) as mock_extract:
            mock_extract.return_value.table_count = 1
            mock_extract.return_value.extraction_run_id = run_id
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
            ):
                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
                ):
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report",
                        return_value=match_report,
                    ):
                        with patch(
                            "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                        ):
                            result = e2e_run(
                                conn,
                                extraction_run_id=run_id,
                                compare_fixture="meituan",
                            )

        assert result.fixture_match is True

    def test_e2e_run_fixture_compare_mismatch(self, tmp_path):
        """Fixture comparison should fail when data doesn't match."""
        import sqlite3
        import uuid
        from decimal import Decimal

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.contracts import (
            FilingMetadata,
            NormalizedFact,
            NormalizedReport,
            NormalizedStatementGroup,
        )
        from fin_report_extractor.v2.e2e_pipeline import e2e_run

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        report_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        conn.execute(
            "insert into reports (report_id, file_sha256, original_filename, "
            "stored_pdf_path, market, source_type, is_text_pdf, created_at) "
            "values (?, 'sha', 'test.pdf', '/tmp/test.pdf', 'hk', "
            "'pdf', 1, '2025-01-01')",
            (report_id,),
        )
        conn.execute(
            "insert into extraction_runs (extraction_run_id, report_id, "
            "run_started_at, status, pipeline_version, rule_pack_version, "
            "extractor_versions_json) "
            "values (?, ?, '2025-01-01', 'succeeded', '0.1.0', '1', '{}')",
            (run_id, report_id),
        )
        conn.commit()

        mismatch_report = NormalizedReport(
            extraction_run_id=run_id,
            filing=FilingMetadata(
                market="hk",
                company_id="03690",
                company_name="美团",
                fiscal_year=2025,
                report_type="annual",
                language="zh_en",
                filing_date="2026-04-24",
            ),
            statements=[
                NormalizedStatementGroup(
                    table_role="statement.balance_sheet",
                    statement_type="balance_sheet",
                    statement_scope="consolidated",
                    facts=[
                        NormalizedFact(
                            concept_id="total_assets",
                            raw_label="資產總計",
                            value=Decimal("999999"),
                            currency="HKD",
                            scale_factor=Decimal("1000000"),
                            unit_confidence=0.99,
                            period_basis="point_in_time",
                            period_value="期末餘額",
                            page_number=5,
                            mapping_confidence=0.95,
                            fact_status="normalized",
                            source_table_role="statement.balance_sheet",
                        ),
                    ],
                    page_range=(5, 5),
                ),
            ],
            extraction_errors=[],
        )

        with patch(
            "fin_report_extractor.v2.e2e_pipeline.extract_tables_for_report"
        ) as mock_extract:
            mock_extract.return_value.table_count = 1
            mock_extract.return_value.extraction_run_id = run_id
            with patch(
                "fin_report_extractor.v2.e2e_pipeline.classify_tables_for_run"
            ):
                with patch(
                    "fin_report_extractor.v2.e2e_pipeline.extract_facts_for_run"
                ):
                    with patch(
                        "fin_report_extractor.v2.e2e_pipeline.extracted_facts_to_normalized_report",
                        return_value=mismatch_report,
                    ):
                        with patch(
                            "fin_report_extractor.v2.e2e_pipeline.run_approval_gate"
                        ):
                            result = e2e_run(
                                conn,
                                extraction_run_id=run_id,
                                compare_fixture="meituan",
                            )

        assert result.fixture_match is False


class TestE2EFixtureComparison:
    """Test the fixture comparison helper directly."""

    def test_unknown_fixture_returns_false(self):
        from fin_report_extractor.v2.e2e_pipeline import _compare_against_fixture
        from fin_report_extractor.v2.contracts import (
            FilingMetadata,
            NormalizedReport,
        )

        report = NormalizedReport(
            extraction_run_id="test",
            filing=FilingMetadata(
                market="hk",
                company_id="03690",
                company_name="美团",
                fiscal_year=2025,
                report_type="annual",
            ),
            statements=[],
            extraction_errors=[],
        )
        assert _compare_against_fixture(report, "nonexistent", "hk") is False

    def test_missing_statement_returns_false(self):
        from fin_report_extractor.v2.e2e_pipeline import _compare_against_fixture

        from fin_report_extractor.v2.contracts import (
            FilingMetadata,
            NormalizedFact,
            NormalizedReport,
            NormalizedStatementGroup,
        )
        from decimal import Decimal

        report = NormalizedReport(
            extraction_run_id="test",
            filing=FilingMetadata(
                market="hk",
                company_id="03690",
                company_name="美团",
                fiscal_year=2025,
                report_type="annual",
                language="zh_en",
                filing_date="2026-04-24",
            ),
            statements=[
                NormalizedStatementGroup(
                    table_role="statement.balance_sheet",
                    statement_type="balance_sheet",
                    statement_scope="consolidated",
                    facts=[
                        NormalizedFact(
                            concept_id="total_assets",
                            raw_label="資產總計",
                            value=Decimal("300000"),
                            currency="HKD",
                            scale_factor=Decimal("1000000"),
                            unit_confidence=0.99,
                            period_basis="point_in_time",
                            period_value="期末餘額",
                            page_number=5,
                            mapping_confidence=0.95,
                            fact_status="normalized",
                            source_table_role="statement.balance_sheet",
                        ),
                    ],
                    page_range=(5, 5),
                ),
            ],
            extraction_errors=[],
        )

        assert _compare_against_fixture(report, "meituan", "hk") is False
