"""A self-contained report of finished runs."""

import argparse
import json
from collections import Counter, defaultdict
from html import escape
from math import sqrt
from pathlib import Path

from evals.runs import Run, load_run, run_names, run_settings
from tally.ledger import Ledger

HELP = "write an offline page showing pass rates over time"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--out", type=Path, default=Path("history.html"), help="output HTML file")


def _rate(rows: list[dict]) -> str:
    """Pass rate with a 95% Wilson score interval, even when all or none pass."""
    n = len(rows)
    if not n:
        return "No results"
    passed = sum(row["passed"] for row in rows)
    z = 1.96
    center = (passed + z * z / 2) / (n + z * z)
    half = z * sqrt(passed * (1 - passed / n) + z * z / 4) / (n + z * z)
    low, high = max(0, center - half), min(1, center + half)
    return f"<strong>{passed / n:.1%}</strong> ({passed}/{n}) <small>{low:.1%}–{high:.1%}</small>"


def _card(run: Run) -> str:
    by_skill = defaultdict(list)
    failures = Counter()
    for row in run.results:
        by_skill[row["skill"]].append(row)
        failures.update(c["check"] for c in row["checks"] if not c["passed"])
    skills = "".join(
        f"<dt>{escape(skill)}</dt><dd>{_rate(rows)}</dd>"
        for skill, rows in sorted(by_skill.items())
    )
    failed = ", ".join(f"{escape(name)} ({count})" for name, count in failures.most_common(5))
    meta = run.meta
    return f"""<article>
    <h3>{escape(run.name)}</h3>
    <small>{escape(meta.get("started", ""))} · {escape(meta.get("model", "unknown model"))}
    · Prompt {escape(meta.get("prompt", "unknown"))}
    · {escape(run_settings(meta))}</small>
    <p>Overall {_rate(run.results)}</p>
    <dl>{skills}</dl>
    <p>Most frequent failed checks · {failed or "None"}</p>
    </article>"""


HEADER = """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tally run history</title>
<style>
body {max-width: 48rem; margin: auto; padding: 1rem; font: 1rem/1.5 system-ui;
      color: #152937; background: #f3f6f7; overflow-wrap: anywhere}
article {background: white; padding: 1rem; margin: .8rem 0; border-radius: .6rem}
h2 {border-top: .2rem solid #215e64; padding-top: 1rem}
h3 {margin: 0}
strong {color: #12615a}
small {color: #46596a}
dl {display: grid; grid-template-columns: 1fr 2fr; gap: .4rem}
dd {margin: 0}
@media (max-width: 32rem) {dl {display: block} dd {margin-bottom: .6rem}}
</style>
<body><h1>Tally run history</h1>
<p>Pass rates show cases passed / cases graded and a 95% Wilson interval.</p>
"""


def _case_set(run: Run) -> tuple | str:
    """Compare saved inputs, not today's suite. A crash can hide later messages."""
    fingerprint = run.meta.get("cases_sha256")
    if not fingerprint:
        return run.name
    rows = {row["case_id"]: sorted(c["check"] for c in row["checks"]) for row in run.results}
    if set(rows) != {t.case_id for t in run.traces} or any(t.error for t in run.traces):
        return run.name
    return fingerprint, tuple(
        sorted(
            (
                trace.case_id,
                trace.skill,
                tuple(rows[trace.case_id]),
                tuple(turn["user"] for turn in trace.turns),
                json.dumps(Ledger.from_dict(trace.before).to_dict(), sort_keys=True),
            )
            for trace in run.traces
        )
    )


def run(args: argparse.Namespace) -> int:
    groups = defaultdict(list)
    for name in run_names():
        saved = load_run(name)
        groups[_case_set(saved)].append(_card(saved))

    parts = [HEADER]
    if not groups:
        parts.append("<p>No finished runs yet.</p>")
    for index, (key, cards) in enumerate(groups.items(), 1):
        parts.append(f"<section><h2>Case set {index}</h2>")
        if isinstance(key, str):
            parts.append(
                "<p>Missing case fingerprint or incomplete data. This run stands alone.</p>"
            )
        else:
            parts.append(
                f"<p>{len(key[1])} cases · Same IDs, skills, messages, ledgers and check names.</p>"
            )
        if len(groups) > 1:
            parts.append("<p>These scores are not comparable with other case sets.</p>")
        parts.extend(cards)
        parts.append("</section>")
    parts.append("</body></html>")
    args.out.write_text("\n".join(parts), encoding="utf-8")
    print(f"Saved {args.out}")
    return 0
