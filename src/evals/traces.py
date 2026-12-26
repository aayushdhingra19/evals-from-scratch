"""A trace is the full record of one conversation: what was said, called, returned and stored."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from evals.cases import Case
from tally.assistant import Assistant
from tally.ledger import Ledger
from tally.models import Model


@dataclass
class Trace:
    id: str  # "<run>/<case id>"
    case_id: str
    skill: str
    scenario: str
    persona: str
    source: str
    model: str
    prompt: str  # version of the system prompt
    created: str  # UTC, ISO 8601
    before: dict  # the ledger as a dictionary, before the conversation
    turns: list[dict]  # from Assistant.send: user, steps, reply ("" after a crash), seconds
    after: dict  # the ledger after the conversation
    error: str | None = None  # set when the program itself failed
    experiment: str | None = None
    user: str | None = None
    variant: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def steps(self) -> list[dict]:
        """All tool calls: {"tool", "args"} plus either "result" or "error"."""
        return [step for turn in self.turns for step in turn["steps"]]

    @property
    def reply(self) -> str:
        """The last thing the user read."""
        return self.turns[-1]["reply"] if self.turns else ""

    @property
    def new_expenses(self) -> list[dict]:
        old = {expense["id"] for expense in self.before["expenses"]}
        return [expense for expense in self.after["expenses"] if expense["id"] not in old]

    @property
    def people(self) -> list[str]:
        return self.before["people"]

    @property
    def me(self) -> str:
        return self.before["me"]


def record(case: Case, model: Model, prompt: str, run: str) -> Trace:
    """Play one case against the assistant."""
    ledger: Ledger = case.ledger()
    before = ledger.to_dict()
    turns, error = [], None
    try:
        assistant = Assistant(model, ledger, prompt)
        turns = assistant.turns
        for text in case.turns:
            assistant.send(text)
    except Exception as problem:  # a crash of the product is a result, not the end of the run
        error = f"{type(problem).__name__}: {problem}"
    return Trace(
        id=f"{run}/{case.id}",
        case_id=case.id,
        skill=case.skill,
        scenario=case.scenario,
        persona=case.persona,
        source=case.source,
        model=model.name,
        prompt=prompt,
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        before=before,
        turns=turns,
        after=ledger.to_dict(),
        error=error,
    )
