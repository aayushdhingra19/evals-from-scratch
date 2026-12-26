"""What people think of traces: good or bad, and why. One file per person in labels/.

A row is {"trace_id", "passed": bool, "critique": str, "at": ISO time}. The newest row of a trace
counts. Files are only ever appended to, so two people never edit the same file.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

from evals.cases import read_jsonl

LABELS = Path(os.environ.get("EVALS_LABELS", "labels"))


def label_file(person: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", person):
        raise ValueError(f"{person!r} is not a labeller name: use a-z, 0-9, '_' and '-'")
    return LABELS / f"{person}.jsonl"


def labellers() -> list[str]:
    return sorted(path.stem for path in LABELS.glob("*.jsonl"))


def load_labels(person: str) -> dict[str, dict]:
    """trace id -> the person's newest label."""
    path = label_file(person)
    return {row["trace_id"]: row for row in read_jsonl(path)} if path.exists() else {}


def add_label(person: str, trace_id: str, passed: bool, critique: str = "") -> dict:
    row = {
        "trace_id": trace_id,
        "passed": passed,
        "critique": critique.strip(),
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    path = label_file(person)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Editors may leave out the last line break. Then two labels would end up on one line.
    unfinished = path.exists() and path.read_bytes()[-1:] not in (b"", b"\n")
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n" if unfinished else "")
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row
