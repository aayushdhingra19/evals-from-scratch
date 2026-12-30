"""Two independent groups of users, one binary observation per user."""

import math
import random
from statistics import NormalDist

from tally.assistant import GAVE_UP, GAVE_UP_CHANGED
from tally.experiments import PROMPTS, assign

Z = NormalDist().inv_cdf(0.975)


def outcomes(rows: list[dict], experiment: str) -> dict[str, list[bool]]:
    """Use the first recorded turn per user in the append-only chat log."""
    seen = set()
    groups = {"A": [], "B": []}
    for row in rows:
        if row.get("experiment") != experiment:
            continue
        user = row.get("user")
        if not user or not row.get("turns"):
            raise ValueError("An experiment trace lacks a user or a turn.")
        group = assign(user, experiment)
        if row.get("variant") != group or row.get("prompt") != PROMPTS[group]:
            raise ValueError("The stored prompt or variant disagrees with the assignment.")
        if user in seen:
            continue
        seen.add(user)
        first = row["turns"][0]
        ok = bool(first["reply"].strip()) and first["reply"].strip() not in (
            GAVE_UP,
            GAVE_UP_CHANGED,
            "Sorry, I could not verify my reply.",
        )
        groups[group].append(ok and not any("error" in step for step in first["steps"]))
    return groups


def _wilson(rate: float, n: int) -> tuple[float, float]:
    center = (n * rate + Z**2 / 2) / (n + Z**2)
    radius = Z * math.sqrt(n * rate * (1 - rate) + Z**2 / 4) / (n + Z**2)
    return center - radius, center + radius


def interval(a: float, na: int, b: float, nb: int) -> tuple[float, float]:
    """Newcombe 95% interval for B minus A from independent Wilson bounds."""
    # Continuity correction: allow half an observation on either side of each rate.
    la = _wilson(max(0, a - 0.5 / na), na)[0]
    ua = _wilson(min(1, a + 0.5 / na), na)[1]
    lb = _wilson(max(0, b - 0.5 / nb), nb)[0]
    ub = _wilson(min(1, b + 0.5 / nb), nb)[1]
    return b - a - math.hypot(b - lb, ua - a), b - a + math.hypot(ub - b, a - la)


def users_per_arm(lift: float) -> int:
    """Normal approximation for 80% power, two-sided alpha .05, baseline 50%."""
    a, b = 0.5, 0.5 + lift
    pooled = (a + b) / 2
    null = Z * math.sqrt(2 * pooled * (1 - pooled))
    alternative = NormalDist().inv_cdf(0.8) * math.sqrt(a * (1 - a) + b * (1 - b))
    return math.ceil(((null + alternative) / lift) ** 2)


def simulate(n: int, lift: float, trials: int = 5000) -> float:
    """Each random bit is one independent user with a 50% success chance."""
    rng = random.Random(0)
    significant = 0
    for _ in range(trials):
        a = rng.getrandbits(n).bit_count()
        if lift:
            b = sum(rng.random() < 0.5 + lift for _ in range(n))
        else:
            b = rng.getrandbits(n).bit_count()
        low, high = interval(a / n, n, b / n, n)
        significant += low > 0 or high < 0
    return significant / trials
