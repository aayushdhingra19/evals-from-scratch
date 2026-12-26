"""Compare users assigned to two prompt versions."""

from pathlib import Path

from evals.cases import read_jsonl
from evals.experiments import interval, outcomes, simulate, users_per_arm
from tally.models import HOME

HELP = "compare first replies by user or simulate a test"


def add_arguments(parser):
    parser.add_argument("experiment", nargs="?", help="omit to simulate")
    parser.add_argument("--traces", type=Path, default=HOME / "traces.jsonl")


def run(args):
    if args.experiment is None:
        print("Simulation only. 50% baseline, 80% target power, 5,000 trials per scenario.")
        for lift in (0.05, 0.10):
            n = users_per_arm(lift)
            print(
                f"+{lift:.0%} absolute: {n} per group ({2 * n} users), "
                f"false positives {simulate(n, 0):.2%}, power {simulate(n, lift):.2%}"
            )
        return 0
    groups = outcomes(read_jsonl(args.traces), args.experiment)
    if not all(groups.values()):
        raise ValueError("Need at least one user in each group.")
    print("First reply without an empty answer, tool error or fallback, per user")
    for group, values in groups.items():
        print(f"{group}: {sum(values)}/{len(values)} ({sum(values) / len(values):.1%})")
    na, nb = len(groups["A"]), len(groups["B"])
    a, b = sum(groups["A"]) / na, sum(groups["B"]) / nb
    low, high = interval(a, na, b, nb)
    print(
        f"B minus A: {100 * (b - a):+.2f} points "
        f"(95% interval {100 * low:+.2f} to {100 * high:+.2f})"
    )
    return 0
