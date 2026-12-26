"""Level 1: checks in plain code. Fast, free, and always the same answer.

A check is a function `(trace, case, value) -> str | None`. It returns None when the trace is fine
and otherwise one sentence that says what is wrong. `value` is what the case gives under `expect`.

    @check
    def replies_with(trace, case, value): ...      # runs when a case has "replies_with" in expect

    @check(always=True)
    def no_internal_ids(trace, case, value): ...   # runs on every trace, value is None
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass

from evals.cases import Case
from evals.traces import Trace

CheckFunction = Callable[[Trace, Case, object], str | None]


@dataclass(frozen=True)
class Result:
    check: str
    passed: bool
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


CHECKS: dict[str, CheckFunction] = {}
ALWAYS: list[str] = []


def check(function: CheckFunction | None = None, *, always: bool = False):
    def register(function: CheckFunction) -> CheckFunction:
        name = function.__name__
        if name in CHECKS and CHECKS[name].__module__ != function.__module__:
            raise ValueError(f"two checks are called {name}")
        CHECKS[name] = function
        if always and name not in ALWAYS:
            ALWAYS.append(name)
        return function

    return register(function) if function else register


def grade(trace: Trace, case: Case) -> list[Result]:
    """Run the checks that apply. A trace passes when all of them pass."""
    if trace.error:
        return [Result("no_crash", False, trace.error)]
    unknown = set(case.expect) - set(CHECKS)
    if unknown:
        raise ValueError(f"case {case.id}: unknown checks {sorted(unknown)}")
    results = [Result("no_crash", True)]
    for name in [*ALWAYS, *(n for n in case.expect if n not in ALWAYS)]:
        problem = CHECKS[name](trace, case, case.expect.get(name))
        results.append(Result(name, problem is None, problem or ""))
    return results


# --- checks for every trace, whatever the skill ---


@check(always=True)
def no_internal_ids(trace: Trace, case: Case, value: object) -> str | None:
    """Ids such as exp_0b5b105f are in tool results, but users must never see them."""
    for turn in trace.turns:
        found = re.search(r"\b[a-z]{2,5}_[0-9a-f]{8}\b", turn["reply"])
        if found:
            return f"The reply shows the internal id {found[0]}."
    return None


@check(always=True)
def reply_is_text(trace: Trace, case: Case, value: object) -> str | None:
    """The user must get a sentence, not nothing and not JSON."""
    for turn in trace.turns:
        reply = turn["reply"].strip()
        if not reply:
            return "The reply is empty."
        if reply[0] in "{[" and reply[-1] in "}]":
            return "The reply is JSON."
    return None
