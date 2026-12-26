"""Run the current checks again on the stored traces, without a model."""

from __future__ import annotations

import argparse

from evals.cases import write_jsonl
from evals.running import regrade
from evals.runs import load_run
from evals.tables import cut, total_line

HELP = "grade a run again with the current checks, without the model"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("name", help="name of a finished run")


def run(args: argparse.Namespace) -> int:
    stored = load_run(args.name)
    rows, changed, skipped = regrade(stored)
    write_jsonl(stored.folder / "results.jsonl", rows)
    for row in changed:
        if row["passed"]:
            print(cut(f"fail -> pass  {row['case_id']}"))
        else:
            detail = next(c["detail"] for c in row["checks"] if not c["passed"])
            print(cut(f"pass -> fail  {row['case_id']}: {detail}"))
    for case_id, reason in skipped.items():
        print(cut(f"not graded    {case_id}: {reason} (old result kept)"))
    graded = len(stored.traces) - len(skipped)
    print(f"{graded} graded, {len(changed)} changed, {len(skipped)} not graded")
    print(total_line(rows))
    return 0
