"""#19 — Meituan 2025 annual report (HK) deterministic fixture.

This module contains zero PDF content — only structured Python data
that the pipeline can compare against.

Sections
--------
- ``MEITUAN_FILING_METADATA`` — registration metadata
- ``create_meituan_filing_package()`` — mock FilingPackage for dry-run
- ``MEITUAN_PAGE_TEXT_SAMPLES`` — small deterministic text snippets
- ``MEITUAN_TABLE_SNIPPETS`` — small table region fragments
- ``MEITUAN_EXPECTED_NORMALIZED`` — expected NormalizedReport output
- ``MEITUAN_EXPECTED_QA`` — expected ApprovalDecision after gate
"""

from __future__ import annotations

from dataclasses import field
from decimal import Decimal
from typing import Any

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

# ═════════════════════════════════════════════════════════════════════
#  Filing metadata
# ═════════════════════════════════════════════════════════════════════

MEITUAN_FILING_METADATA = FilingMetadata(
    market="hk",
    company_id="03690",
    company_name="美团",
    fiscal_year=2025,
    report_type="annual",
    language="zh_en",
    filing_date="2026-04-24",
)

# ═════════════════════════════════════════════════════════════════════
#  Page text samples  (deterministic, not full pages)
# ═════════════════════════════════════════════════════════════════════

MEITUAN_PAGE_TEXT_SAMPLES: dict[int, str] = {
    1: (
        "美團 截至二零二五年十二月三十一日止年度 年報 "
        "Meituan Annual Report 2025"
    ),
    3: (
        "綜合全面收益表 consolidated statement of comprehensive income "
        "截至二零二五年十二月三十一日止年度"
    ),
    5: (
        "綜合財務狀況表 consolidated balance sheet "
        "於二零二五年十二月三十一日"
    ),
    7: (
        "綜合現金流量表 consolidated statement of cash flows "
        "截至二零二五年十二月三十一日止年度"
    ),
}

# ═════════════════════════════════════════════════════════════════════
#  Table snippets  (small fragments of detected table regions)
# ═════════════════════════════════════════════════════════════════════

MEITUAN_TABLE_SNIPPETS: list[dict[str, Any]] = [
    {
        "page": 3,
        "title": "綜合全面收益表",
        "labels": ["收入", "經營溢利", "年內溢利"],
    },
    {
        "page": 5,
        "title": "綜合財務狀況表",
        "labels": [
            "非流動資產",
            "流動資產",
            "資產總計",
            "非流動負債",
            "流動負債",
            "負債總計",
            "權益總計",
        ],
    },
    {
        "page": 7,
        "title": "綜合現金流量表",
        "labels": [
            "經營活動所得現金淨額",
            "投資活動所用現金淨額",
            "融資活動所得現金淨額",
        ],
    },
]

# ═════════════════════════════════════════════════════════════════════
#  Expected normalised output  (NormalizedReport)
# ═════════════════════════════════════════════════════════════════════
#  Values are approximate Meituan 2025 figures (HKD '000 000).

_MEITUAN_BS_FACTS = [
    NormalizedFact(
        concept_id="total_non_current_assets",
        raw_label="非流動資產",
        value=Decimal("120000"),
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
    NormalizedFact(
        concept_id="total_current_assets",
        raw_label="流動資產",
        value=Decimal("180000"),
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
    NormalizedFact(
        concept_id="total_non_current_liabilities",
        raw_label="非流動負債",
        value=Decimal("50000"),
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
    NormalizedFact(
        concept_id="total_current_liabilities",
        raw_label="流動負債",
        value=Decimal("70000"),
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
    NormalizedFact(
        concept_id="total_liabilities",
        raw_label="負債總計",
        value=Decimal("120000"),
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
    NormalizedFact(
        concept_id="total_equity",
        raw_label="權益總計",
        value=Decimal("180000"),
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
]

_MEITUAN_IS_FACTS = [
    NormalizedFact(
        concept_id="revenue",
        raw_label="收入",
        value=Decimal("320000"),
        currency="HKD",
        scale_factor=Decimal("1000000"),
        unit_confidence=0.99,
        period_basis="cumulative",
        period_value="本期金額",
        page_number=3,
        mapping_confidence=0.95,
        fact_status="normalized",
        source_table_role="statement.income_statement",
    ),
    NormalizedFact(
        concept_id="net_profit",
        raw_label="年內溢利",
        value=Decimal("25000"),
        currency="HKD",
        scale_factor=Decimal("1000000"),
        unit_confidence=0.99,
        period_basis="cumulative",
        period_value="本期金額",
        page_number=3,
        mapping_confidence=0.95,
        fact_status="normalized",
        source_table_role="statement.income_statement",
    ),
]

_MEITUAN_CF_FACTS = [
    NormalizedFact(
        concept_id="net_cash_from_operating",
        raw_label="經營活動所得現金淨額",
        value=Decimal("45000"),
        currency="HKD",
        scale_factor=Decimal("1000000"),
        unit_confidence=0.99,
        period_basis="cumulative",
        period_value="本期金額",
        page_number=7,
        mapping_confidence=0.95,
        fact_status="normalized",
        source_table_role="statement.cash_flow",
    ),
    NormalizedFact(
        concept_id="net_cash_used_in_investing",
        raw_label="投資活動所用現金淨額",
        value=Decimal("-12000"),
        currency="HKD",
        scale_factor=Decimal("1000000"),
        unit_confidence=0.99,
        period_basis="cumulative",
        period_value="本期金額",
        page_number=7,
        mapping_confidence=0.95,
        fact_status="normalized",
        source_table_role="statement.cash_flow",
    ),
    NormalizedFact(
        concept_id="net_cash_from_financing",
        raw_label="融資活動所得現金淨額",
        value=Decimal("-8000"),
        currency="HKD",
        scale_factor=Decimal("1000000"),
        unit_confidence=0.99,
        period_basis="cumulative",
        period_value="本期金額",
        page_number=7,
        mapping_confidence=0.95,
        fact_status="normalized",
        source_table_role="statement.cash_flow",
    ),
]

MEITUAN_EXPECTED_NORMALIZED = NormalizedReport(
    extraction_run_id="fixture-meituan-2025",
    filing=MEITUAN_FILING_METADATA,
    statements=[
        NormalizedStatementGroup(
            table_role="statement.balance_sheet",
            statement_type="balance_sheet",
            statement_scope="consolidated",
            facts=_MEITUAN_BS_FACTS,
            page_range=(5, 5),
        ),
        NormalizedStatementGroup(
            table_role="statement.income_statement",
            statement_type="income_statement",
            statement_scope="consolidated",
            facts=_MEITUAN_IS_FACTS,
            page_range=(3, 3),
        ),
        NormalizedStatementGroup(
            table_role="statement.cash_flow",
            statement_type="cash_flow",
            statement_scope="consolidated",
            facts=_MEITUAN_CF_FACTS,
            page_range=(7, 7),
        ),
    ],
    extraction_errors=[],
)

# ═════════════════════════════════════════════════════════════════════
#  Expected QA / approval
# ═════════════════════════════════════════════════════════════════════

MEITUAN_EXPECTED_QA = ApprovalDecision(
    status="needs_review",
    qa_flags=[
        QAFlag(
            severity="warning",
            category="missing_concept",
            message=(
                "balance_sheet missing: 负债合计 / 負債總計 / total liabilities"
            ),
            statement_type="statement.balance_sheet",
            involved_concepts=["负债合计", "負債總計", "total liabilities"],
        ),
    ],
    completeness={
        "balance_sheet": True,
        "income_statement": True,
        "cash_flow": True,
    },
)


# ═════════════════════════════════════════════════════════════════════
#  Factory function
# ═════════════════════════════════════════════════════════════════════


def create_meituan_filing_package() -> FilingPackage:
    """Build a mock ``FilingPackage`` from fixture data.

    The returned FilingPackage is self-contained — no PDF file needed.
    """
    return FilingPackage(
        filing_id="fixture-meituan-2025",
        source=FilingSource(
            source_type="local_file",
            source_path="fixtures/meituan.py",
            file_hash="meituan-fixture-sha256",
        ),
        metadata=MEITUAN_FILING_METADATA,
        raw_pdf_path=None,
        page_count=10,
        page_text_samples=MEITUAN_PAGE_TEXT_SAMPLES,
        table_snippets=MEITUAN_TABLE_SNIPPETS,
    )
