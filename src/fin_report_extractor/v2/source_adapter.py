"""#14 / #15 — SourceAdapter abstraction and concrete input strategies.

SourceAdapter is the abstraction over *where* a filing comes from.
Each concrete adapter knows how to fetch or locate a filing and
build a FilingPackage from it.

Current scope (Milestone 2 — full implementation):
    - LocalFileAdapter   — wraps existing ``import_pdf.register_pdf()``
    - HKEXUrlAdapter     — download from HKEX披露易
    - IRUrlAdapter       — download from company IR websites
"""

from __future__ import annotations

import shutil
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from sqlite3 import Connection

from fin_report_extractor.import_pdf import compute_sha256, register_pdf
from fin_report_extractor.v2.contracts import (
    FilingMetadata,
    FilingPackage,
    FilingSource,
)
from fin_report_extractor.v2.download_policy import DownloadPolicy


class SourceAdapter(ABC):
    """Abstract interface for filing input sources."""

    @abstractmethod
    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        """Obtain or locate the filing and return a FilingPackage.

        The implementation should register the PDF via ``register_pdf()``
        as a side-effect so the pipeline can reference a valid report_id.
        """
        ...


# ─────────────────────────────────────────────────────────────────────
#  Local file adapter
# ─────────────────────────────────────────────────────────────────────


class LocalFileAdapter(SourceAdapter):
    """Read a filing from a local PDF file."""

    def __init__(self, pdf_path: Path, metadata: FilingMetadata) -> None:
        self._pdf_path = pdf_path
        self._metadata = metadata

    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        stored = str(self._pdf_path.resolve())
        _ = register_pdf(
            conn,
            self._pdf_path,
            stored_pdf_path=stored,
            market=self._metadata.market,
            company_id=self._metadata.company_id,
            company_name=self._metadata.company_name,
            fiscal_year=self._metadata.fiscal_year,
            report_type=self._metadata.report_type,
        )

        return FilingPackage(
            filing_id=str(uuid.uuid4()),
            source=FilingSource(
                source_type="local_file",
                source_path=stored,
                file_hash=compute_sha256(self._pdf_path),
            ),
            metadata=self._metadata,
            raw_pdf_path=stored,
        )


# ─────────────────────────────────────────────────────────────────────
#  URL adapters (Milestone 2)
# ─────────────────────────────────────────────────────────────────────

_DATA_DIR = Path("data") / "raw_pdfs"


def _ensure_data_dir() -> Path:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    return _DATA_DIR


def _register_downloaded_pdf(
    conn: Connection,
    download_path: Path,
    metadata: FilingMetadata,
) -> str:
    """Copy *download_path* to the permanent data directory and register it."""
    target = _ensure_data_dir() / download_path.name
    shutil.copy2(str(download_path), str(target))
    return register_pdf(
        conn,
        target,
        stored_pdf_path=str(target.resolve()),
        market=metadata.market,
        company_id=metadata.company_id,
        company_name=metadata.company_name,
        fiscal_year=metadata.fiscal_year,
        report_type=metadata.report_type,
    )


class HKEXUrlAdapter(SourceAdapter):
    """Download a filing from the HKEX披露易 website."""

    def __init__(
        self,
        url: str,
        metadata: FilingMetadata,
        policy: DownloadPolicy | None = None,
    ) -> None:
        self._url = url
        self._metadata = metadata
        self._policy = policy or DownloadPolicy()

    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        download_path = self._policy.download(self._url)
        report_id = _register_downloaded_pdf(conn, download_path, self._metadata)

        stored_path = str(_DATA_DIR / download_path.name)
        return FilingPackage(
            filing_id=report_id,
            source=FilingSource(
                source_type="hkex_url",
                source_path=self._url,
                file_hash=compute_sha256(download_path),
                download_timestamp=None,  # caller can fill after the fact
            ),
            metadata=self._metadata,
            raw_pdf_path=stored_path,
        )


class IRUrlAdapter(SourceAdapter):
    """Download a filing from a company Investor Relations page."""

    def __init__(
        self,
        url: str,
        metadata: FilingMetadata,
        policy: DownloadPolicy | None = None,
    ) -> None:
        self._url = url
        self._metadata = metadata
        self._policy = policy or DownloadPolicy()

    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        download_path = self._policy.download(self._url)
        report_id = _register_downloaded_pdf(conn, download_path, self._metadata)

        stored_path = str(_DATA_DIR / download_path.name)
        return FilingPackage(
            filing_id=report_id,
            source=FilingSource(
                source_type="ir_url",
                source_path=self._url,
                file_hash=compute_sha256(download_path),
                download_timestamp=None,
            ),
            metadata=self._metadata,
            raw_pdf_path=stored_path,
        )
