"""#20 — E2E pipeline orchestrator.

Runs the full extraction-to-workbook pipeline on a single filing,
coordinating existing v1 modules and the v2 layer.

Pipeline steps
--------------
1. REGISTER   — ``import_pdf.register_pdf()``
2. PROFILE    — ``pdf_profiler.profile_pdf_for_report()``
3. EXTRACT    — ``extraction_runs.extract_tables_for_report()``
               (pdfplumber → pymupdf fallback on 0 tables)
4. CLASSIFY   — ``table_classifier.classify_tables_for_run()``
5. FACTS      — ``fact_extractor.extract_facts_for_run()``
6. VALIDATE   — ``validation_runner.validate_extraction_run()``
7. NORMALIZE  — ``v2.fact_converter.extracted_facts_to_normalized_report()``
8. APPROVAL   — ``v2.approval_gate.run_approval_gate()``
9. WORKBOOK   — ``v2.double_layer_workbook.export_double_layer_workbook()``
10. PUBLISH   — (optional) ``trusted_publish.publish_trusted_version()``
11. COMPARE   — (optional) compare against a known fixture
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from sqlite3 import Connection

from fin_report_extractor.extraction_runs import extract_tables_for_report
from fin_report_extractor.extractors import PdfPlumberExtractor, PyMuPDFExtractor
from fin_report_extractor.fact_extractor import extract_facts_for_run
from fin_report_extractor.import_pdf import register_pdf
from fin_report_extractor.pdf_profiler import profile_pdf_for_report
from fin_report_extractor.table_classifier import classify_tables_for_run
from fin_report_extractor.validation_runner import validate_extraction_run
from fin_report_extractor.v2.approval_gate import run_approval_gate
from fin_report_extractor.v2.contracts import (
    ApprovalDecision,
    NormalizedReport,
)
from fin_report_extractor.v2.double_layer_workbook import (
    export_double_layer_workbook,
)
from fin_report_extractor.v2.fact_converter import (
    extracted_facts_to_normalized_report,
)

# ─────────────────────────────────────────────────────────────────────
#  Result type
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class E2ERunResult:
    """Complete output of one E2E pipeline run."""

    extraction_run_id: str
    report_id: str
    normalized_report: NormalizedReport
    approval_decision: ApprovalDecision
    workbook_path: Path | None = None
    published_version_id: str | None = None
    fixture_match: bool | None = None


# ─────────────────────────────────────────────────────────────────────
#  Main entry point
# ─────────────────────────────────────────────────────────────────────


def e2e_run(
    conn: Connection,
    *,
    # Source: local PDF or existing extraction_run_id
    pdf_path: Path | None = None,
    extraction_run_id: str | None = None,
    # Registration metadata (needed when pdf_path is given)
    market: str | None = None,
    company_id: str | None = None,
    company_name: str | None = None,
    fiscal_year: int | None = None,
    report_type: str | None = None,
    # Pipeline options
    rules_root: Path = Path("rules"),
    output_path: Path | None = None,
    analytics_db_path: Path | None = None,
    # Optional fixture comparison
    compare_fixture: str | None = None,
) -> E2ERunResult:
    """Run the full v2 pipeline end-to-end.

    Provide *pdf_path* to start from a local PDF, or *extraction_run_id*
    to resume from an existing extraction run (skipping steps 1-3).

    Returns an ``E2ERunResult`` with the normalised report, approval
    decision, and optional workbook path / publish ID / fixture match.
    """
    # ── Step 0: validate inputs ──────────────────────────────────────
    if pdf_path is None and extraction_run_id is None:
        raise ValueError("Provide either pdf_path or extraction_run_id")
    if pdf_path and extraction_run_id:
        raise ValueError("Provide pdf_path or extraction_run_id, not both")
    if pdf_path and not all([market, fiscal_year, report_type]):
        raise ValueError("market, fiscal_year, and report_type required with pdf_path")

    rules_root = Path(rules_root)

    # ── Step 1–3: registration & extraction (if starting from PDF) ──
    if pdf_path:
        report_id = register_pdf(
            conn,
            pdf_path,
            stored_pdf_path=str(pdf_path.resolve()),
            market=market,
            company_id=company_id,
            company_name=company_name,
            fiscal_year=fiscal_year,
            report_type=report_type,
        )
        profile_pdf_for_report(conn, report_id)

        # Try pdfplumber first, fall back to pymupdf on 0 tables
        # or when all extracted tables are single-column noise (common in HK PDFs)
        summary = extract_tables_for_report(
            conn,
            report_id,
            extractor=PdfPlumberExtractor(),
        )
        run_id = summary.extraction_run_id
        extractor_name = "pdfplumber"

        should_fallback = summary.table_count == 0
        if not should_fallback and summary.table_count > 0:
            # Check table quality: if most tables are single-column noise,
            # pdfplumber likely missed the real table structure (common in
            # annual reports with complex layouts)
            col_dist = conn.execute(
                """
                select column_count, count(*) from raw_tables
                where extraction_run_id = ?
                group by column_count
                """,
                (run_id,),
            ).fetchall()
            if col_dist:
                single_col = sum(c[1] for c in col_dist if c[0] == 1)
                total = sum(c[1] for c in col_dist)
                single_col_pct = single_col / total if total > 0 else 0
                if single_col_pct > 0.5 and total > 5:
                    should_fallback = True

        if should_fallback:
            summary = extract_tables_for_report(
                conn,
                report_id,
                extractor=PyMuPDFExtractor(),
            )
            run_id = summary.extraction_run_id
            extractor_name = "pymupdf"
    else:
        # Resume from existing run
        run_id = extraction_run_id  # type: ignore[assignment]
        row = conn.execute(
            "select report_id from extraction_runs where extraction_run_id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown extraction_run_id: {run_id}")
        report_id = str(row[0])
        extractor_name = "resume"

    # ── Step 4: classify ─────────────────────────────────────────────
    classify_tables_for_run(conn, run_id, rules_root=rules_root)

    # ── Step 5: extract facts ────────────────────────────────────────
    extract_facts_for_run(conn, run_id, rules_root=rules_root)

    # ── Step 6: validate ─────────────────────────────────────────────
    try:
        validate_extraction_run(conn, run_id, rules_root=rules_root)
    except Exception:
        # Validation is advisory — continue even on failure
        pass

    # ── Step 7: normalise ────────────────────────────────────────────
    report = extracted_facts_to_normalized_report(
        conn, run_id, rules_root=rules_root
    )

    # ── Step 8: approval gate ────────────────────────────────────────
    approval = run_approval_gate(
        conn, report, market=market or report.filing.market
    )

    # ── Step 9: workbook ─────────────────────────────────────────────
    workbook: Path | None = None
    if output_path:
        workbook = export_double_layer_workbook(
            conn,
            run_id,
            output_path=output_path,
            approval=approval,
            market=market or report.filing.market,
            rules_root=rules_root,
        )

    # ── Step 10: publish (optional) ──────────────────────────────────
    published_id: str | None = None
    if analytics_db_path:
        try:
            from fin_report_extractor.trusted_publish import (
                publish_trusted_version,
            )

            published_id = publish_trusted_version(
                conn,
                analytics_db_path,
                run_id,
                notes=f"E2E pipeline ({extractor_name})",
            )
        except ValueError as exc:
            # No publishable facts is not fatal
            if "No publishable facts" not in str(exc):
                raise

    # ── Step 11: fixture comparison (optional) ───────────────────────
    fixture_match: bool | None = None
    if compare_fixture:
        fixture_match = _compare_against_fixture(
            report, compare_fixture, market or report.filing.market
        )

    return E2ERunResult(
        extraction_run_id=run_id,
        report_id=report_id,
        normalized_report=report,
        approval_decision=approval,
        workbook_path=workbook,
        published_version_id=published_id,
        fixture_match=fixture_match,
    )


# ─────────────────────────────────────────────────────────────────────
#  Fixture comparison
# ─────────────────────────────────────────────────────────────────────


def _compare_against_fixture(
    actual: NormalizedReport,
    fixture_name: str,
    market: str,
) -> bool:
    """Compare *actual* against a known fixture.

    Currently supports: ``"meituan"`` (HK, 美团 2025).
    """
    if fixture_name == "meituan" and market == "hk":
        from fin_report_extractor.v2.fixtures.meituan import (
            MEITUAN_EXPECTED_NORMALIZED,
        )

        expected = MEITUAN_EXPECTED_NORMALIZED

        # Compare by statement group
        actual_map = {s.table_role: s for s in actual.statements}
        expected_map = {s.table_role: s for s in expected.statements}

        for role in expected_map:
            if role not in actual_map:
                return False
            expected_facts = {f.concept_id: f for f in expected_map[role].facts}
            actual_facts = {f.concept_id: f for f in actual_map[role].facts}

            for cid, ef in expected_facts.items():
                af = actual_facts.get(cid)
                if af is None:
                    return False
                if af.value != ef.value:
                    return False

        return True

    return False
