"""Tests for Issue #21 — Download policy and URL adapters."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import ANY, MagicMock, patch

import pytest

from fin_report_extractor.v2.download_policy import DownloadPolicy
from fin_report_extractor.v2.source_adapter import (
    HKEXUrlAdapter,
    IRUrlAdapter,
    LocalFileAdapter,
)


# ═══════════════════════════════════════════════════════════════════════
#  DownloadPolicy  tests
# ═══════════════════════════════════════════════════════════════════════


class TestDownloadPolicyValidateUrl:
    def test_allowed_hkex_domain_passes(self):
        policy = DownloadPolicy()
        policy.validate_url("https://www1.hkexnews.hk/2025/meituan.pdf")

    def test_allowed_hkex_root_domain_passes(self):
        policy = DownloadPolicy()
        policy.validate_url("https://hkexnews.hk/filing.pdf")

    def test_blocked_domain_raises_value_error(self):
        policy = DownloadPolicy()
        with pytest.raises(ValueError, match="not in the allowed list"):
            policy.validate_url("https://evil.example.com/filing.pdf")

    def test_custom_allowed_domain(self):
        policy = DownloadPolicy(allowed_domains=["internal.ir.example.com"])
        policy.validate_url("https://internal.ir.example.com/filing.pdf")

    def test_blocked_domain_custom_list(self):
        policy = DownloadPolicy(allowed_domains=["trusted.com"])
        with pytest.raises(ValueError, match="not in the allowed list"):
            policy.validate_url("https://evil.com/filing.pdf")


class TestDownloadPolicyDownload:
    def test_download_creates_file(self, tmp_path):
        policy = DownloadPolicy(
            allowed_domains=["example.com"],
            temp_dir=tmp_path / "dl",
        )
        mock_content = b"%PDF-1.4 test pdf content"

        with patch("fin_report_extractor.v2.download_policy.requests.get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.headers = {}
            mock_get.return_value.iter_content.return_value = [mock_content]
            mock_get.return_value.raise_for_status.return_value = None

            result = policy.download("https://example.com/filing_c.pdf")

        assert result.exists()
        assert result.suffix == ".pdf"
        assert result.read_bytes() == mock_content

    def test_retry_on_transient_error_then_succeeds(self, tmp_path):
        policy = DownloadPolicy(
            allowed_domains=["example.com"],
            temp_dir=tmp_path / "dl",
            max_retries=3,
            retry_delay_seconds=0.01,
        )
        mock_content = b"%PDF-1.4 retried content"

        # Build a successful response mock
        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.headers = {}
        success_resp.iter_content.return_value = [mock_content]
        success_resp.raise_for_status.return_value = None

        with patch("fin_report_extractor.v2.download_policy.requests.get") as mock_get:
            # Fail twice, succeed on third attempt
            mock_get.side_effect = [
                __import__("requests").RequestException("Timeout"),
                __import__("requests").RequestException("Timeout"),
                success_resp,
            ]

            result = policy.download("https://example.com/retry.pdf")

        assert result.exists()
        assert result.read_bytes() == mock_content
        assert mock_get.call_count == 3

    def test_max_retries_exceeded_raises(self, tmp_path):
        policy = DownloadPolicy(
            allowed_domains=["example.com"],
            temp_dir=tmp_path / "dl",
            max_retries=2,
            retry_delay_seconds=0.01,
        )

        with patch("fin_report_extractor.v2.download_policy.requests.get") as mock_get:
            mock_get.side_effect = __import__("requests").RequestException(
                "Always fails"
            )

            with pytest.raises(__import__("requests").RequestException):
                policy.download("https://example.com/fail.pdf")

        assert mock_get.call_count == 2

    def test_rejects_oversized_file_via_content_length(self, tmp_path):
        policy = DownloadPolicy(
            allowed_domains=["example.com"],
            temp_dir=tmp_path / "dl",
            max_file_size_mb=1,
        )

        with patch("fin_report_extractor.v2.download_policy.requests.get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.headers = {"content-length": "2097152"}  # 2 MB
            mock_get.return_value.raise_for_status.return_value = None

            with pytest.raises(ValueError, match="too large"):
                policy.download("https://example.com/huge.pdf")


# ═══════════════════════════════════════════════════════════════════════
#  HKEXUrlAdapter  tests
# ═══════════════════════════════════════════════════════════════════════
#  Note: we mock at the module/class level rather than on the frozen
#  DownloadPolicy instance, because DownloadPolicy is a frozen dataclass
#  and patch.object cannot set attributes on frozen instances.


class TestHKEXUrlAdapter:
    def test_fetch_filing_package_registers_and_returns(self, tmp_path):
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.contracts import FilingMetadata

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        metadata = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )

        dl_dir = tmp_path / "downloads"
        dl_dir.mkdir(parents=True, exist_ok=True)
        download_path = dl_dir / "meituan_c.pdf"
        download_path.write_bytes(b"%PDF-1.4 mock hkex filing")

        adapter = HKEXUrlAdapter(
            url="https://www1.hkexnews.hk/2025/meituan_c.pdf",
            metadata=metadata,
            policy=DownloadPolicy(
                allowed_domains=["www1.hkexnews.hk"],
                temp_dir=dl_dir,
            ),
        )

        with patch(
            "fin_report_extractor.v2.source_adapter.compute_sha256",
            return_value="mock-sha256",
        ):
            with patch(
                "fin_report_extractor.v2.source_adapter._register_downloaded_pdf",
                return_value="mock-report-id",
            ) as mock_register:
                # Mock adapter._policy.download at the method level
                # by patching the method on the DownloadPolicy class
                with patch.object(
                    DownloadPolicy, "download", return_value=download_path
                ):
                    pkg = adapter.fetch_filing_package(conn)

        assert pkg.filing_id == "mock-report-id"
        assert pkg.source.source_type == "hkex_url"
        assert pkg.source.source_path == adapter._url
        assert pkg.source.file_hash == "mock-sha256"
        assert pkg.metadata.company_id == "03690"

        # Verify register was called with expected args
        mock_register.assert_called_once()
        call_args = mock_register.call_args[0]
        assert call_args[0] is conn
        assert isinstance(call_args[1], Path)
        assert call_args[2] is metadata

    def test_rejects_invalid_domain(self):
        from fin_report_extractor.v2.contracts import FilingMetadata

        metadata = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )

        adapter = HKEXUrlAdapter(
            url="https://evil.example.com/malware.pdf",
            metadata=metadata,
            policy=DownloadPolicy(),
        )

        with pytest.raises(ValueError, match="not in the allowed list"):
            adapter.fetch_filing_package(None)  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════════
#  IRUrlAdapter  tests
# ═══════════════════════════════════════════════════════════════════════


class TestIRUrlAdapter:
    def test_fetch_filing_package(self, tmp_path):
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.contracts import FilingMetadata

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        metadata = FilingMetadata(
            market="hk",
            company_id="00700",
            company_name="Tencent",
            fiscal_year=2025,
            report_type="annual",
        )

        dl_dir = tmp_path / "downloads"
        dl_dir.mkdir(parents=True, exist_ok=True)
        download_path = dl_dir / "ar_e.pdf"
        download_path.write_bytes(b"%PDF-1.4 ir filing")

        adapter = IRUrlAdapter(
            url="https://www.doc.irasia.com/tencent/2025/ar_e.pdf",
            metadata=metadata,
            policy=DownloadPolicy(
                allowed_domains=["www.doc.irasia.com"],
                temp_dir=dl_dir,
            ),
        )

        with patch(
            "fin_report_extractor.v2.source_adapter.compute_sha256",
            return_value="mock-sha256-ir",
        ):
            with patch(
                "fin_report_extractor.v2.source_adapter._register_downloaded_pdf",
                return_value="mock-report-id-ir",
            ) as mock_register:
                with patch.object(
                    DownloadPolicy, "download", return_value=download_path
                ):
                    pkg = adapter.fetch_filing_package(conn)

        assert pkg.source.source_type == "ir_url"
        assert pkg.source.file_hash == "mock-sha256-ir"
        mock_register.assert_called_once()

    def test_rejects_invalid_domain(self):
        from fin_report_extractor.v2.contracts import FilingMetadata

        metadata = FilingMetadata(
            market="hk",
            company_id="00700",
            company_name="Tencent",
            fiscal_year=2025,
            report_type="annual",
        )

        adapter = IRUrlAdapter(
            url="https://evil.example.com/malware.pdf",
            metadata=metadata,
        )

        with pytest.raises(ValueError, match="not in the allowed list"):
            adapter.fetch_filing_package(None)  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════════
#  LocalFileAdapter  (existing functionality, regression test)
# ═══════════════════════════════════════════════════════════════════════


class TestLocalFileAdapter:
    def test_fetch_filing_package(self, tmp_path):
        import sqlite3

        from fin_report_extractor.audit_db import initialize_audit_db
        from fin_report_extractor.v2.contracts import FilingMetadata

        db = tmp_path / "audit.sqlite"
        conn = sqlite3.connect(str(db))
        initialize_audit_db(conn)

        pdf = tmp_path / "test.pdf"
        pdf.write_bytes(b"%PDF-1.4 local test")

        metadata = FilingMetadata(
            market="hk",
            company_id="03690",
            company_name="美团",
            fiscal_year=2025,
            report_type="annual",
        )

        adapter = LocalFileAdapter(pdf, metadata)
        pkg = adapter.fetch_filing_package(conn)

        assert pkg.source.source_type == "local_file"
        assert pkg.metadata.company_name == "美团"
        assert "test.pdf" in pkg.source.source_path
