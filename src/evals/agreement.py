"""How well two opinions about the same traces agree, and what a judge's pass rate is worth.

Most traces are good, so a judge that always says "pass" agrees with the truth most of the time and
is still useless. That is why its two kinds of errors are counted separately:

    failures caught     of the truly bad traces, the share that the judge fails
    good ones passed    of the truly good traces, the share that the judge passes
"""

from __future__ import annotations

import math
import random
from collections.abc import Iterable
from dataclasses import dataclass

Z = 1.959964  # 95% of a normal distribution lies within this many standard deviations
MIN_SKILL = 0.1  # see `corrected`
DRAWS = 2000


@dataclass(frozen=True)
class Table:
    """The four possible pairs. The first word is the truth, the second is what the judge says."""

    bad_fail: int
    bad_pass: int
    good_fail: int
    good_pass: int

    @classmethod
    def of(cls, pairs: Iterable[tuple[bool, bool]]) -> Table:
        """From pairs of (really good, passed by the judge)."""
        pairs = list(pairs)
        return cls(*(pairs.count(p) for p in [(0, 0), (0, 1), (1, 0), (1, 1)]))

    @property
    def bad(self) -> int:
        return self.bad_fail + self.bad_pass

    @property
    def good(self) -> int:
        return self.good_fail + self.good_pass

    @property
    def total(self) -> int:
        return self.bad + self.good

    @property
    def agreement(self) -> float:
        return (self.bad_fail + self.good_pass) / self.total

    @property
    def chance_agreement(self) -> float:
        """The agreement of two people who say "good" as often as these, but at random."""
        said_good = self.bad_pass + self.good_pass
        return (self.good * said_good + self.bad * (self.total - said_good)) / self.total**2


def wilson(hits: int, n: int) -> tuple[float, float]:
    """The 95% interval of a share. Unlike the usual formula it also works near 0% and 100%."""
    share = hits / n
    middle = share + Z**2 / (2 * n)
    reach = Z * math.sqrt(share * (1 - share) / n + Z**2 / (4 * n**2))
    scale = 1 + Z**2 / n
    return max(0.0, (middle - reach) / scale), min(1.0, (middle + reach) / scale)


def kappa(table: Table) -> float | None:
    """Cohen's kappa: the agreement beyond chance. 0 is chance, 1 is perfect.

    None when both gave every trace the same label: then chance alone explains everything.
    """
    chance = table.chance_agreement
    return None if chance == 1 else (table.agreement - chance) / (1 - chance)


def corrected(pass_rate: float, good_passed: float, caught: float) -> float | None:
    """The share of really good traces behind a judge's pass rate (Rogan and Gladen, 1978).

    Let g be the share of really good traces. The judge passes a share `good_passed` of those, and
    it also passes the bad ones that it does not catch:

        pass_rate = g * good_passed + (1 - g) * (1 - caught)

    Solved for g:

        g = (pass_rate + caught - 1) / (good_passed + caught - 1)

    In the usual words "positive" is "good" here, so `good_passed` is the sensitivity (TPR) and
    `caught` the specificity (TNR). Sampling noise can push g out of 0..1, so it is cut off there.

    The denominator is what the judge adds to guessing. It is 0 for a judge that passes the same
    share of good and bad traces. Below MIN_SKILL an error of 1 point in the pass rate would become
    more than 10 points in the result, so there is no result: None.
    """
    skill = good_passed + caught - 1
    if skill < MIN_SKILL:
        return None
    return min(1.0, max(0.0, (pass_rate + caught - 1) / skill))


def corrected_interval(
    table: Table, passed: int, judged: int, seed: int = 0
) -> tuple[float, float]:
    """A 95% bootstrap interval for `corrected`, when the judge passed `passed` of `judged` traces.

    All three rates come from samples, so all three are drawn again: the outcomes of the truly bad
    traces, those of the truly good ones, and the verdicts on the judged traces.
    """
    rng = random.Random(seed)

    def draw(hits: int, n: int) -> float:
        # One more pass and one more fail: otherwise 5 failures caught out of 5 would count as a
        # judge that certainly never misses one.
        share = (hits + 1) / (n + 2)
        return sum(rng.random() < share for _ in range(n)) / n

    results = []
    for _ in range(DRAWS):
        result = corrected(
            draw(passed, judged), draw(table.good_pass, table.good), draw(table.bad_fail, table.bad)
        )
        # A judge that only guesses is compatible with every share, so such a draw widens both ends.
        results += [0.0, 1.0] if result is None else [result]
    results.sort()
    cut = int(0.025 * len(results))
    return results[cut], results[-1 - cut]
