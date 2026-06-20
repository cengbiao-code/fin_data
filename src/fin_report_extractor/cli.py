from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from fin_report_extractor.audit_db import connect_audit_db, initialize_audit_db
from fin_report_extractor.extraction_runs import extract_tables_for_report
from fin_report_extractor.extractors import PdfPlumberExtractor, PyMuPDFExtractor
from fin_report_extractor.fact_extractor import extract_facts_for_run
from fin_report_extractor.import_pdf import register_pdf
from fin_report_extractor.pdf_font_inspector import inspect_pdf_fonts
from fin_report_extractor.pdf_profiler import profile_pdf_for_report
from fin_report_extractor.review_workbook import export_review_workbook
from fin_report_extractor.statement_workbook import export_statement_workbook
from fin_report_extractor.table_classifier import classify_tables_for_run
from fin_report_extractor.validation_runner import validate_extraction_run
from fin_report_extractor.v2.double_layer_workbook import (
    export_double_layer_workbook,
)


def _init_db(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)
    analytics_path = Path(args.analytics_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    analytics_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
    finally:
        conn.close()

    from fin_report_extractor.analytics_db import initialize_analytics_db

    initialize_analytics_db(analytics_path)
    print(f"Initialized audit DB: {audit_path}")
    print(f"Initialized analytics DB: {analytics_path}")


def _import_pdf(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        report_id = register_pdf(
            conn,
            args.pdf_path,
            stored_pdf_path=args.stored_pdf_path,
            market=args.market,
            company_id=args.company_id,
            company_name=args.company_name,
            fiscal_year=args.fiscal_year,
            report_type=args.report_type,
        )
    finally:
        conn.close()

    print(report_id)


def _extract_tables(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        summary = extract_tables_for_report(
            conn,
            args.report_id,
            extractor=PdfPlumberExtractor(),
        )
    finally:
        conn.close()

    print(
        f"extraction_run_id={summary.extraction_run_id} "
        f"tables={summary.table_count} cells={summary.cell_count}"
    )


def _profile_pdf(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        profile = profile_pdf_for_report(conn, args.report_id)
    finally:
        conn.close()

    print(
        f"report_id={profile.report_id} pages={profile.page_count} "
        f"is_text_pdf={1 if profile.is_text_pdf else 0} "
        f"keyword_pages={profile.keyword_page_count}"
    )


def _classify_tables(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        summary = classify_tables_for_run(
            conn,
            args.extraction_run_id,
            rules_root=Path(args.rules_root),
        )
    finally:
        conn.close()

    print(
        f"extraction_run_id={summary.extraction_run_id} "
        f"classified={summary.classified_count} "
        f"review_required={summary.review_required_count}"
    )


def _extract_facts(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        summary = extract_facts_for_run(
            conn,
            args.extraction_run_id,
            rules_root=Path(args.rules_root),
        )
    finally:
        conn.close()

    print(
        f"extraction_run_id={summary.extraction_run_id} "
        f"facts={summary.fact_count} needs_review={summary.needs_review_count}"
    )


def _validate_run(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        summary = validate_extraction_run(
            conn,
            args.extraction_run_id,
            rules_root=Path(args.rules_root),
        )
    finally:
        conn.close()

    print(
        f"validation_run_id={summary.validation_run_id} "
        f"extraction_run_id={summary.extraction_run_id} "
        f"results={summary.result_count} failed={summary.failed_count}"
    )


def _export_statements(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        output_path = export_statement_workbook(
            conn,
            args.extraction_run_id,
            output_path=args.output or None,
        )
    finally:
        conn.close()

    print(output_path)


def _publish_trusted(args: argparse.Namespace) -> None:
    from fin_report_extractor.trusted_publish import publish_trusted_version

    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        version_id = publish_trusted_version(
            conn,
            Path(args.analytics_db),
            args.extraction_run_id,
            notes=args.notes,
        )
    finally:
        conn.close()

    print(version_id)


def _export_review(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        output_path = export_review_workbook(
            conn,
            args.extraction_run_id,
            output_path=args.output or None,
        )
    finally:
        conn.close()

    print(output_path)


def _parse_pages(value: str | None) -> list[int] | None:
    if value is None:
        return None
    pages: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_text, end_text = part.split("-", 1)
            start = int(start_text)
            end = int(end_text)
            pages.extend(range(start, end + 1))
        else:
            pages.append(int(part))
    return pages or None


def _format_font_inspection_text(report) -> str:
    lines = [
        f"classification: {report.classification}",
        f"producer: {report.producer or 'unknown'}",
        "pages inspected: " + ",".join(str(page) for page in report.pages_inspected),
        f"hk_cmap_fonts: {report.summary['hk_cmap_font_count']}",
        f"fonts_missing_tounicode: {report.summary['fonts_missing_tounicode']}",
        f"candidate_decoders: {report.summary['candidate_decoder_count']}",
    ]
    for page in report.pages:
        if page.decoded_candidates:
            lines.append(f"page {page.page_number} candidate_preview:")
            for candidate in page.decoded_candidates[:3]:
                lines.append(f"  {candidate.strategy}: {candidate.preview}")
    return "\n".join(lines)


def _inspect_pdf_fonts(args: argparse.Namespace) -> None:
    report = inspect_pdf_fonts(
        Path(args.pdf_path),
        pages=_parse_pages(args.pages),
    )
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=True, indent=2))
    else:
        print(_format_font_inspection_text(report))


def _export_pdf_statements(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)

        report_id = register_pdf(
            conn,
            args.pdf_path,
            stored_pdf_path=str(Path(args.pdf_path).resolve()),
            market=args.market,
            company_id=args.company_id,
            company_name=args.company_name,
            fiscal_year=args.fiscal_year,
            report_type=args.report_type,
        )

        profile_pdf_for_report(conn, report_id)

        summary = extract_tables_for_report(
            conn,
            report_id,
            extractor=PdfPlumberExtractor(),
        )
        extraction_run_id = summary.extraction_run_id
        extractor_name = "pdfplumber"

        def _classify_and_export(run_id: str) -> Path:
            classify_tables_for_run(
                conn,
                run_id,
                rules_root=Path(args.rules_root),
            )
            return export_statement_workbook(
                conn,
                run_id,
                output_path=args.output or None,
            )

        # HK and other borderless-table PDFs can yield 0 tables with
        # pdfplumber. Some HKEX PDFs also yield numeric-only tables
        # whose labels are recoverable from PyMuPDF text blocks.
        if summary.table_count == 0:
            summary = extract_tables_for_report(
                conn,
                report_id,
                extractor=PyMuPDFExtractor(),
            )
            extraction_run_id = summary.extraction_run_id
            extractor_name = "pymupdf"

        try:
            output_path = _classify_and_export(extraction_run_id)
        except ValueError as exc:
            if extractor_name == "pymupdf" or "报表不完整" not in str(exc):
                raise
            summary = extract_tables_for_report(
                conn,
                report_id,
                extractor=PyMuPDFExtractor(),
            )
            output_path = _classify_and_export(summary.extraction_run_id)
    finally:
        conn.close()

    print(output_path)


def _export_v2_workbook(args: argparse.Namespace) -> None:
    audit_path = Path(args.audit_db)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        output_path = export_double_layer_workbook(
            conn,
            args.extraction_run_id,
            output_path=args.output or f"/tmp/v2_workbook_{args.extraction_run_id[:8]}.xlsx",
            market=args.market,
        )
    finally:
        conn.close()

    print(output_path)


def _store_three_layer(args: argparse.Namespace) -> None:
    """Store raw / normalized / approved data into DuckDB."""
    from fin_report_extractor.v2.three_layer_store import store_three_layers

    audit_path = Path(args.audit_db)
    analytics_path = Path(args.analytics_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    analytics_path.parent.mkdir(parents=True, exist_ok=True)

    from fin_report_extractor.analytics_db import initialize_analytics_db

    initialize_analytics_db(analytics_path)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)
        summary = store_three_layers(
            conn, analytics_path, args.extraction_run_id
        )
    finally:
        conn.close()

    print(
        f"raw: {summary.raw_fact_count} cells | "
        f"normalized: {summary.normalized_fact_count} facts | "
        f"approved: {summary.approved_fact_count} facts"
    )
    print(f"combined view: {summary.combined_view_name}")


def _e2e_run(args: argparse.Namespace) -> None:
    """Run the full pipeline end-to-end: register → workbook → publish."""
    from fin_report_extractor.v2.e2e_pipeline import e2e_run as e2e_orch

    audit_path = Path(args.audit_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)

        result = e2e_orch(
            conn,
            pdf_path=Path(args.pdf_path) if args.pdf_path else None,
            extraction_run_id=args.extraction_run_id,
            market=args.market,
            company_id=args.company_id,
            company_name=args.company_name,
            fiscal_year=args.fiscal_year,
            report_type=args.report_type,
            rules_root=Path(args.rules_root),
            output_path=Path(args.output) if args.output else None,
            analytics_db_path=Path(args.analytics_db) if args.publish else None,
            compare_fixture=args.compare_fixture,
        )
    finally:
        conn.close()

    print(f"extraction_run_id={result.extraction_run_id}")
    print(f"report_id={result.report_id}")
    print(f"statements={len(result.normalized_report.statements)}")
    print(f"qa_flags={len(result.approval_decision.qa_flags)}")
    print(f"approval_status={result.approval_decision.status}")
    if result.workbook_path:
        print(f"workbook={result.workbook_path}")
    if result.published_version_id:
        print(f"published_version_id={result.published_version_id}")
    if result.fixture_match is not None:
        print(f"fixture_match={'PASS' if result.fixture_match else 'FAIL'}")


def _dry_run(args: argparse.Namespace) -> None:
    """Run a dry-run of the v2 pipeline using fixture data.

    Creates a temporary SQLite database, populates it with fixture
    data corresponding to a FilingPackage, runs the existing pipeline
    stages (register → extract → classify → facts → validate), then
    builds a v2 double-layer workbook and compares the output against
    the fixture's expected NormalizedReport.
    """
    from fin_report_extractor.v2.fixtures.meituan import (
        MEITUAN_EXPECTED_NORMALIZED,
        create_meituan_filing_package,
    )

    fixture_pkg = create_meituan_filing_package()
    expected = MEITUAN_EXPECTED_NORMALIZED

    audit_path = Path(args.audit_db)
    audit_path.parent.mkdir(parents=True, exist_ok=True)

    conn = connect_audit_db(audit_path)
    try:
        initialize_audit_db(conn)

        # Register the fixture as a report
        from fin_report_extractor.import_pdf import register_pdf

        report_id = register_pdf(
            conn,
            Path(args.audit_db),  # dummy path — will not be read
            stored_pdf_path="fixture://meituan",
            market=fixture_pkg.metadata.market,
            company_id=fixture_pkg.metadata.company_id,
            company_name=fixture_pkg.metadata.company_name,
            fiscal_year=fixture_pkg.metadata.fiscal_year,
            report_type=fixture_pkg.metadata.report_type,
        )

        # Create an extraction run
        from fin_report_extractor.extraction_runs import (
            create_extraction_run,
            finish_extraction_run,
            persist_raw_tables,
        )
        from fin_report_extractor.extractors import ExtractedCell, ExtractedTable

        run_id = create_extraction_run(
            conn, report_id, extractor_versions={"fixture": "0.1"}
        )

        # Build mock ExtractedTable from fixture text samples
        tables: list[ExtractedTable] = []
        for snippet in fixture_pkg.table_snippets:
            page = snippet["page"]
            cells = [
                ExtractedCell(row, 0, label, None, page)
                for row, label in enumerate(snippet["labels"])
            ]
            tables.append(
                ExtractedTable(
                    extractor_name="fixture",
                    page_number=page,
                    table_index_on_page=0,
                    bbox_json=None,
                    cells=cells,
                    quality={},
                )
            )

        persist_raw_tables(conn, report_id, run_id, tables)
        finish_extraction_run(conn, run_id, status="succeeded")

        # Run classifier
        from fin_report_extractor.table_classifier import (
            classify_tables_for_run,
        )

        classify_tables_for_run(
            conn, run_id, rules_root=Path(args.rules_root)
        )

        # Run fact extraction
        from fin_report_extractor.fact_extractor import (
            extract_facts_for_run,
        )

        extract_facts_for_run(
            conn, run_id, rules_root=Path(args.rules_root)
        )

        # Build v2 workbook
        output_path = export_double_layer_workbook(
            conn,
            run_id,
            output_path=args.output or f"/tmp/dry_run_{run_id[:8]}.xlsx",
            market=fixture_pkg.metadata.market,
        )

        # Compare against expected NormalizedReport
        from fin_report_extractor.v2.fact_converter import (
            extracted_facts_to_normalized_report,
        )

        actual = extracted_facts_to_normalized_report(
            conn, run_id, rules_root=Path(args.rules_root)
        )

        n_actual = len(actual.statements)
        n_expected = len(expected.statements)
        print(
            f"dry-run: {n_actual} statement groups (expected {n_expected})"
        )

        if n_actual == n_expected:
            for a_stmt, e_stmt in zip(actual.statements, expected.statements):
                print(
                    f"  {a_stmt.table_role}: {len(a_stmt.facts)} facts "
                    f"(expected {len(e_stmt.facts)})"
                )

        print(f"workbook: {output_path}")
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fin-report")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_db = subparsers.add_parser("init-db")
    init_db.add_argument("--audit-db", default="data/db/audit.sqlite")
    init_db.add_argument("--analytics-db", default="data/db/analytics.duckdb")
    init_db.set_defaults(func=_init_db)

    import_pdf = subparsers.add_parser("import-pdf")
    import_pdf.add_argument("pdf_path")
    import_pdf.add_argument("--audit-db", default="data/db/audit.sqlite")
    import_pdf.add_argument("--stored-pdf-path", required=True)
    import_pdf.add_argument("--market", required=True)
    import_pdf.add_argument("--company-id")
    import_pdf.add_argument("--company-name")
    import_pdf.add_argument("--fiscal-year", type=int)
    import_pdf.add_argument("--report-type")
    import_pdf.set_defaults(func=_import_pdf)

    extract_tables = subparsers.add_parser("extract-tables")
    extract_tables.add_argument("report_id")
    extract_tables.add_argument("--audit-db", default="data/db/audit.sqlite")
    extract_tables.set_defaults(func=_extract_tables)

    profile_pdf = subparsers.add_parser("profile-pdf")
    profile_pdf.add_argument("report_id")
    profile_pdf.add_argument("--audit-db", default="data/db/audit.sqlite")
    profile_pdf.set_defaults(func=_profile_pdf)

    classify_tables = subparsers.add_parser("classify-tables")
    classify_tables.add_argument("extraction_run_id")
    classify_tables.add_argument("--audit-db", default="data/db/audit.sqlite")
    classify_tables.add_argument("--rules-root", default="rules")
    classify_tables.set_defaults(func=_classify_tables)

    extract_facts = subparsers.add_parser("extract-facts")
    extract_facts.add_argument("extraction_run_id")
    extract_facts.add_argument("--audit-db", default="data/db/audit.sqlite")
    extract_facts.add_argument("--rules-root", default="rules")
    extract_facts.set_defaults(func=_extract_facts)

    validate_run = subparsers.add_parser("validate-run")
    validate_run.add_argument("extraction_run_id")
    validate_run.add_argument("--audit-db", default="data/db/audit.sqlite")
    validate_run.add_argument("--rules-root", default="rules")
    validate_run.set_defaults(func=_validate_run)

    export_statements = subparsers.add_parser("export-statements")
    export_statements.add_argument("extraction_run_id")
    export_statements.add_argument("--audit-db", default="data/db/audit.sqlite")
    export_statements.add_argument("--output")
    export_statements.set_defaults(func=_export_statements)

    export_review = subparsers.add_parser("export-review")
    export_review.add_argument("extraction_run_id")
    export_review.add_argument("--audit-db", default="data/db/audit.sqlite")
    export_review.add_argument("--output")
    export_review.set_defaults(func=_export_review)

    publish_trusted = subparsers.add_parser("publish-trusted")
    publish_trusted.add_argument("extraction_run_id")
    publish_trusted.add_argument("--audit-db", default="data/db/audit.sqlite")
    publish_trusted.add_argument("--analytics-db", default="data/db/analytics.duckdb")
    publish_trusted.add_argument("--notes")
    publish_trusted.set_defaults(func=_publish_trusted)

    inspect_fonts = subparsers.add_parser("inspect-pdf-fonts")
    inspect_fonts.add_argument("pdf_path")
    inspect_fonts.add_argument("--pages")
    inspect_fonts.add_argument("--json", action="store_true")
    inspect_fonts.set_defaults(func=_inspect_pdf_fonts)

    export_pdf = subparsers.add_parser("export-pdf-statements")
    export_pdf.add_argument("pdf_path")
    export_pdf.add_argument("--market", required=True)
    export_pdf.add_argument("--company-id")
    export_pdf.add_argument("--company-name")
    export_pdf.add_argument("--fiscal-year", type=int)
    export_pdf.add_argument("--report-type")
    export_pdf.add_argument("--audit-db", default="data/db/audit.sqlite")
    export_pdf.add_argument("--rules-root", default="rules")
    export_pdf.add_argument("--output")
    export_pdf.set_defaults(func=_export_pdf_statements)

    store_3l = subparsers.add_parser("store-three-layer")
    store_3l.add_argument("extraction_run_id")
    store_3l.add_argument("--audit-db", default="data/db/audit.sqlite")
    store_3l.add_argument("--analytics-db", default="data/db/analytics.duckdb")
    store_3l.set_defaults(func=_store_three_layer)

    v2_wb = subparsers.add_parser("export-v2-workbook")
    v2_wb.add_argument("extraction_run_id")
    v2_wb.add_argument("--audit-db", default="data/db/audit.sqlite")
    v2_wb.add_argument("--market")
    v2_wb.add_argument("--output")
    v2_wb.set_defaults(func=_export_v2_workbook)

    e2e_run = subparsers.add_parser("e2e-run")
    e2e_run.add_argument("--pdf-path", type=str)
    e2e_run.add_argument("--extraction-run-id")
    e2e_run.add_argument("--audit-db", default="data/db/audit.sqlite")
    e2e_run.add_argument("--analytics-db", default="data/db/analytics.duckdb")
    e2e_run.add_argument("--market")
    e2e_run.add_argument("--company-id")
    e2e_run.add_argument("--company-name")
    e2e_run.add_argument("--fiscal-year", type=int)
    e2e_run.add_argument("--report-type")
    e2e_run.add_argument("--rules-root", default="rules")
    e2e_run.add_argument("--output")
    e2e_run.add_argument("--publish", action="store_true")
    e2e_run.add_argument("--compare-fixture", choices=["meituan"])
    e2e_run.set_defaults(func=_e2e_run)

    dry_run = subparsers.add_parser("dry-run")
    dry_run.add_argument("--audit-db", default="/tmp/dry_run.sqlite")
    dry_run.add_argument("--rules-root", default="rules")
    dry_run.add_argument("--output")
    dry_run.set_defaults(func=_dry_run)

    return parser


def main(argv: Sequence[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
