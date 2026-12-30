"""Compare two runs."""

from __future__ import annotations

import argparse

from evals.comparing import Pair, bootstrap_interval, mcnemar_p, pair
from evals.runs import Run, load_run, run_settings
from evals.tables import cut, percent, table, wrap

HELP = "compare two runs case by case"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("old", help="the run to compare against")
    parser.add_argument("new", help="the run with the change")
    parser.add_argument(
        "--max-drop",
        type=float,
        metavar="POINTS",
        help="exit code 1 if the pass rate fell by more than this many percentage points",
    )


def _differences_in_setup(old: Run, new: Run) -> list[str]:
    a, b = old.meta, new.meta
    found = [
        f"{key}: {a.get(key)} -> {b.get(key)}"
        for key in ("model", "prompt")
        if a.get(key) != b.get(key)
    ]
    if a.get("prompt") == b.get("prompt") and a.get("prompt_sha256") != b.get("prompt_sha256"):
        found.append(f"prompt: the text of {a.get('prompt')} was changed")
    if a.get("tools_sha256") != b.get("tools_sha256"):
        added = sorted(set(b.get("tools", [])) - set(a.get("tools", [])))
        removed = sorted(set(a.get("tools", [])) - set(b.get("tools", [])))
        names = [f"+{name}" for name in added] + [f"-{name}" for name in removed]
        found.append(f"tools: {' '.join(names) or 'descriptions or parameters changed'}")
    return found


def _counts(pairs: list[Pair]) -> tuple[int, int]:
    return sum(p.old["passed"] for p in pairs), sum(p.new["passed"] for p in pairs)


def _points(pairs: list[Pair]) -> float:
    before, after = _counts(pairs)
    return 100 * (after - before) / len(pairs)


def _verdict(fixed: int, broken: int, p: float) -> str:
    if not fixed and not broken:
        return "No case changed between pass and fail."
    if p < 0.05:
        better = "better" if fixed > broken else "worse"
        return f"The new run is {better}, and this is unlikely to be chance (p below 0.05)."
    return (
        "This difference could be chance: a change that does nothing gives a split like "
        f"{fixed} fixed and {broken} broken often enough (p is not below 0.05)."
    )


def _skill_table(pairs: list[Pair]) -> str:
    rows = []
    for skill in sorted({p.new["skill"] for p in pairs}):
        group = [p for p in pairs if p.new["skill"] == skill]
        before, after = _counts(group)
        rows.append(
            [
                skill,
                len(group),
                percent(before, len(group)),
                percent(after, len(group)),
                f"{_points(group):+.1f}",
                sum(p.new["passed"] and not p.old["passed"] for p in group),
                sum(p.old["passed"] and not p.new["passed"] for p in group),
            ]
        )
    return table(["skill", "cases", "old", "new", "points", "fixed", "broken"], rows)


def _list(title: str, rows: list[dict]) -> None:
    """Cases with the checks they failed."""
    print(f"\n{title} ({len(rows)})")
    for row in rows:
        print(cut(f"  {row['case_id']}"))
        for check in row["checks"]:
            if not check["passed"]:
                print(wrap(f"      {check['check']}: ", check["detail"]))


def run(args: argparse.Namespace) -> int:
    old, new = load_run(args.old), load_run(args.new)
    print(f"{old.name} -> {new.name}")
    for difference in _differences_in_setup(old, new):
        print(wrap("  ", difference))
    pairs, left_out = pair(old, new)
    for run in (old, new):
        print(wrap("  ", f"{run.name}: {run_settings(run.meta)}"))
    print(f"\n{len(pairs)} case{'' if len(pairs) == 1 else 's'} in both runs")
    for reason, ids in left_out.items():
        print(wrap("  left out, ", f"{reason}: {', '.join(ids)}"))
    if not pairs:
        raise ValueError("there is no case to compare")

    before, after = _counts(pairs)
    fixed = [p for p in pairs if p.new["passed"] and not p.old["passed"]]
    broken = [p for p in pairs if p.old["passed"] and not p.new["passed"]]
    low, high = bootstrap_interval([p.new["passed"] - p.old["passed"] for p in pairs])
    p_value = mcnemar_p(len(fixed), len(broken))
    total = len(pairs)
    print(f"\npassed      {before}/{total} ({percent(before, total)}) -> ", end="")
    print(f"{after}/{total} ({percent(after, total)})")
    print(f"difference  {_points(pairs):+.1f} points, 95% interval ", end="")
    print(f"{100 * low:+.1f} to {100 * high:+.1f} (bootstrap over cases)")
    print(f"McNemar     p = {p_value:.2f}" if p_value >= 0.01 else "McNemar     p < 0.01")
    print(wrap("", _verdict(len(fixed), len(broken), p_value)))
    print(f"\n{_skill_table(pairs)}")
    _list("Fixed", [p.old for p in fixed])
    _list("Broken", [p.new for p in broken])

    if args.max_drop is not None and -_points(pairs) > args.max_drop:
        print(f"\nThe pass rate fell by more than {args.max_drop:g} points.")
        return 1
    return 0
