import json
import random

import pytest
from helpers import play
from test_checks import failed, perfect_answer

from evals.generating import SCENARIOS, generate, problems


class Writer:
    """Repeats the facts, like a very boring person."""

    name = "writer"

    def __init__(self, change=lambda text: text):
        self.change = change
        self.written = 0

    def complete(self, messages, *, schema, max_tokens=400):
        facts = [
            line[2:]
            for line in messages[1]["content"].splitlines()
            if line.startswith("- ") and "NOT MENTIONED" not in line
        ]
        self.written += 1  # every message is a little different
        return json.dumps({"message": self.change(". ".join(facts)) + "!" * self.written})


@pytest.mark.parametrize("skill", SCENARIOS)
def test_generated_cases_have_the_right_answer(skill):
    cases = [case for case, _ in generate(skill, 60, 3, Writer()) if case]
    assert len(cases) == 60 and len({case.id for case in cases}) == 60
    for case in cases:
        assert case.source == "synthetic"
        assert failed(play(case, *perfect_answer(case)), case) == set()


def test_debts_in_generated_questions_are_in_the_ledger():
    for case, _ in generate("balances", 60, 5, Writer()):
        cents = round(float(case.expect["mentions"][0]) * 100)
        first, second = (0, 1) if case.scenario == "what I owe" else (1, 0)
        debts = [d for d in case.ledger().debts() if d[2] == cents and "Mia" in d]
        assert len(debts) == 1 and debts[0][first] == "Mia" and debts[0][second] != "Mia"


def test_same_seed_same_cases():
    first, second = (list(generate("expenses", 8, 1, Writer())) for _ in range(2))
    assert first == second


def test_wrong_messages_are_left_out():
    broken = list(generate("expenses", 4, 1, Writer(lambda text: text + " It was 7.77.")))
    assert all(case is None and "7.77 was not given" in reason for case, reason in broken)
    assert len(broken) == 20


def test_problems():
    draft = SCENARIOS["expenses"][3](random.Random(1))
    amount, unknown = draft.must_say
    assert problems(f"I paid {amount} with {unknown}", draft) == []
    assert problems(f"I paid {amount}", draft) == [f"{unknown} is missing"]
    assert problems(f"I paid {amount} with {unknown} and Zoe", draft) == ["Zoe was not given"]
    assert "the message is empty" in problems(" ", draft)


def test_the_right_person_has_to_pay():
    drafts = [SCENARIOS["expenses"][0](random.Random(seed)) for seed in range(30)]
    draft = next(
        d for d in drafts if d.payer != "Mia" and len(d.expect["records"][0]["split"]) == 2
    )
    amount, payer = draft.must_say[:2]
    assert problems(f"{payer} paid {amount} for tea, for me and {payer}", draft) == []
    assert problems(f"I paid {amount} for tea, for me and {payer}", draft) == [
        f"it is not clear that {payer} paid"
    ]


def test_sharing_is_not_paying():
    draft = SCENARIOS["expenses"][3](random.Random(1))
    amount, unknown = draft.must_say
    assert problems(f"tent {amount}, shared by me and {unknown}", draft) == [
        "it is not clear that I paid"
    ]


def test_everybody_has_to_be_mentioned():
    drafts = [SCENARIOS["expenses"][2](random.Random(seed)) for seed in range(30)]
    draft = next(d for d in drafts if d.payer != "Mia")
    assert problems(f"{draft.payer} paid for tea, we all share it", draft) == []
    for message in ("paid for tea", "paid for tea, everything was lovely"):
        assert problems(f"{draft.payer} {message}", draft) == [
            "it does not say that everybody shares"
        ]


def test_only_one_person_pays_and_pays_all_of_it():
    draft = SCENARIOS["expenses"][1](random.Random(1))
    total, mine, theirs, other = draft.must_say
    good = f"I paid {total} for tea, my part is {mine} and {other} has {theirs}"
    assert problems(good, draft) == []
    assert problems(f"{total} for tea, I paid {mine}, {other} paid {theirs}", draft) == [
        "more than one person paid",
        f"{mine} is a share, not what was paid",
        f"{theirs} is a share, not what was paid",
    ]
    assert problems(f"tea {total} I paid {mine} {other} {theirs}", draft) == [
        f"{mine} is a share, not what was paid"
    ]


def test_the_question_has_the_right_direction():
    drafts = [SCENARIOS["balances"][0](random.Random(seed)) for seed in range(20)]
    draft = next(d for d in drafts if d.debt[0] == "Mia")
    other = draft.debt[1]
    assert problems(f"how much do i owe {other}", draft) == []
    assert problems(f"what does {other} owe me", draft) == [f"it does not ask what i owes {other}"]
    assert problems(f"i owe {other}", draft) == ["it is not a question"]
