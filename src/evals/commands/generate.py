"""Make synthetic test cases."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from evals.cases import write_jsonl
from evals.generating import SCENARIOS, generate
from tally.models import MODELS, LocalModel

HELP = "make test cases from templates; read them before adding them to a suite"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("skill", choices=list(SCENARIOS))
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--start", type=int, default=1, help="number of the first case")
    parser.add_argument("--model", choices=list(MODELS), default="gemma-4-e2b")
    parser.add_argument("--out", type=Path, required=True, help="file for the new cases")


def run(args: argparse.Namespace) -> int:
    if args.out.exists():
        raise ValueError(f"{args.out} exists already")
    model = LocalModel(MODELS[args.model])
    cases = []
    for case, reason in generate(args.skill, args.count, args.seed, model, args.start):
        if case:
            cases.append(case.to_dict())
            print(f"{case.id}  {case.scenario} ({case.persona}): {case.turns[0]}")
        else:
            print(f"left out: {reason}", file=sys.stderr)
    write_jsonl(args.out, cases)
    print(f"\n{len(cases)} cases in {args.out}. Read them, delete the bad ones, then add the rest")
    print(f"to src/evals/suites/{args.skill}/cases.jsonl")
    return 0
