"""Tests for Issue #24 — Approval store and Streamlit UI."""
from __future__ import annotations

import pytest


class TestApprovalStore:
    def test_save_and_load_roundtrip(self, tmp_path):
        from fin_report_extractor.v2.approval_store import (
            ApprovalRecord,
            load_approval_records,
            save_approval_record,
        )

        record = ApprovalRecord(
            extraction_run_id="test-run-001",
            action="approved",
            reviewer="Alice",
            notes="All good",
        )

        save_approval_record(record, data_dir=tmp_path)

        loaded = load_approval_records("test-run-001", data_dir=tmp_path)
        assert len(loaded) == 1
        assert loaded[0].action == "approved"
        assert loaded[0].reviewer == "Alice"

    def test_append_creates_multiple_records(self, tmp_path):
        from fin_report_extractor.v2.approval_store import (
            ApprovalRecord,
            load_approval_records,
            save_approval_record,
        )

        save_approval_record(
            ApprovalRecord(
                extraction_run_id="run-002", action="approved",
                reviewer="Bob",
            ),
            data_dir=tmp_path,
        )
        save_approval_record(
            ApprovalRecord(
                extraction_run_id="run-002", action="rejected",
                reviewer="Bob",
            ),
            data_dir=tmp_path,
        )

        loaded = load_approval_records("run-002", data_dir=tmp_path)
        assert len(loaded) == 2
        assert loaded[0].action == "approved"
        assert loaded[1].action == "rejected"

    def test_empty_when_no_file(self, tmp_path):
        from fin_report_extractor.v2.approval_store import (
            load_approval_records,
        )

        loaded = load_approval_records("nonexistent", data_dir=tmp_path)
        assert loaded == []

    def test_latest_approval(self, tmp_path):
        from fin_report_extractor.v2.approval_store import (
            ApprovalRecord,
            latest_approval,
            save_approval_record,
        )

        save_approval_record(
            ApprovalRecord(
                extraction_run_id="run-003",
                action="approved",
                reviewer="Alice",
                timestamp="2025-01-01T00:00:00",
            ),
            data_dir=tmp_path,
        )
        save_approval_record(
            ApprovalRecord(
                extraction_run_id="run-003",
                action="rejected",
                reviewer="Bob",
                timestamp="2025-06-01T00:00:00",
            ),
            data_dir=tmp_path,
        )

        latest = latest_approval("run-003", data_dir=tmp_path)
        assert latest is not None
        assert latest.action == "rejected"
        assert latest.reviewer == "Bob"

    def test_timestamp_auto_filled(self, tmp_path):
        from fin_report_extractor.v2.approval_store import (
            ApprovalRecord,
            load_approval_records,
            save_approval_record,
        )

        record = ApprovalRecord(
            extraction_run_id="run-004",
            action="approved",
        )
        assert record.timestamp == ""  # not set yet

        save_approval_record(record, data_dir=tmp_path)

        loaded = load_approval_records("run-004", data_dir=tmp_path)
        assert len(loaded) == 1
        assert loaded[0].timestamp != ""  # auto-filled on save


class TestStreamlitApp:
    """Smoke tests for the Streamlit app module.

    These verify the module can be imported and its dependencies
    are correctly wired.
    """

    def test_import_module(self):
        streamlit = pytest.importorskip("streamlit")

        # The app module should import without errors
        import fin_report_extractor.v2.streamlit_app as app  # noqa: F811

        assert hasattr(app, "st")

    def test_approval_store_import(self):
        from fin_report_extractor.v2.approval_store import (
            ApprovalRecord,
            latest_approval,
            load_approval_records,
            save_approval_record,
        )

        assert ApprovalRecord is not None
        assert save_approval_record is not None
        assert load_approval_records is not None
        assert latest_approval is not None
