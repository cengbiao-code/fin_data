"""Tests for Issue #22 — Language detection and paired filing adapter."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import pytest

from fin_report_extractor.v2.contracts import (
    FilingMetadata,
    FilingPackage,
    FilingSource,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
)
from fin_report_extractor.v2.paired_filing_adapter import (
    PairedFilingAdapter,
    reconcile_paired_facts,
)

# ═══════════════════════════════════════════════════════════════════════
#  Language detector  tests
# ═══════════════════════════════════════════════════════════════════════


class TestLanguageDetectorFilename:
    def _import_lang_detector(self):
        from fin_report_extractor.v2.language_detector import (
            detect_language_from_filename,
        )

        return detect_language_from_filename

    def test_zh_suffix_c(self):
        f = self._import_lang_detector()
        assert f("2026042400180_c.pdf") == "zh"

    def test_zh_suffix_zh(self):
        f = self._import_lang_detector()
        assert f("report_zh.pdf") == "zh"

    def test_en_suffix_e(self):
        f = self._import_lang_detector()
        assert f("2026042400180_e.pdf") == "en"

    def test_en_suffix_en(self):
        f = self._import_lang_detector()
        assert f("annual_report_en.pdf") == "en"

    def test_no_suffix_returns_none(self):
        f = self._import_lang_detector()
        assert f("annual_report.pdf") is None

    def test_pathlib_path(self):
        f = self._import_lang_detector()
        assert f(Path("/tmp/foo_c.pdf")) == "zh"


class TestLanguageDetectorTextSample:
    def _import_detector(self):
        from fin_report_extractor.v2.language_detector import (
            detect_language_from_text_sample,
        )

        return detect_language_from_text_sample

    def test_cjk_heavy_returns_zh(self):
        f = self._import_detector()
        text = "綜合全面收益表 consolidated statement " * 10
        assert len(text) >= 50
        result = f(text)
        assert result == "zh"

    def test_ascii_heavy_returns_en(self):
        f = self._import_detector()
        text = "This is the annual report for the year ended 31 December " * 5
        assert len(text) >= 50
        result = f(text)
        assert result == "en"

    def test_bilingual_returns_zh_en(self):
        f = self._import_detector()
        # Mix of Chinese and English, roughly balanced
        text = "年報Annual Report" * 30
        assert len(text) >= 50
        result = f(text)
        assert result == "zh_en"

    def test_too_short_returns_none(self):
        f = self._import_detector()
        assert f("Short text.") is None


class TestLanguageDetectorDetectLanguage:
    def _import_detect(self):
        from fin_report_extractor.v2.language_detector import detect_language

        return detect_language

    def test_filename_takes_priority(self, tmp_path):
        detect = self._import_detect()
        # Create a file with _c suffix and ASCII content
        pdf = tmp_path / "annual_c.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        # With _c suffix, should return zh regardless of content
        result = detect(pdf, text_sample="Annual report in English")
        assert result == "zh"

    def test_falls_back_to_text_sample(self, tmp_path):
        detect = self._import_detect()
        pdf = tmp_path / "report.pdf"  # no suffix
        pdf.write_bytes(b"%PDF-1.4")
        result = detect(pdf, text_sample="綜合全面收益表" * 10)
        assert result == "zh"

    def test_falls_back_to_en(self, tmp_path):
        detect = self._import_detect()
        pdf = tmp_path / "report.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        result = detect(pdf, text_sample="Annual report financial statements")
        assert result == "en"


# ═══════════════════════════════════════════════════════════════════════
#  PairedFilingAdapter  tests
# ═══════════════════════════════════════════════════════════════════════


class TestPairedFilingAdapter:
    def test_fetch_returns_package_with_dual_paths(self, tmp_path):
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.source_adapter import (
            LocalFileAdapter,
        )

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        # Create two mock PDF files
        zh_pdf = tmp_path / "meituan_c.pdf"
        en_pdf = tmp_path / "meituan_e.pdf"
        zh_pdf.write_bytes(b"%PDF-1.4 chinese version")
        en_pdf.write_bytes(b"%PDF-1.4 english version")

        zh_meta = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )
        en_meta = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="Meituan",
            fiscal_year=2025,
            report_type="annual",
        )

        zh_adapter = LocalFileAdapter(zh_pdf, zh_meta)
        en_adapter = LocalFileAdapter(en_pdf, en_meta)

        paired = PairedFilingAdapter(zh_adapter, en_adapter)
        pkg = paired.fetch_filing_package(conn)

        assert pkg.source.source_type == "paired_zh_en"
        assert pkg.metadata.language == "zh_en"
        assert pkg.metadata.company_name == "美团"  # primary (zh)
        # Verify secondary path is encoded in page_text_samples
        assert "meituan_e.pdf" in pkg.page_text_samples.get("__paired_en_path", "")
        assert "meituan_c.pdf" in pkg.page_text_samples.get("__paired_zh_path", "")

    def test_resolve_report_id_lookup(self, tmp_path):
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.source_adapter import (
            LocalFileAdapter,
        )

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        zh_pdf = tmp_path / "zh.pdf"
        en_pdf = tmp_path / "en.pdf"
        zh_pdf.write_bytes(b"%PDF-1.4 zh")
        en_pdf.write_bytes(b"%PDF-1.4 en")

        zh_meta = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )
        en_meta = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="Meituan",
            fiscal_year=2025,
            report_type="annual",
        )

        zh_adapter = LocalFileAdapter(zh_pdf, zh_meta)
        en_adapter = LocalFileAdapter(en_pdf, en_meta)

        paired = PairedFilingAdapter(zh_adapter, en_adapter)
        pkg = paired.fetch_filing_package(conn)

        # Both report_ids should be recorded and resolvable
        zh_rid = pkg.page_text_samples.get("__paired_zh_report_id", "")
        en_rid = pkg.page_text_samples.get("__paired_en_report_id", "")
        assert zh_rid != ""
        assert en_rid != ""
        assert zh_rid != en_rid

        # Verify they exist in SQLite
        zh_row = conn.execute(
            "select report_id from reports where report_id=?", (zh_rid,)
        ).fetchone()
        en_row = conn.execute(
            "select report_id from reports where report_id=?", (en_rid,)
        ).fetchone()
        assert zh_row is not None
        assert en_row is not None


# ═══════════════════════════════════════════════════════════════════════
#  Fact reconciliation  tests
# ═══════════════════════════════════════════════════════════════════════


class TestReconcilePairedFacts:
    def _make_report(
        self,
        facts: list[NormalizedFact],
        filing: FilingMetadata | None = None,
    ) -> NormalizedReport:
        if filing is None:
            filing = FilingMetadata(
                market="hk",
                company_id="03690",
                company_name="美团",
                fiscal_year=2025,
                report_type="annual",
            )
        # Group facts by table_role
        groups: dict[str, list[NormalizedFact]] = {}
        for f in facts:
            groups.setdefault(f.source_table_role, []).append(f)

        return NormalizedReport(
            extraction_run_id="test-run",
            filing=filing,
            statements=[
                NormalizedStatementGroup(
                    table_role=role,
                    statement_type=role.split(".")[-1],
                    statement_scope="consolidated",
                    facts=role_facts,
                    page_range=(1, 1),
                )
                for role, role_facts in groups.items()
            ],
            extraction_errors=[],
        )

    def test_prefers_higher_confidence(self):
        zh = self._make_report([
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
                mapping_confidence=0.80,
                fact_status="normalized",
                source_table_role="statement.balance_sheet",
            ),
        ])
        en = self._make_report([
            NormalizedFact(
                concept_id="total_assets",
                raw_label="Total assets",
                value=Decimal("300500"),
                currency="HKD",
                scale_factor=Decimal("1000000"),
                unit_confidence=0.99,
                period_basis="point_in_time",
                period_value="At period end",
                page_number=5,
                mapping_confidence=0.95,
                fact_status="normalized",
                source_table_role="statement.balance_sheet",
            ),
        ])

        merged = reconcile_paired_facts(zh, en)
        bs_facts = {
            f.concept_id: f for f in merged.statements[0].facts
        }
        # English has higher confidence, so its value should be kept
        assert bs_facts["total_assets"].value == Decimal("300500")
        assert bs_facts["total_assets"].raw_label == "Total assets"

    def test_merges_complementary_facts(self):
        """zh has BS, en has IS, merged report has both."""
        zh = self._make_report([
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
        ])
        en = self._make_report([
            NormalizedFact(
                concept_id="revenue",
                raw_label="Revenue",
                value=Decimal("320000"),
                currency="HKD",
                scale_factor=Decimal("1000000"),
                unit_confidence=0.99,
                period_basis="cumulative",
                period_value="For the year",
                page_number=3,
                mapping_confidence=0.95,
                fact_status="normalized",
                source_table_role="statement.income_statement",
            ),
        ])

        merged = reconcile_paired_facts(zh, en)
        roles = {g.table_role for g in merged.statements}
        assert "statement.balance_sheet" in roles
        assert "statement.income_statement" in roles
        assert len(merged.statements) == 2

    def test_same_confidence_uses_zh(self):
        """When confidence is equal, zh (first arg) wins."""
        zh = self._make_report([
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
        ])
        en = self._make_report([
            NormalizedFact(
                concept_id="total_assets",
                raw_label="Total assets",
                value=Decimal("300000"),
                currency="HKD",
                scale_factor=Decimal("1000000"),
                unit_confidence=0.99,
                period_basis="point_in_time",
                period_value="At period end",
                page_number=5,
                mapping_confidence=0.95,
                fact_status="normalized",
                source_table_role="statement.balance_sheet",
            ),
        ])

        merged = reconcile_paired_facts(zh, en)
        bs_facts = {
            f.concept_id: f for f in merged.statements[0].facts
        }
        # zh wins on tie
        assert bs_facts["total_assets"].raw_label == "資產總計"

    def test_merges_errors_from_both(self):
        zh = NormalizedReport(
            extraction_run_id="test",
            filing=FilingMetadata(
                market="hk", company_id="03690", company_name="美团",
                fiscal_year=2025, report_type="annual",
            ),
            statements=[],
            extraction_errors=["zh error"],
        )
        en = NormalizedReport(
            extraction_run_id="test",
            filing=FilingMetadata(
                market="hk", company_id="03690", company_name="Meituan",
                fiscal_year=2025, report_type="annual",
            ),
            statements=[],
            extraction_errors=["en error"],
        )
        merged = reconcile_paired_facts(zh, en)
        assert "zh error" in merged.extraction_errors
        assert "en error" in merged.extraction_errors
