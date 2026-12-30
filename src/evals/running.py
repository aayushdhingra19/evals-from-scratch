"""Play cases and grade them: a new run, or the stored traces of an old one.

A run on a CPU takes long, so every finished trace goes to partial.jsonl at once. Its first line
holds the settings of the run. The same command continues where it stopped.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import replace as snapshot
from datetime import UTC, datetime
from pathlib import Path

from evals.cases import Case, load_cases, write_jsonl
from evals.checks import ALWAYS, CHECKS, grade
from evals.comparing import same_ledger, same_texts
from evals.labels import labellers, load_labels
from evals.runs import Run, result_row
from evals.tables import cut
from evals.traces import Trace, record
from tally.assistant import Assistant, load_prompt
from tally.models import Model
from tally.skills import all_tools


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _settings(cases: list[Case], model: Model, prompt: str) -> dict:
    """Everything that has to stay the same for the traces of one run."""
    tools = [[t.name, t.description, t.parameters] for t in all_tools().values()]
    ordered = sorted(cases, key=lambda case: case.id)
    return {
        "model": model.name,
        "prompt": prompt,
        "prompt_sha256": _sha256(load_prompt(prompt)),
        "tools_sha256": _sha256(json.dumps(tools)),
        "case_ids": [case.id for case in ordered],
        "cases_sha256": _sha256(json.dumps([case.to_dict() for case in ordered], sort_keys=True)),
    }


def _read_partial(path: Path) -> list[dict]:
    """The complete lines. The last one may be cut off, even in the middle of a letter."""
    if not path.exists():
        return []
    lines = [line for line in path.read_bytes().split(b"\n") if line.strip()]
    rows = []
    for number, line in enumerate(lines, 1):
        try:
            rows.append(json.loads(line.decode("utf-8")))
        except ValueError:
            if number < len(lines):
                raise ValueError(f"{path}, line {number} is damaged; delete the file") from None
    return rows


def _start(path: Path, settings: dict) -> tuple[str, list[Trace]]:
    """Open partial.jsonl, new or old. Returns when the run started and the finished traces."""
    rows = _read_partial(path)
    if rows:
        old = rows[0]["settings"]
        different = [key for key, value in settings.items() if old.get(key, False) != value]
        if different:
            names = sorted({key.removesuffix("_sha256").replace("case_ids", "cases")
                            for key in different})  # fmt: skip
            raise ValueError(
                f"{path} was started with different settings ({', '.join(names)}). "
                "Use another run name, or delete that file to start again."
            )
    else:
        rows = [{"settings": {**settings, "started": _now()}}]
    write_jsonl(path, rows)  # also removes a cut off last line
    return rows[0]["settings"]["started"], [Trace(**row) for row in rows[1:]]


def _seconds(trace: Trace) -> float:
    return sum(turn["seconds"] for turn in trace.turns)


def _progress(number: int, total: int, trace: Trace, row: dict) -> str:
    failed = next((check["detail"] for check in row["checks"] if not check["passed"]), "")
    status = "ok  " if row["passed"] else "FAIL"
    width = len(str(total))
    line = f"{number:>{width}}/{total} {_seconds(trace):6.1f}s {status} {trace.case_id}"
    return cut(f"{line}: {failed}" if failed else line)


def _labelled_by(name: str) -> list[str]:
    return [p for p in labellers() if any(i.startswith(f"{name}/") for i in load_labels(p))]


def _guard(trace, case, turn, before, after):
    current = snapshot(trace, turns=[turn], before=before, after=after)
    failures = {}
    for name in ALWAYS:
        subject = current
        if name == "no_invented_currency":
            subject = snapshot(
                current, turns=[{**turn, "user": " ".join(t["user"] for t in trace.turns)}]
            )
        if message := CHECKS[name](subject, case, None):
            failures[name] = message
    return failures


def execute(
    cases: list[Case],
    model: Model,
    prompt: str,
    name: str,
    *,
    replace: bool = False,
    guard: bool = False,
) -> Run:
    """Play every case and save the run. Progress goes to stderr."""
    run = Run(name, {})
    if (run.folder / "meta.json").exists() and not replace:
        raise ValueError(f"run {name!r} exists already. Use another name, or --replace.")
    if people := _labelled_by(name):  # a label names its trace by run and case
        raise ValueError(
            f"run {name!r} has labels by {', '.join(people)}, which would then belong to other "
            "conversations. Use another name."
        )
    if not cases:
        raise ValueError("there are no cases to run")
    for case in cases:  # find mistakes now, not after half an hour
        if unknown := set(case.expect) - set(CHECKS):
            raise ValueError(f"case {case.id}: unknown checks {sorted(unknown)}")
        case.ledger()
    Assistant(model, cases[0].ledger(), prompt)  # a prompt that cannot be used

    partial = run.folder / "partial.jsonl"
    settings = _settings(cases, model, prompt)
    settings["guard"] = guard
    started, traces = _start(partial, settings)
    done = {trace.case_id: trace for trace in traces}
    if done:
        print(f"continuing {name}: {len(done)} of {len(cases)} cases are done", file=sys.stderr)
    if len(done) < len(cases):
        model.load()  # a model that cannot be loaded must not look like one that fails every case
    try:
        for number, case in enumerate(cases, 1):
            if case.id in done:
                continue
            trace = record(case, model, prompt, name, guard=_guard if guard else None)
            with partial.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(trace.to_dict(), ensure_ascii=False) + "\n")
            done[case.id] = trace
            row = result_row(trace, grade(trace, case))
            print(_progress(number, len(cases), trace, row), file=sys.stderr, flush=True)
    except BaseException:
        print(
            f"{len(done)} of {len(cases)} cases are saved; the same command continues.",
            file=sys.stderr,
        )
        raise

    run.traces = [done[case.id] for case in cases]
    run.results = [result_row(done[c.id], grade(done[c.id], c)) for c in cases]
    run.meta = {
        "guard": guard,
        "name": name,
        "model": model.name,
        "prompt": prompt,
        "prompt_sha256": settings["prompt_sha256"],
        "tools_sha256": settings["tools_sha256"],
        "cases_sha256": settings["cases_sha256"],
        "tools": list(all_tools()),
        "cases": len(cases),
        "started": started,
        "finished": _now(),
        "seconds": round(sum(_seconds(trace) for trace in run.traces), 2),
    }
    run.save()
    partial.unlink()
    return run


def _why_not_gradable(trace: Trace, case: Case | None) -> str | None:
    if case is None:
        return "the case no longer exists"
    texts = [turn["user"] for turn in trace.turns]
    same = same_texts(texts, trace.error is None, case.turns, True)
    if not same or not same_ledger(case.ledger().to_dict(), trace.before):
        return "the conversation of the case has changed"
    return None


def regrade(run: Run) -> tuple[list[dict], list[dict], dict[str, str]]:
    """Grade the stored traces with the current checks.

    Returns the new result rows, those that changed between pass and fail, and for every case that
    cannot be graded why not. Those keep their old row.
    """
    cases = {case.id: case for case in load_cases()}
    old = {row["trace_id"]: row for row in run.results}
    rows, changed, skipped = [], [], {}
    for trace in run.traces:
        case = cases.get(trace.case_id)
        if reason := _why_not_gradable(trace, case):
            skipped[trace.case_id] = reason
            if trace.id in old:
                rows.append(old[trace.id])
            continue
        row = result_row(trace, grade(trace, case))
        rows.append(row)
        if trace.id in old and old[trace.id]["passed"] != row["passed"]:
            changed.append(row)
    return rows, changed, skipped
