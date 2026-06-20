"""#14 / #15 — SourceAdapter abstraction and concrete input strategies.

SourceAdapter is the abstraction over *where* a filing comes from.
Each concrete adapter knows how to fetch or locate a filing and
build a FilingPackage from it.

Current scope (Milestone 1):
    - LocalFileAdapter   — wraps existing ``import_pdf.register_pdf()``
    - HKEXUrlAdapter     — stub
    - IRUrlAdapter       — stub
"""

from __future__ import annotations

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
#  URL adapters (stubs — Milestone 2)
# ─────────────────────────────────────────────────────────────────────


class HKEXUrlAdapter(SourceAdapter):
    """Download a filing from the HKEX披露易 website."""

    def __init__(self, url: str, metadata: FilingMetadata) -> None:
        self._url = url
        self._metadata = metadata

    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        raise NotImplementedError("HKEXUrlAdapter is a placeholder for Milestone 2")


class IRUrlAdapter(SourceAdapter):
    """Download a filing from a company Investor Relations page."""

    def __init__(self, url: str, metadata: FilingMetadata) -> None:
        self._url = url
        self._metadata = metadata

    def fetch_filing_package(self, conn: Connection) -> FilingPackage:
        raise NotImplementedError("IRUrlAdapter is a placeholder for Milestone 2")
