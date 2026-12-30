"""A run is every case played once with one model and one prompt, kept as files in runs/<name>.

meta.json      model, prompt, when, how long
traces.jsonl   one trace per case
results.jsonl  {"trace_id", "case_id", "skill", "scenario", "source", "passed", "checks"}
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from evals.cases import read_jsonl, write_jsonl
from evals.checks import Result
from evals.traces import Trace

RUNS = Path(os.environ.get("EVALS_RUNS", "runs"))
LIVE = "live"  # the traces of `tally chat` have ids that start with this


def check_name(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", name):
        raise ValueError(f"{name!r} is not a run name: use a-z, 0-9, '.', '_' and '-'")
    if name == LIVE:
        raise ValueError(f"{LIVE!r} stands for the conversations of `tally chat`, not for a run")
    return name


def result_row(trace: Trace, results: list[Result]) -> dict:
    return {
        "trace_id": trace.id,
        "case_id": trace.case_id,
        "skill": trace.skill,
        "scenario": trace.scenario,
        "source": trace.source,
        "passed": all(result.passed for result in results),
        "checks": [result.to_dict() for result in results],
    }


@dataclass
class Run:
    name: str
    meta: dict
    traces: list[Trace] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)

    @property
    def folder(self) -> Path:
        return RUNS / check_name(self.name)

    def save(self) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        write_jsonl(self.folder / "traces.jsonl", [trace.to_dict() for trace in self.traces])
        write_jsonl(self.folder / "results.jsonl", self.results)
        text = json.dumps(self.meta, indent=2, ensure_ascii=False) + "\n"
        partial = self.folder / "meta.json.part"
        partial.write_text(text, encoding="utf-8")
        partial.replace(self.folder / "meta.json")  # in one step: it marks the run as finished
        return self.folder


def load_run(name: str) -> Run:
    folder = RUNS / check_name(name)
    if not (folder / "meta.json").exists():
        there = ", ".join(run_names()) or "none"
        raise FileNotFoundError(f"no finished run {name!r} in {RUNS}; there are: {there}")
    return Run(
        name=name,
        meta=json.loads((folder / "meta.json").read_text(encoding="utf-8")),
        traces=[Trace(**row) for row in read_jsonl(folder / "traces.jsonl")],
        results=read_jsonl(folder / "results.jsonl"),
    )


def run_names() -> list[str]:
    """All finished runs, oldest first."""
    found = []
    for meta in RUNS.glob("*/meta.json"):
        started = json.loads(meta.read_text(encoding="utf-8")).get("started", "")
        found.append((started, meta.parent.name))
    return [name for _, name in sorted(found)]


def run_settings(meta: dict) -> str:
    guard = {True: "on", False: "off"}.get(meta.get("guard"), "unknown")
    tools = ", ".join(sorted(meta["tools"])) or "none" if "tools" in meta else "unknown"
    return f"Guard {guard} · Tools {tools}"
