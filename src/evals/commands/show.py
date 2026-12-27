"""Look at a finished run."""

from __future__ import annotations

import argparse
import json

from evals.runs import Run, load_run
from evals.tables import cut, pass_table, table, total_line, wrap
from evals.traces import Trace
from tally.ledger import format_amount

HELP = "show the results of a run, its failures, or one trace"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("name", help="name of a finished run")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--failed", action="store_true", help="also show every failed case")
    what.add_argument("--case", help="show the whole trace of one case")


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _summary(run: Run) -> None:
    meta = run.meta
    print(
        f"{run.name}: model {meta.get('model', '?')}, prompt {meta.get('prompt', '?')}, "
        f"started {meta.get('started', '?')}"
    )
    print(total_line(run.results))
    if not run.results:
        return
    print(f"\n{pass_table(run.results, 'skill')}")
    print(f"\n{pass_table(run.results, 'skill', 'scenario')}")
    counts: dict[str, list[int]] = {}
    for row in run.results:
        for check in row["checks"]:
            count = counts.setdefault(check["check"], [0, 0])
            count[0] += not check["passed"]
            count[1] += 1
    ordered = sorted(counts.items(), key=lambda item: (-item[1][0], item[0]))
    rows = [[name, failed, total] for name, (failed, total) in ordered]
    print(f"\n{table(['check', 'failed', 'run'], rows)}")


def _failed_checks(row: dict) -> None:
    for check in row["checks"]:
        if not check["passed"]:
            print(wrap(f"  FAIL  {check['check']}: ", check["detail"]))


def _failure(trace: Trace, row: dict) -> None:
    print(f"\n--- {trace.case_id}  ({row['skill']}, {row['scenario']})")
    for turn in trace.turns:
        print(wrap("  user:  ", turn["user"]))
        for step in turn["steps"]:
            outcome = f"error: {step['error']}" if "error" in step else "ok"
            print(cut(f"  call:  {step['tool']} {_json(step['args'])} -> {outcome}"))
        if turn["reply"] or not trace.error:
            print(wrap("  reply: ", turn["reply"]))
    _failed_checks(row)


def _expense(expense: dict) -> str:
    shares = ", ".join(f"{name} {format_amount(c)}" for name, c in expense["shares"].items())
    return (
        f"{expense['description']}: {format_amount(expense['cents'])} "
        f"paid by {expense['paid_by']} ({shares})"
    )


def _ledger(title: str, expenses: list[dict]) -> None:
    print(f"{title}: {'none' if not expenses else ''}".rstrip())
    for expense in expenses:
        print(wrap("  - ", _expense(expense)))


def _full(trace: Trace, row: dict) -> None:
    print(f"{trace.id}  {'passed' if row['passed'] else 'FAILED'}")
    print(f"{trace.skill}, {trace.scenario}; persona {trace.persona}; source {trace.source}")
    print(f"model {trace.model}, prompt {trace.prompt}, {trace.created}")
    print(wrap("", f"You are {trace.me}. The group: {', '.join(trace.people)}."))
    _ledger("Expenses before", trace.before["expenses"])
    for turn in trace.turns:
        print()
        print(wrap("user:    ", turn["user"]))
        for step in turn["steps"]:
            print(wrap("call:    ", f"{step['tool']} {_json(step['args'])}"))
            if "error" in step:
                print(wrap("error:   ", step["error"]))
            else:
                print(wrap("result:  ", _json(step["result"])))
        if turn["reply"] or not trace.error:
            print(wrap("reply:   ", turn["reply"]))
        print(f"time:    {turn['seconds']}s")
    print()
    if trace.error:
        print(wrap("crashed: ", trace.error))
    _ledger("Expenses after", trace.after["expenses"])
    print("Checks:")
    for check in row["checks"]:
        status = "ok  " if check["passed"] else "FAIL"
        detail = f": {check['detail']}" if check["detail"] else ""
        print(wrap(f"  {status}  ", check["check"] + detail))


def run(args: argparse.Namespace) -> int:
    stored = load_run(args.name)
    rows = {row["case_id"]: row for row in stored.results}
    traces = {trace.case_id: trace for trace in stored.traces}
    if args.case:
        if args.case not in traces or args.case not in rows:
            raise ValueError(f"run {args.name} has no case {args.case!r}")
        _full(traces[args.case], rows[args.case])
        return 0
    _summary(stored)
    if args.failed:
        for case_id, trace in traces.items():
            if case_id in rows and not rows[case_id]["passed"]:
                _failure(trace, rows[case_id])
    return 0
