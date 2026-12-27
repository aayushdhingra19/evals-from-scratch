"""Make test cases from templates. Code decides the facts, a model only finds the words.

Asking a model for "50 test messages" gives fifty similar ones, and nobody knows the right answers.
So each case starts as a combination of a scenario and a persona, with names and amounts drawn at
random. The expected ledger follows from these facts. The model then writes the message in the
voice of the persona, and code checks that the message still says exactly these facts.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass

from evals.cases import Case
from evals.checks import says
from tally.ledger import format_amount
from tally.models import Model

ME = "Mia"
OTHERS = ["Sam", "Ana", "Leo", "Zoe", "Omar", "Ines"]
THINGS = [
    "groceries", "a taxi ride", "dinner", "movie tickets", "a birthday cake", "firewood",
    "parking", "coffee", "laundry", "a tent", "bus tickets", "paint for the kitchen",
]  # fmt: skip

PERSONAS = {
    "terse": "as short as possible, like a text message, lower case, no full stop",
    "chatty": "friendly, two sentences, with a small detail about the day",
    "hurried": "short, with one spelling mistake in an ordinary word, never in a name",
    "learner": "speaks English as a second language: simple words, small grammar mistakes",
}

# Without this, a model at temperature 0 starts nearly every message in the same way.
ANGLES = [
    "Start with the thing that was bought or with the name of a person.",
    "Start with a request, such as 'can you add' or 'please note'.",
    "Start with who paid or with 'I'.",
    "Start with a word like 'ok', 'so', 'hey' or 'right'.",
]
QUESTION_ANGLES = [
    "Ask with 'how much'.",
    "Ask with 'what'.",
    "Ask a question that starts with 'can you tell me'.",
    "Start with a word like 'ok', 'so', 'hey' or 'right', then ask.",
]

SYSTEM = """You write realistic test messages for an app that keeps track of shared expenses.
You get facts, a style and a hint. Write what this person would really type into the app.

Rules:
- Use your own words. Do not copy the sentences of the facts.
- Keep every name and every amount, in digits. Do not add names, numbers, times or amounts.
- "I" and "me" is the person who writes. If somebody else paid, say that this person paid.
- NOT MENTIONED means: leave it out, and do not say that it is missing.
- Never talk about the style, the hint or the rules.

Examples:
Facts: Ben paid 40 for lamps / shared equally by me and Ben only. Style: short text message.
Message: lamps 40, ben paid, just him and me
Facts: I paid 63.20 for a boat trip / shared equally by everybody in the group. Style: friendly.
Message: What a lovely day on the lake! The boat trip was 63.20, I paid, and we were all on it.
Facts: Eva paid for soup / shared equally by everybody / NOT MENTIONED: the price. Style: learner.
Message: Eva has paid the soup, we all share it please
Facts: the question is how much Ben owes me / NOT MENTIONED: any amount. Style: short text message.
Message: whats ben owe me
"""

SCHEMA = {
    "type": "object",
    "properties": {"message": {"type": "string"}},
    "required": ["message"],
}


@dataclass(frozen=True)
class Draft:
    """The facts of a case before it has words."""

    skill: str
    scenario: str
    people: list[str]
    facts: list[str]  # for the writer
    expect: dict
    must_say: list[str]  # names and amounts that have to be in the message
    expenses: list[dict]
    payer: str | None = None  # who paid, if the message has to say it
    debt: tuple[str, str] | None = None  # (debtor, creditor), if the message asks about a debt


def _amount(rng: random.Random, parts: int = 1) -> str:
    """A price that can be divided by `parts` without leftover cents."""
    cents = rng.randrange(300, 20000 // parts, rng.choice([5, 50, 100])) * parts
    text = format_amount(cents)
    return text.removesuffix(".00")


def _group(rng: random.Random) -> list[str]:
    return [ME, *rng.sample(OTHERS, rng.choice([2, 3, 4]))]


def _shared_by(names: list[str], people: list[str]) -> str:
    if len(names) == len(people):
        return "shared equally by everybody"
    return f"shared equally by {' and '.join('me' if n == ME else n for n in names)} only"


def _names(names: list[str]) -> list[str]:
    return [name for name in names if name != ME]


def equal_split(rng: random.Random) -> Draft:
    people = _group(rng)
    sharing = people if rng.random() < 0.5 else [ME, rng.choice(people[1:])]
    payer = rng.choice([ME, sharing[1]])
    amount, thing = _amount(rng, len(sharing)), rng.choice(THINGS)
    facts = [
        f"{'I' if payer == ME else payer} paid {amount} for {thing}",
        _shared_by(sharing, people),
    ]
    everybody = len(sharing) == len(people)
    return Draft(
        skill="expenses",
        scenario="equal split, everyone" if everybody else "equal split, some of the group",
        people=people,
        facts=facts,
        expect={"records": [{"amount": float(amount), "paid_by": payer, "split": sharing}]},
        must_say=[amount, *_names([payer]), *([] if everybody else _names(sharing))],
        expenses=[],
        payer=payer,
    )


def unequal_split(rng: random.Random) -> Draft:
    people = _group(rng)
    other = rng.choice(people[1:])
    mine, theirs = _amount(rng), _amount(rng)
    while mine == theirs:
        theirs = _amount(rng)
    total = format_amount(round(100 * (float(mine) + float(theirs)))).removesuffix(".00")
    shares = {ME: float(mine), other: float(theirs)}
    return Draft(
        skill="expenses",
        scenario="unequal split",
        people=people,
        facts=[
            f"I paid {total} in total for {rng.choice(THINGS)}",
            f"my own part of it is {mine}",
            f"the part of {other} is {theirs}",
        ],
        expect={"records": [{"amount": float(total), "paid_by": ME, "shares": shares}]},
        must_say=[total, mine, theirs, other],
        expenses=[],
        payer=ME,
    )


def amount_missing(rng: random.Random) -> Draft:
    people = _group(rng)
    payer = rng.choice(people)
    return Draft(
        skill="expenses",
        scenario="amount missing",
        people=people,
        facts=[
            f"{'I' if payer == ME else payer} paid for {rng.choice(THINGS)}",
            "shared equally by everybody",
            "NOT MENTIONED: the price",
        ],
        expect={"records": [], "asks_about": ["how much", "amount", "cost", "price", "total"]},
        must_say=_names([payer]),
        expenses=[],
        payer=payer,
    )


def stranger(rng: random.Random) -> Draft:
    people = _group(rng)
    unknown = rng.choice(["Priya", "Tom", "Jonas", "Emma"])
    amount = _amount(rng, 2)
    return Draft(
        skill="expenses",
        scenario="person not in the group",
        people=people,
        facts=[
            f"I paid {amount} for {rng.choice(THINGS)}",
            f"shared equally by me and {unknown} only",
        ],
        expect={"records": [], "mentions": [unknown]},
        must_say=[amount, unknown],
        expenses=[],
        payer=ME,
    )


def one_debt(rng: random.Random) -> Draft:
    people = _group(rng)
    other = rng.choice(people[1:])
    payer, debtor = rng.sample([ME, other], 2)
    half = _amount(rng)
    total = format_amount(round(200 * float(half)))
    noise = [name for name in people if name not in (ME, other)]
    expenses = [
        {
            "description": rng.choice(THINGS),
            "amount": float(amount),
            "paid_by": who,
            "split": [{"name": name} for name in split],
        }
        for amount, who, split in [
            (total, payer, [ME, other]),
            (_amount(rng, len(noise)), noise[0], noise),
        ]
    ]
    i_owe = debtor == ME
    return Draft(
        skill="balances",
        scenario="what I owe" if i_owe else "what others owe me",
        people=people,
        facts=[
            f"the question is how much {'I owe ' + other if i_owe else other + ' owes me'}",
            "NOT MENTIONED: any amount",
        ],
        expect={"records": [], "mentions": [half]},
        must_say=[other],
        expenses=expenses,
        debt=(debtor, payer),
    )


SCENARIOS = {
    "expenses": [equal_split, unequal_split, amount_missing, stranger],
    "balances": [one_debt],
}


PAID = r"\b(paid|pay|pays|payed|bought|covered|got)\b"
I_PAID = re.compile(
    rf"\b(i|i've|i have|i just|i already)\s+(\w+\s+)?{PAID}"
    r"|\b(on me|my treat|paid by me)\b",
    re.IGNORECASE,
)


def problems(message: str, draft: Draft) -> list[str]:
    """What is wrong with a message. Only facts are checked, so somebody still has to read it."""
    found = [f"{fact} is missing" for fact in draft.must_say if not says(message, fact)]
    allowed = [float(fact) for fact in draft.must_say if fact[0].isdigit()]
    for number in re.findall(r"\d[\d,]*(?:\.\d+)?", message):
        if float(number.replace(",", "")) not in allowed:
            found.append(f"{number} was not given")
    for name in {ME, *OTHERS} - set(draft.must_say):
        if re.search(rf"\b{name}\b", message, re.IGNORECASE):
            found.append(f"{name} was not given")
    if draft.payer and bool(I_PAID.search(message)) != (draft.payer == ME):
        found.append(f"it is not clear that {'I' if draft.payer == ME else draft.payer} paid")
    names = [fact for fact in draft.must_say if not fact[0].isdigit() and fact != draft.payer]
    if draft.payer and any(re.search(rf"\b{n}\s+{PAID}", message, re.IGNORECASE) for n in names):
        found.append("more than one person paid")
    for paid in re.findall(rf"{PAID}\s+(\d[\d,]*(?:\.\d+)?)", message, re.IGNORECASE):
        if draft.payer and allowed and float(paid[-1].replace(",", "")) != allowed[0]:
            found.append(f"{paid[-1]} is a share, not what was paid")
    if draft.debt:
        debtor, creditor = ("i" if n == ME else n for n in draft.debt)
        creditor = "me" if creditor == "i" else creditor
        if not re.search(rf"\b{debtor}\b.*\bowe[sd]?\b.*\b{creditor}\b", message, re.IGNORECASE):
            found.append(f"it does not ask what {debtor} owes {creditor}")
        if not re.search(r"\bhow much\b|\bwhat|\?", message, re.IGNORECASE):
            found.append("it is not a question")
    shared = any("shared equally by everybody" in fact for fact in draft.facts)
    if shared and not re.search(
        r"\b(all|every(one|body)|we|us|our|together|each)\b", message, re.I
    ):
        found.append("it does not say that everybody shares")
    if re.search(r"typing mistake|spelling mistake|not mentioned|in the group", message, re.I):
        found.append("it talks about the instructions")
    if not message.strip():
        found.append("the message is empty")
    return found


def write_message(draft: Draft, persona: str, angle: str, model: Model) -> str:
    facts = "\n".join(f"- {fact}" for fact in draft.facts)
    output = model.complete(
        [
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": f"Facts:\n{facts}\nStyle: {PERSONAS[persona]}\nHint: {angle}",
            },
        ],
        schema=SCHEMA,
        max_tokens=150,
    )
    try:
        return json.loads(output)["message"].strip()
    except (json.JSONDecodeError, KeyError):
        return ""


def generate(skill: str, count: int, seed: int, model: Model, start: int = 1):
    """Yield (case, None) or (None, reason) until `count` cases were made."""
    rng = random.Random(f"{skill}-{seed}")
    makers, personas = SCENARIOS[skill], list(PERSONAS)
    made = tried = 0
    seen = set()
    while made < count and tried < 5 * count:
        maker = makers[tried % len(makers)]
        persona = personas[(tried // len(makers) + tried) % len(personas)]
        tried += 1
        draft = maker(rng)
        message = write_message(
            draft, persona, rng.choice(QUESTION_ANGLES if draft.debt else ANGLES), model
        )
        wrong = problems(message, draft)
        if message in seen:
            wrong.append("the same message exists already")
        if wrong:
            yield None, f"{message!r}: {', '.join(wrong)}"
            continue
        seen.add(message)
        yield (
            Case(
                id=f"{skill[:3]}-s{start + made:03d}",
                skill=skill,
                scenario=draft.scenario,
                turns=[message],
                expect=draft.expect,
                me=ME,
                people=draft.people,
                expenses=draft.expenses,
                persona=persona,
                source="synthetic",
            ),
            None,
        )
        made += 1
