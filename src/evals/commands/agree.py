"""Compare a judge with the truth, or two people with each other."""

from __future__ import annotations

import argparse
from contextlib import suppress

from evals import checks
from evals.agreement import Table, corrected, corrected_interval, kappa, wilson
from evals.cases import load_cases
from evals.judge import (
    LIVE,
    applicable,
    load_judge_prompt,
    load_traces,
    load_verdicts,
    split_name,
    split_of,
    verdict_file,
)
from evals.labels import labellers, load_labels
from evals.runs import load_run

HELP = "measure how far a judge can be trusted, or how well two people agree"
CHECKS = "checks"
FEW = 30

Opinions = dict[str, tuple[bool, str]]  # trace id -> good or not, and why


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "names",
        metavar="RUN",
        nargs="*",
        help=f"runs to look at, or {LIVE!r}; with --person all labelled traces if left out",
    )
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--judge", metavar="JUDGE", help="for example v2-qwen3.5-9b")
    who.add_argument("--person", metavar="NAME", help="compare this person's labels instead")
    parser.add_argument(
        "--with",
        dest="other",
        default=CHECKS,
        metavar="WHO",
        help=f"{CHECKS!r} (default) or the name of a person",
    )
    parser.add_argument(
        "--split",
        choices=["dev", "test", "all"],
        help="which cases (default: dev for a judge, all for a person)",
    )


def run(args: argparse.Namespace) -> int:
    names = list(dict.fromkeys(args.names))
    if args.judge:
        _compare_judge(args.judge, args.other, names, args.split or "dev")
    else:
        _compare_people(args.person, args.other, names, args.split or "all")
    return 0


# --- who thinks what ---


def _opinions(who: str, names: list[str]) -> Opinions:
    if who == CHECKS:
        return _from_checks(names)
    labels = load_labels(who)
    if not labels:
        raise ValueError(f"no labels by {who!r}; there are: {', '.join(labellers()) or 'none'}")
    return {i: (row["passed"], row["critique"]) for i, row in labels.items()}


def _from_checks(names: list[str]) -> Opinions:
    """A trace is good when only checks about the wording failed, because the judge ignores it."""
    if not names or LIVE in names:
        raise ValueError(f"the checks need a run (not {LIVE!r}); or give a person: --with <name>")
    load_cases()  # a suite can add checks
    style = getattr(checks, "STYLE", set())
    opinions = {}
    for name in names:
        for row in load_run(name).results:
            failed = [result for result in row["checks"] if not result["passed"]]
            serious = [result for result in failed if result["check"] not in style]
            why = "; ".join(f"{r['check']}: {r['detail']}" for r in serious or failed)
            if failed and not serious:
                why = f"only the wording is wrong: {why}"
            opinions[row["trace_id"]] = (not serious, why)
    return opinions


def _case(trace_id: str) -> str:
    return trace_id.partition("/")[2]


# --- a judge against the truth ---


def _compare_judge(judge: str, other: str, names: list[str], split: str) -> None:
    version, model = split_name(judge)
    if version == "questions" and not other.endswith("-questions"):
        raise ValueError(
            "Use --with and a NAME-questions reviewer of question quality for this judge."
        )
    prompt = load_judge_prompt(version)
    if not names:
        raise ValueError("name the run that the judge has judged")
    truth = _opinions(other, names)
    traces, verdicts = [], {}
    for name in names:
        path = verdict_file(name, judge)
        if not path.exists():
            command = f"evals judge {name} --version {version} --model {model} --split {split}"
            raise FileNotFoundError(f"{path} is missing. Create it with `{command}`.")
        found = [t for t in load_traces(name, split) if applicable(version, t)]
        traces += found
        verdicts |= load_verdicts(path, prompt, found)

    usable = {i: row for i, row in verdicts.items() if row["passed"] is not None}
    both = [i for i in usable if i in truth]
    left_out = {
        "crashed": sum(bool(trace.error) for trace in traces),
        "not judged yet, or changed since": sum(
            not trace.error and trace.id not in verdicts for trace in traces
        ),
        "without a usable answer of the judge": len(verdicts) - len(usable),
        f"not labelled by {other}": len(usable) - len(both),
    }
    where = "" if names == [LIVE] else f" (split {split})"
    print(f"{judge} compared with {other}: {', '.join(names)}{where}")
    _print_size(both)
    for reason, count in left_out.items():
        if count:
            print(f"left out: {count} {reason}")
    if not both:
        return
    table = Table.of((truth[i][0], usable[i]["passed"]) for i in both)
    _print_table(table, ("truly bad", "truly good"), ("judge: fail", "judge: pass"))
    print()
    _print_rate("failures caught", table.bad_fail, table.bad)
    _print_rate("good ones passed", table.good_pass, table.good)
    print(
        f"{'raw agreement':18}{table.agreement:4.0%}  "
        f'(always saying "pass" would get {table.good / table.total:.0%})'
    )
    for kind, count in [("bad", table.bad), ("good", table.good)]:
        if count < FEW:
            print(f"Careful: only {count} truly {kind} traces, fewer than {FEW}.")

    rates = {", ".join(names): [row["passed"] for row in usable.values()]}
    if LIVE not in names:
        with suppress(FileNotFoundError):
            rows = load_verdicts(verdict_file(LIVE, judge), prompt, load_traces(LIVE)).values()
            rates[LIVE] = [row["passed"] for row in rows if row["passed"] is not None]
    _print_corrected(table, rates, known=len(both) == len(usable))
    judged = {i: (row["passed"], row["critique"]) for i, row in usable.items()}
    titles = ("The judge missed a failure", "The judge failed a good one")
    _print_disagreements(both, (other, truth), ("judge", judged), titles)


def _print_corrected(table: Table, rates: dict[str, list[bool]], known: bool) -> None:
    print("\nShare of good traces, as the judge sees it and corrected for its errors")
    if not table.bad or not table.good:
        print("  Cannot be corrected: that needs truly bad and truly good traces.")
        return
    caught, good_passed = table.bad_fail / table.bad, table.good_pass / table.good
    for name, passed in rates.items():
        if not passed:
            continue
        rate = sum(passed) / len(passed)
        result = corrected(rate, good_passed, caught)
        if result is None:
            print(
                f"  Cannot be corrected: the judge is hardly better than guessing. It passes "
                f"{good_passed:.0%} of the good traces and {1 - caught:.0%} of the bad ones."
            )
            return
        low, high = corrected_interval(table, sum(passed), len(passed))
        print(
            f"  {name}: the judge passes {rate:.0%} of {len(passed)}, corrected {result:.0%} "
            f"(95% interval {low:.0%} to {high:.0%})"
        )
    if known:
        print(
            "  Where the truth of every trace is known, the corrected share is always the true\n"
            "  one. The correction is for traces without a known truth, such as live ones."
        )


# --- two people ---


def _compare_people(person: str, other: str, names: list[str], split: str) -> None:
    if person == other:
        raise ValueError("name two different people")
    first, second = _opinions(person, names), _opinions(other, names)
    wanted = {
        i
        for i in {**first, **second}
        if (not names or i.partition("/")[0] in names) and split in ("all", split_of(_case(i)))
    }
    both = [i for i in first if i in second and i in wanted]
    print(f"{person} compared with {other}: {', '.join(names) or 'all traces'} (split {split})")
    _print_size(both)
    for name, opinions in ((person, first), (other, second)):
        if missing := len(wanted - opinions.keys()):
            print(f"left out: {missing} not labelled by {name}")
    if not both:
        return
    table = Table.of((first[i][0], second[i][0]) for i in both)
    _print_table(table, (f"{person}: bad", f"{person}: good"), (f"{other}: bad", f"{other}: good"))
    print()
    print(f"{'agreement':18}{table.agreement:4.0%}  ({table.chance_agreement:.0%} by chance)")
    value = kappa(table)
    if value is None:
        print("Cohen's kappa        -  (both gave every trace the same label)")
    else:
        print(f"Cohen's kappa     {value:4.2f}  (0 is chance, 1 is perfect)")
    titles = (f"Good only for {other}", f"Good only for {person}")
    _print_disagreements(both, (person, first), (other, second), titles)


# --- printing ---


def _print_size(ids: list[str]) -> None:
    cases = len({_case(i) for i in ids})
    print(f"{len(ids)} traces of {cases} different cases")
    if cases < len(ids):
        print("Traces of the same case are alike, so this is less evidence than it looks.")


def _print_table(table: Table, rows: tuple[str, str], columns: tuple[str, str]) -> None:
    first, second = (len(column) + 3 for column in columns)
    side = max(map(len, rows)) + 1
    print(f"\n{'':{side}}{columns[0]:>{first}}{columns[1]:>{second}}")
    print(f"{rows[0]:{side}}{table.bad_fail:>{first}}{table.bad_pass:>{second}}")
    print(f"{rows[1]:{side}}{table.good_fail:>{first}}{table.good_pass:>{second}}")


def _print_rate(name: str, hits: int, n: int) -> None:
    if not n:
        print(f"{name:18}   -  (there are none)")
        return
    low, high = wilson(hits, n)
    print(f"{name:18}{hits / n:4.0%}  ({hits} of {n}, 95% interval {low:.0%} to {high:.0%})")


def _print_disagreements(
    ids: list[str], first: tuple[str, Opinions], second: tuple[str, Opinions], titles: tuple
) -> None:
    """All traces where the two differ: those that the first calls bad, then the opposite."""
    for good, title in zip((False, True), titles, strict=True):
        differ = [i for i in ids if first[1][i][0] is good and second[1][i][0] is not good]
        if differ:
            print(f"\n{title}: {len(differ)}")
        for trace_id in sorted(differ):
            print(f"  {trace_id}")
            for name, opinions in (first, second):
                print(f"    {name}: {' '.join(opinions[trace_id][1].split()) or '-'}")
