"""List the test cases."""

from __future__ import annotations

import argparse
from collections import Counter

from evals.cases import load_cases

HELP = "list the test cases, counted by skill and scenario"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--skill", action="append", help="only this suite (can be repeated)")


def run(args: argparse.Namespace) -> int:
    counts = Counter((case.skill, case.scenario) for case in load_cases(args.skill))
    for (skill, scenario), count in sorted(counts.items()):
        print(f"{skill:12} {scenario:32} {count}")
    print(f"{sum(counts.values())} cases")
    return 0
