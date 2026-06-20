"""Tests for v2 data contracts: FilingPackage, NormalizedReport, QAFlag."""

from decimal import Decimal

from fin_report_extractor.v2.contracts import (
    ApprovalDecision,
    FilingMetadata,
    FilingPackage,
    FilingSource,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
    QAFlag,
)


class TestFilingPackage:
    def test_filing_source_defaults(self):
        s = FilingSource(source_type="local_file", source_path="/tmp/test.pdf")
        assert s.file_hash is None
        assert s.download_timestamp is None

    def test_filing_metadata_required(self):
        m = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )
        assert m.language is None

    def test_filing_package_roundtrip(self):
        meta = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )
        source = FilingSource(
            source_type="local_file",
            source_path="/tmp/test.pdf",
            file_hash="abc123",
        )
        pkg = FilingPackage(
            filing_id="test-id",
            source=source,
            metadata=meta,
            raw_pdf_path="/tmp/test.pdf",
        )
        assert pkg.filing_id == "test-id"
        assert pkg.metadata.company_name == "美团"
        assert pkg.source.file_hash == "abc123"


class TestNormalizedReport:
    def test_normalized_fact_with_value(self):
        fact = NormalizedFact(
            concept_id="total_assets",
            raw_label="资产总计",
            value=Decimal("100000"),
            currency="CNY",
            scale_factor=Decimal("1"),
            unit_confidence=0.99,
            period_basis="point_in_time",
            period_value="期末余额",
            page_number=5,
            mapping_confidence=0.95,
            fact_status="normalized",
            source_table_role="statement.balance_sheet",
        )
        assert fact.value == Decimal("100000")
        assert fact.unit_confidence == 0.99

    def test_normalized_fact_null_value(self):
        fact = NormalizedFact(
            concept_id="total_assets",
            raw_label="资产总计",
            value=None,
            currency=None,
            scale_factor=None,
            unit_confidence=0.0,
            period_basis="point_in_time",
            period_value=None,
            page_number=0,
            mapping_confidence=0.0,
            fact_status="needs_review",
            source_table_role="statement.balance_sheet",
        )
        assert fact.value is None
        assert fact.fact_status == "needs_review"

    def test_normalized_statement_group(self):
        facts = [
            NormalizedFact(
                concept_id="total_assets",
                raw_label="资产总计",
                value=Decimal("100"),
                currency="CNY",
                scale_factor=Decimal("1"),
                unit_confidence=0.99,
                period_basis="point_in_time",
                period_value="期末余额",
                page_number=5,
                mapping_confidence=0.95,
                fact_status="normalized",
                source_table_role="statement.balance_sheet",
            )
        ]
        group = NormalizedStatementGroup(
            table_role="statement.balance_sheet",
            statement_type="balance_sheet",
            statement_scope="consolidated",
            facts=facts,
            page_range=(5, 5),
        )
        assert len(group.facts) == 1
        assert group.statement_type == "balance_sheet"

    def test_normalized_report(self):
        meta = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )
        report = NormalizedReport(
            extraction_run_id="test-run",
            filing=meta,
            statements=[],
            extraction_errors=[],
        )
        assert report.extraction_run_id == "test-run"
        assert report.filing.company_id == "03690"


class TestQAFlags:
    def test_qa_flag_severity(self):
        flag = QAFlag(
            severity="error",
            category="missing_concept",
            message="Missing concept: total_assets",
        )
        assert flag.severity == "error"

    def test_approval_decision_defaults(self):
        d = ApprovalDecision(status="approved")
        assert d.qa_flags == []
        assert d.completeness == {}
        assert d.approved_at is None
