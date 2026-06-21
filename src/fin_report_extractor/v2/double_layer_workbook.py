"""#18 — Double-layer Excel workbook.

A single ``.xlsx`` file with three groups of worksheets:

Layer 1 (raw)
    ``raw_balance_sheet``, ``raw_income_statement``, ``raw_cash_flow``
    Cells directly from ``raw_cells`` with their extraction metadata.

Layer 2 (normalised)
    ``balance_sheet``, ``income_statement``, ``cash_flow``
    Normalised facts from ``NormalizedReport`` — one row per concept.

QA / Gate
    ``qa_flags``, ``approval_summary``
    QA-flag details and the high-level approval decision.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from fin_report_extractor.v2.approval_gate import run_approval_gate
from fin_report_extractor.v2.contracts import (
    ApprovalDecision,
    NormalizedFact,
    NormalizedReport,
    NormalizedStatementGroup,
)
from fin_report_extractor.v2.fact_converter import (
    extracted_facts_to_normalized_report,
)

# ─────────────────────────────────────────────────────────────────────
#  Styles
# ─────────────────────────────────────────────────────────────────────

_HEADER_FILL = PatternFill("solid", fgColor="E8E8E8")
_HEADER_FONT = Font(bold=True)
_LEFT_ALIGN = Alignment(horizontal="left", vertical="top")
_RIGHT_ALIGN = Alignment(horizontal="right", vertical="top")
_WRAP = Alignment(wrap_text=True, vertical="top")


def _style_header(ws: Any, num_cols: int) -> None:
    for col in range(1, num_cols + 1):
        cell = ws.cell(row=1, column=col)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center")


def _auto_width(ws: Any, num_cols: int, *, max_width: int = 50) -> None:
    for col in range(1, num_cols + 1):
        lengths: list[int] = []
        for row_cells in ws.iter_rows(
            min_col=col, max_col=col, values_only=True
        ):
            val = row_cells[0]
            if val is not None:
                lengths.append(min(len(str(val)), max_width))
        best = max(lengths) + 2 if lengths else 12
        ws.column_dimensions[get_column_letter(col)].width = best


# ─────────────────────────────────────────────────────────────────────
#  Layer 1 — Raw data from SQLite
# ─────────────────────────────────────────────────────────────────────

_RAW_HEADERS = [
    "fact_id",
    "page",
    "row_label",
    "value_text",
    "concept_id",
    "confidence",
    "unit",
    "fact_status",
]


def _write_raw_sheet(
    ws: Any,
    conn: Connection,
    extraction_run_id: str,
    table_role: str,
    sheet_label: str,
) -> None:
    ws.title = f"raw_{sheet_label}"

    for col_idx, header in enumerate(_RAW_HEADERS, 1):
        ws.cell(row=1, column=col_idx, value=header)

    rows = conn.execute(
        """
        select fact_id, page_number, raw_label, raw_value,
               normalized_concept_id, mapping_confidence, currency, fact_status
        from extracted_facts
        where extraction_run_id = ?
          and table_role = ?
        order by page_number, rowid
        """,
        (extraction_run_id, table_role),
    ).fetchall()

    for r_idx, row in enumerate(rows, 2):
        for c_idx, val in enumerate(row, 1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            if c_idx <= 3:
                cell.alignment = _LEFT_ALIGN
            else:
                cell.alignment = _RIGHT_ALIGN

    _style_header(ws, len(_RAW_HEADERS))
    _auto_width(ws, len(_RAW_HEADERS))


# ─────────────────────────────────────────────────────────────────────
#  Layer 2 — Normalised statements from NormalizedReport
# ─────────────────────────────────────────────────────────────────────

_NORM_HEADERS = [
    "concept",
    "label",
    "value",
    "currency",
    "scale",
    "unit_conf",
    "period",
    "page",
    "status",
]


def _write_normalised_sheet(
    ws: Any,
    group: NormalizedStatementGroup,
) -> None:
    ws.title = group.statement_type  # "balance_sheet" etc.

    for col_idx, header in enumerate(_NORM_HEADERS, 1):
        ws.cell(row=1, column=col_idx, value=header)

    for r_idx, fact in enumerate(group.facts, 2):
        ws.cell(row=r_idx, column=1, value=fact.concept_id)
        ws.cell(row=r_idx, column=2, value=fact.raw_label)
        ws.cell(row=r_idx, column=3, value=_fmt_decimal(fact.value))
        ws.cell(row=r_idx, column=4, value=fact.currency)
        ws.cell(row=r_idx, column=5, value=_fmt_decimal(fact.scale_factor))
        ws.cell(row=r_idx, column=6, value=fact.unit_confidence)
        ws.cell(row=r_idx, column=7, value=fact.period_basis)
        ws.cell(row=r_idx, column=8, value=fact.page_number)
        ws.cell(row=r_idx, column=9, value=fact.fact_status)
        for c in range(1, len(_NORM_HEADERS) + 1):
            if c <= 2:
                ws.cell(row=r_idx, column=c).alignment = _LEFT_ALIGN
            else:
                ws.cell(row=r_idx, column=c).alignment = _RIGHT_ALIGN

    _style_header(ws, len(_NORM_HEADERS))
    _auto_width(ws, len(_NORM_HEADERS))


# ─────────────────────────────────────────────────────────────────────
#  QA / Gate sheets
# ─────────────────────────────────────────────────────────────────────

_QA_HEADERS = ["severity", "category", "message", "statement_type", "concepts"]

_APPROVAL_HEADERS = ["field", "value"]


def _write_qa_sheet(ws: Any, decision: ApprovalDecision) -> None:
    ws.title = "qa_flags"

    for col_idx, header in enumerate(_QA_HEADERS, 1):
        ws.cell(row=1, column=col_idx, value=header)

    for r_idx, flag in enumerate(decision.qa_flags, 2):
        ws.cell(row=r_idx, column=1, value=flag.severity)
        ws.cell(row=r_idx, column=2, value=flag.category)
        ws.cell(row=r_idx, column=3, value=flag.message).alignment = _WRAP
        ws.cell(row=r_idx, column=4, value=flag.statement_type)
        ws.cell(row=r_idx, column=5, value=", ".join(flag.involved_concepts))

    _style_header(ws, len(_QA_HEADERS))
    _auto_width(ws, len(_QA_HEADERS))

    # Conditional colour for severity
    for r_idx, flag in enumerate(decision.qa_flags, 2):
        sev_cell = ws.cell(row=r_idx, column=1)
        if flag.severity == "error":
            sev_cell.fill = PatternFill("solid", fgColor="FFDDDD")
        elif flag.severity == "warning":
            sev_cell.fill = PatternFill("solid", fgColor="FFFFEE")


def _write_approval_sheet(ws: Any, decision: ApprovalDecision) -> None:
    ws.title = "approval_summary"

    for col_idx, header in enumerate(_APPROVAL_HEADERS, 1):
        ws.cell(row=1, column=col_idx, value=header)

    pairs = [
        ("status", decision.status),
        ("flag_count", str(len(decision.qa_flags))),
        ("approved_at", decision.approved_at or ""),
    ]
    for stmt_type, is_complete in sorted(decision.completeness.items()):
        pairs.append((f"complete_{stmt_type}", "yes" if is_complete else "no"))

    for r_idx, (field, value) in enumerate(pairs, 2):
        ws.cell(row=r_idx, column=1, value=field)
        ws.cell(row=r_idx, column=2, value=value)

    _style_header(ws, 2)
    _auto_width(ws, 2)


# ─────────────────────────────────────────────────────────────────────
#  Main entry point
# ─────────────────────────────────────────────────────────────────────

_LAYER_1_MAP = [
    ("statement.balance_sheet", "balance_sheet"),
    ("statement.income_statement", "income_statement"),
    ("statement.cash_flow", "cash_flow"),
]


def export_double_layer_workbook(
    conn: Connection,
    extraction_run_id: str,
    *,
    output_path: str | Path,
    approval: ApprovalDecision | None = None,
    market: str | None = None,
    rules_root: str | Path | None = None,
) -> Path:
    """Create the double-layer Excel workbook.

    Steps
    -----
    1. Build a ``NormalizedReport`` from ``extracted_facts``.
    2. Run the approval gate (unless one is passed in).
    3. Write Layer 1 (raw) sheets.
    4. Write Layer 2 (normalised) sheets.
    5. Write QA and approval sheets.
    6. Save and return the output path.
    """
    report = extracted_facts_to_normalized_report(
        conn, extraction_run_id, rules_root=rules_root
    )
    market = market or report.filing.market

    if approval is None:
        approval = run_approval_gate(conn, report, market=market)

    wb = Workbook()

    # ── Layer 1: raw data ────────────────────────────────────────────
    for role, label in _LAYER_1_MAP:
        ws = wb.create_sheet() if wb.sheetnames != ["Sheet"] else wb.active
        _write_raw_sheet(ws, conn, extraction_run_id, role, label)

    # ── Layer 2: normalised statements ───────────────────────────────
    for group in report.statements:
        ws = wb.create_sheet()
        _write_normalised_sheet(ws, group)

    # ── QA / gate ────────────────────────────────────────────────────
    ws_qa = wb.create_sheet()
    _write_qa_sheet(ws_qa, approval)

    ws_approval = wb.create_sheet()
    _write_approval_sheet(ws_approval, approval)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(out))
    return out


# ─────────────────────────────────────────────────────────────────────
#  Internal helpers
# ─────────────────────────────────────────────────────────────────────


def _fmt_decimal(value: Decimal | None) -> str | None:
    if value is None:
        return None
    s = str(value)
    # Strip trailing zeros after decimal point
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s
