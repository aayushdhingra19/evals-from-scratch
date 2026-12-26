"""Shortcuts for building traces without a model."""

from __future__ import annotations

from evals.cases import Case
from evals.traces import Trace, record
from tally.models import ScriptedModel


def make_case(**changes) -> Case:
    values = {
        "id": "t-1",
        "skill": "expenses",
        "scenario": "test",
        "turns": ["I paid 90 for groceries for all of us"],
        "expect": {},
    }
    return Case(**{**values, **changes})


def add(amount: float, split: list, paid_by: str = "Mia", description: str = "groceries") -> dict:
    """An add_expense action. `split` holds names or (name, amount) pairs."""
    parts = [{"name": s} if isinstance(s, str) else {"name": s[0], "amount": s[1]} for s in split]
    args = {"description": description, "amount": amount, "paid_by": paid_by, "split": parts}
    return {"tool": "add_expense", "args": args}


def say(text: str) -> dict:
    return {"reply": text}


def play(case: Case, *outputs) -> Trace:
    """The trace of a case when the model answers with exactly these outputs."""
    return record(case, ScriptedModel(outputs), "v1", "test")
