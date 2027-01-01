"""Review first failures separately from the original verdicts."""

import json
from collections import Counter

from evals import labels, runs
from evals.judge import split_of

HELP = "categorize the first failure in each bad development conversation"

# docs/RUBRIC.md resolves only these disagreements. Keep both original reviews.
AGREED = {
    "shared-1/exp-046": False,
    "shared-1/exp-033": True,
    "shared-1/exp-008": False,
    "shared-1/exp-034": False,
    "shared-1/bal-021": False,
}


def add_arguments(parser):
    parser.add_argument("run")
    parser.add_argument("--as", dest="person", required=True)
    parser.add_argument("--include-test", action="store_true", help="privately review both splits")
    parser.add_argument("--counts", action="store_true", help="report without making choices")


def failures(run, reviews):
    for trace in run.traces:
        if trace.id in AGREED:
            passed = AGREED[trace.id]
        else:
            votes = {rows[trace.id]["passed"] for rows in reviews.values() if trace.id in rows}
            if len(votes) != 1 or any(trace.id not in rows for rows in reviews.values()):
                continue
            passed = votes.pop()
        if not passed:
            yield trace


def choose(trace, reviews, names):
    print(f"\n{trace.case_id} · {trace.skill} · {trace.scenario}")
    for turn in trace.turns:
        print("User:", turn["user"])
        print("Tally:", turn["reply"])
    for person, rows in reviews.items():
        row = rows.get(trace.id)
        if row:
            print(person, "good" if row["passed"] else "bad", row["critique"])
    for i, (name, definition) in enumerate(names.items(), 1):
        print(f"{i}. {name} — {definition}")
    while True:
        answer = input("First failure (number, Enter skips, q stops): ").strip()
        if answer in ("", "q"):
            return answer
        if answer in map(str, range(1, len(names) + 1)):
            return list(names)[int(answer) - 1]


def spread(traces, key):
    counts = Counter(getattr(t, key) for t in traces)
    return ", ".join(f"{name} ({n})" for name, n in sorted(counts.items())) or "—"


def report(bad, choices, names):
    dev = [t for t in bad if split_of(t.case_id) == "dev"]
    test = [t for t in bad if split_of(t.case_id) == "test"]
    print(f"Development: {len(dev)} bad. Test: {len(test)} bad.")
    print("| Category | Dev count | Dev share | Dev skills | Dev scenarios | Test count |")
    print("|---|---:|---:|---|---|---:|")
    for name in [*names, None]:
        group = [t for t in dev if choices.get(t.id) == name]
        n = sum(choices.get(t.id) == name for t in test)
        share = f"{len(group) / len(dev):.1%}" if dev else "—"
        print(
            f"| {name or 'Unassigned'} | {len(group)} | {share} | "
            f"{spread(group, 'skill')} | {spread(group, 'scenario')} | {n} |"
        )


def run(args):
    path = (
        labels.label_file(args.person).parent
        / "errors"
        / runs.check_name(args.run)
        / f"{args.person}.json"
    )
    names = json.loads((labels.LABELS / "categories.json").read_text())
    if (
        not isinstance(names, dict)
        or not names
        or any(not k.strip() or not isinstance(v, str) or not v.strip() for k, v in names.items())
    ):
        raise ValueError("Expected category names and definitions")
    reviews = {p: labels.load_labels(p) for p in ("anamika", "aayush")}
    bad = list(failures(runs.load_run(args.run), reviews))
    choices = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(choices, dict) or any(v not in names for v in choices.values()):
        raise ValueError("Check saved categories before continuing")
    if not args.counts:
        for trace in bad:
            if trace.id in choices or (not args.include_test and split_of(trace.case_id) != "dev"):
                continue
            try:
                answer = choose(trace, reviews, names)
            except EOFError:
                break
            if answer == "q":
                break
            if answer:
                choices[trace.id] = answer
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".part")
                temp.write_text(json.dumps(choices, indent=2, sort_keys=True) + "\n")
                temp.replace(path)
    report(bad, choices, names)
    return 0
