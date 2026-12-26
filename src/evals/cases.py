"""Test cases: a starting ledger, what the user says, and what has to be true afterwards.

Every folder in evals/suites is the suite of one skill. It holds `cases.jsonl` with the cases and,
if the shared checks are not enough, `checks.py` with checks of its own. Suites are found by
looking through the package, so a new suite is a new folder and nothing else has to change.
"""

from __future__ import annotations

import importlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from tally.ledger import Ledger
from tally.skills.expenses import add_expense

SUITES = Path(__file__).parent / "suites"
SOURCES = ("handwritten", "synthetic", "real")


@dataclass(frozen=True)
class Case:
    id: str
    skill: str
    scenario: str  # the situation, e.g. "missing amount", not the hoped-for outcome
    turns: list[str]  # what the user says, one message after another
    expect: dict  # name of a check -> its parameters
    me: str = "Mia"
    people: list[str] = field(default_factory=lambda: ["Mia", "Sam", "Ana"])
    expenses: list[dict] = field(default_factory=list)  # arguments of add_expense
    persona: str = "plain"
    source: str = "handwritten"

    def __post_init__(self) -> None:
        if not self.turns or not all(isinstance(t, str) and t.strip() for t in self.turns):
            raise ValueError(f"case {self.id}: every turn needs a text")
        if self.source not in SOURCES:
            raise ValueError(f"case {self.id}: unknown source {self.source!r}")

    def ledger(self) -> Ledger:
        """A new ledger in the starting state of this case."""
        ledger = Ledger(self.me, list(self.people))
        for expense in self.expenses:
            add_expense(ledger, expense)
        return ledger

    def to_dict(self) -> dict:
        return asdict(self)


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as error:
                    raise ValueError(f"{path}, line {number}: {error}") from None
    return rows


def write_jsonl(path: Path, rows: list[dict]) -> None:
    """Replace the file in one step, so that an interruption never leaves half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    with partial.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    partial.replace(path)


def suite_names() -> list[str]:
    return sorted(p.parent.name for p in SUITES.glob("*/cases.jsonl"))


def load_cases(skills: list[str] | None = None) -> list[Case]:
    """The cases of the given suites, or of all.

    The checks of all suites are registered, because a check with always=True in one suite counts
    for the traces of the others too.
    """
    known = suite_names()
    for skill in skills or []:
        if skill not in known:
            raise ValueError(f"no suite {skill!r}; there are: {', '.join(known)}")
    for skill in known:
        if (SUITES / skill / "checks.py").exists():
            importlib.import_module(f"evals.suites.{skill}.checks")
    cases = []
    for skill in skills or known:
        for row in read_jsonl(SUITES / skill / "cases.jsonl"):
            case = Case(**row)
            if case.skill != skill:
                raise ValueError(f"case {case.id} is in suite {skill} but says {case.skill}")
            cases.append(case)
    ids = [case.id for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError(f"case ids used twice: {sorted({i for i in ids if ids.count(i) > 1})}")
    return cases
