"""Compare two runs case by case, and say how sure the difference is."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from evals.runs import Run
from tally.ledger import Ledger


def mcnemar_p(fixed: int, broken: int) -> float:
    """The exact McNemar test: if a change was as likely to fix as to break a case, how likely is
    a split at least as uneven as this one? (Two-sided binomial test on the cases that differ.)"""
    total = fixed + broken
    tail = sum(math.comb(total, k) for k in range(min(fixed, broken) + 1))
    return min(1.0, 2 * tail / 2**total)


def bootstrap_interval(
    differences: list[int], resamples: int = 10_000, seed: int = 0
) -> tuple[float, float]:
    """95% interval of the mean, by drawing the cases again with replacement (percentile method).

    `differences` has one value per case: new passed minus old passed, so -1, 0 or 1.
    """
    rng = random.Random(seed)
    size = len(differences)
    means = sorted(sum(rng.choices(differences, k=size)) / size for _ in range(resamples))
    tail = resamples // 40  # 2.5% on each side
    return means[tail], means[-tail - 1]


def same_texts(first: list[str], first_complete: bool, second: list[str], second_complete: bool):
    """Were the same messages sent? A crashed conversation has only the ones before the crash."""
    length = min(len(first), len(second))
    if first[:length] != second[:length]:
        return False
    if len(first) == len(second):
        return True
    return not (first_complete if len(first) < len(second) else second_complete)


def same_ledger(first: dict, second: dict) -> bool:
    """Compare stored ledgers as ledgers, so that a field added later does not make them differ."""
    return Ledger.from_dict(first) == Ledger.from_dict(second)


@dataclass(frozen=True)
class Pair:
    """The two result rows of one case."""

    old: dict
    new: dict


def pair(old: Run, new: Run) -> tuple[list[Pair], dict[str, list[str]]]:
    """The cases that both runs have with the same conversation, and the others by reason."""

    def by_case(run: Run) -> dict:
        rows = {row["case_id"]: row for row in run.results}
        return {t.case_id: (t, rows[t.case_id]) for t in run.traces if t.case_id in rows}

    first, second = by_case(old), by_case(new)
    left_out = {
        f"only in {old.name}": sorted(first.keys() - second.keys()),
        f"only in {new.name}": sorted(second.keys() - first.keys()),
        "the conversation differs": [],
    }
    pairs = []
    for case_id in sorted(first.keys() & second.keys()):
        (a, a_row), (b, b_row) = first[case_id], second[case_id]
        texts = same_texts(
            [turn["user"] for turn in a.turns],
            a.error is None,
            [turn["user"] for turn in b.turns],
            b.error is None,
        )
        if texts and same_ledger(a.before, b.before):
            pairs.append(Pair(a_row, b_row))
        else:
            left_out["the conversation differs"].append(case_id)
    return pairs, {reason: ids for reason, ids in left_out.items() if ids}
