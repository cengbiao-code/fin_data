"""#14 / #16 — Input/output data contracts for the v2 pipeline.

FilingPackage (input boundary)
    What is known about a filing BEFORE any extraction runs.

NormalizedReport (output boundary)
    Structured financial statements AFTER extraction and normalisation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

# ─────────────────────────────────────────────────────────────────────
#  INPUT BOUNDARY  —  FilingPackage
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FilingSource:
    """Provenance of a filing — how it was obtained."""

    source_type: Literal["local_file", "hkex_url", "ir_url"]
    source_path: str
    file_hash: str | None = None
    download_timestamp: str | None = None


@dataclass(frozen=True)
class FilingMetadata:
    """Metadata known at filing registration time."""

    market: str  # "hk" | "us" | "a_share"
    company_id: str
    company_name: str
    fiscal_year: int
    report_type: str  # "annual" | "semiannual" | "quarterly"
    language: str | None = None  # "zh", "en", "zh_en"
    filing_date: str | None = None


@dataclass(frozen=True)
class FilingPackage:
    """Complete input contract for one filing.

    Contains only information available *before* extraction:
    provenance, metadata, and raw text/table snippets for testing.
    """

    filing_id: str
    source: FilingSource
    metadata: FilingMetadata
    raw_pdf_path: str | None = None
    page_count: int | None = None
    page_text_samples: dict[int, str] = field(default_factory=dict)
    table_snippets: list[dict] = field(default_factory=list)


# ─────────────────────────────────────────────────────────────────────
#  OUTPUT BOUNDARY  —  NormalizedReport
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class NormalizedFact:
    """One normalised fact within a statement group."""

    concept_id: str
    raw_label: str
    value: Decimal | None
    currency: str | None
    scale_factor: Decimal | None
    unit_confidence: float
    period_basis: str  # "point_in_time" | "cumulative" | "single_period"
    period_value: str | None  # e.g. "期末余额", "本期发生额"
    page_number: int
    mapping_confidence: float
    fact_status: str  # "normalized" | "needs_review"
    source_table_role: str


@dataclass(frozen=True)
class NormalizedStatementGroup:
    """One financial statement (BS / IS / CF) with its normalised facts."""

    table_role: str  # "statement.balance_sheet" | …
    statement_type: str  # "balance_sheet" | "income_statement" | "cash_flow"
    statement_scope: str  # "consolidated" | "parent" | "unknown"
    facts: list[NormalizedFact]
    page_range: tuple[int, int]


@dataclass(frozen=True)
class NormalizedReport:
    """Complete normalised output for one extraction run."""

    extraction_run_id: str
    filing: FilingMetadata
    statements: list[NormalizedStatementGroup]
    extraction_errors: list[str]


# ─────────────────────────────────────────────────────────────────────
#  QA / APPROVAL  —  ApprovalDecision
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class QAFlag:
    """A single QA issue raised during the approval gate."""

    severity: Literal["error", "warning", "info"]
    category: str  # "missing_concept" | "validation_failure" | "unit_issue" | …
    message: str
    statement_type: str | None = None
    involved_concepts: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ApprovalDecision:
    """Result of the approval gate for one extraction run."""

    status: Literal["approved", "needs_review", "rejected"]
    qa_flags: list[QAFlag] = field(default_factory=list)
    completeness: dict[str, bool] = field(default_factory=dict)
    approved_at: str | None = None
