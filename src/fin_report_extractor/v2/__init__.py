"""v2 abstraction layer: input/output contracts, adapter, gate, and workbook.

This package builds contracts ON TOP of the existing pipeline without
replacing any existing code.  It makes the pipeline testable via
deterministic fixtures and provides the FilingPackage (input boundary)
and NormalizedReport (output boundary) data contracts.
"""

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

__all__ = [
    "ApprovalDecision",
    "FilingMetadata",
    "FilingPackage",
    "FilingSource",
    "NormalizedFact",
    "NormalizedReport",
    "NormalizedStatementGroup",
    "QAFlag",
]
