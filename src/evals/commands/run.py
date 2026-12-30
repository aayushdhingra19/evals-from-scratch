"""Play the cases against the assistant and keep the result."""

from __future__ import annotations

import argparse

from evals.cases import Case, load_cases
from evals.running import execute
from evals.tables import pass_table, total_line
from tally.assistant import DEFAULT_PROMPT
from tally.cli import DEFAULT_MODEL
from tally.models import MODELS, LocalModel

HELP = "play the test cases with the model, grade them and save the run"


def _positive(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("name", help="name of the run, a folder in runs/")
    parser.add_argument("--skill", action="append", help="only this suite (can be repeated)")
    parser.add_argument("--case", action="append", help="only this case (can be repeated)")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="version of the system prompt")
    parser.add_argument("--model", default=DEFAULT_MODEL, choices=list(MODELS))
    parser.add_argument("--limit", type=_positive, help="only the first N cases")
    parser.add_argument("--guard", action="store_true", help="check replies and retry once")
    parser.add_argument("--replace", action="store_true", help="overwrite a finished run")


def _select(cases: list[Case], ids: list[str] | None, limit: int | None) -> list[Case]:
    if ids:
        if unknown := set(ids) - {case.id for case in cases}:
            raise ValueError(f"no case {', '.join(sorted(unknown))}")
        cases = [case for case in cases if case.id in ids]
    return cases[:limit]


def run(args: argparse.Namespace) -> int:
    cases = _select(load_cases(args.skill), args.case, args.limit)
    model = LocalModel(MODELS[args.model])
    finished = execute(cases, model, args.prompt, args.name, replace=args.replace, guard=args.guard)
    print(pass_table(finished.results, "skill"))
    print(f"\n{total_line(finished.results)} in {finished.meta['seconds']:.0f}s of model time")
    print(f"Saved in {finished.folder}. To see the failures: evals show {args.name} --failed")
    return 0
