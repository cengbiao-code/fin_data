"""#24 — Approval record persistence layer.

Stores approve/reject actions as JSONL so no SQLite DDL changes are
needed.  A separate JSONL file per extraction run avoids contention
and keeps reads trivial.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal


@dataclass
class ApprovalRecord:
    """A single approval or rejection action."""

    extraction_run_id: str
    action: Literal["approved", "rejected"]
    reviewer: str | None = None
    notes: str | None = None
    timestamp: str = ""


def _default_data_dir() -> Path:
    return Path("data") / "approvals"


def _record_path(data_dir: str | Path, run_id: str) -> Path:
    return Path(data_dir) / f"{run_id}.jsonl"


def load_approval_records(
    extraction_run_id: str,
    data_dir: str | Path | None = None,
) -> list[ApprovalRecord]:
    """Load all approval records for a given extraction run.

    Returns an empty list if no records exist.
    """
    path = _record_path(data_dir or _default_data_dir(), extraction_run_id)
    if not path.exists():
        return []

    records: list[ApprovalRecord] = []
    with path.open("r") as f:
        for line in f:
            line = line.strip()
            if line:
                data = json.loads(line)
                records.append(ApprovalRecord(**data))
    return records


def save_approval_record(
    record: ApprovalRecord,
    data_dir: str | Path | None = None,
) -> None:
    """Append one approval record to the JSONL file for its run."""
    path = _record_path(data_dir or _default_data_dir(), record.extraction_run_id)
    path.parent.mkdir(parents=True, exist_ok=True)

    if not record.timestamp:
        record.timestamp = (
            datetime.now(UTC).replace(microsecond=0).isoformat()
        )

    with path.open("a") as f:
        f.write(json.dumps(record.__dict__, ensure_ascii=False) + "\n")


def latest_approval(
    extraction_run_id: str,
    data_dir: str | Path | None = None,
) -> ApprovalRecord | None:
    """Return the most recent approval record, or ``None``."""
    records = load_approval_records(
        extraction_run_id, data_dir=data_dir
    )
    return records[-1] if records else None
