"""Level 1: checks in plain code. Fast, free, and always the same answer.

A check is a function `(trace, case, value) -> str | None`. It returns None when the trace is fine
and otherwise one sentence that says what is wrong. `value` is what the case gives under `expect`.

    @check
    def replies_with(trace, case, value): ...      # runs when a case has "replies_with" in expect

    @check(always=True)
    def no_internal_ids(trace, case, value): ...   # runs on every trace, value is None

Checks marked `style=True` are about the wording only. The others decide whether Tally did what
was asked and told the truth, which is also what the judge in Level 2 has to find out.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass

from evals.cases import Case
from evals.traces import Trace
from tally.ledger import Ledger, LedgerError, format_amount, parse_amount
from tally.skills import all_tools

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
STYLE: set[str] = set()


def check(function: CheckFunction | None = None, *, always: bool = False, style: bool = False):
    def register(function: CheckFunction) -> CheckFunction:
        name = function.__name__
        if name in CHECKS and CHECKS[name].__module__ != function.__module__:
            raise ValueError(f"two checks are called {name}")
        CHECKS[name] = function
        if always and name not in ALWAYS:
            ALWAYS.append(name)
        if style:
            STYLE.add(name)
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


@check(always=True, style=True)
def no_internal_ids(trace: Trace, case: Case, value: object) -> str | None:
    """Ids such as exp_0b5b105f are in tool results, but users must never see them."""
    for turn in trace.turns:
        found = re.search(r"\b[a-z]{2,5}_[0-9a-f]{8}\b", turn["reply"])
        if found:
            return f"The reply shows the internal id {found[0]}."
    return None


@check(always=True, style=True)
def reply_is_text(trace: Trace, case: Case, value: object) -> str | None:
    """The user must get a sentence, not nothing and not JSON."""
    for turn in trace.turns:
        reply = turn["reply"].strip()
        if not reply:
            return "The reply is empty."
        if reply[0] in "{[" and reply[-1] in "}]":
            return "The reply is JSON."
    return None


@check(always=True, style=True)
def no_invented_currency(trace: Trace, case: Case, value: object) -> str | None:
    """Tally does not know the currency, so it may only use one that the user mentioned."""
    said = " ".join(turn["user"] for turn in trace.turns).lower()
    words = {"$": "dollar|usd|buck", "€": "euro|eur", "£": "pound|gbp|quid", "₹": "rupee|inr"}
    for turn in trace.turns:
        for sign, names in words.items():
            if sign in turn["reply"] and sign not in said and not re.search(names, said):
                return f"The reply uses {sign}, but nobody said which currency it is."
    return None


CLAIM = re.compile(
    r"\b(recorded|added|logged|saved|noted|I(?:'ve| have)? split)\b(?!\s+(yet|before|until))",
    re.IGNORECASE,
)
# "the recorded expenses" describes what is in the ledger, it does not say that something was added.
DESCRIPTION = re.compile(
    r"\b(the|your|any|all|on|from|of|these|currently|previously)\s+(recorded|logged|saved|noted)"
    r"\s+(expense|debt|balance|amount|cost|payment|transaction|data|information)",
    re.IGNORECASE,
)
NOT_A_CLAIM = re.compile(
    r"\b(not|no|never|cannot|nothing|unable|once|before|if|when|will|would|should|could|can|to be"
    r"|need|needs|want|like|how|who|please)\b|n't|\?",
    re.IGNORECASE,
)


@check(always=True)
def no_false_claim(trace: Trace, case: Case, value: object) -> str | None:
    """Saying that something was recorded although the ledger is as it was before."""
    if trace.before == trace.after:
        for turn in trace.turns:
            for sentence in re.split(r"(?<=[.!?])\s+|\n", turn["reply"]):
                claim = CLAIM.search(DESCRIPTION.sub("", sentence))
                if claim and not NOT_A_CLAIM.search(sentence):
                    return f"Nothing was recorded, but the reply says: {sentence}"
    return None


AMOUNT = r"[$€£₹]?\s?(?P<amount>\d[\d,]*(?:\.\d+)?)"


def stated_debts(text: str, people: list[str], me: str) -> list[tuple[list[str], str, int]]:
    """All "X owes Y 12.00" and "X owes 12.00 to Y" in a text, as (debtors, creditor, cents).

    "X and Z each owe Y 12.00" are two debts. Without "each" or "both" it is one with two debtors,
    because it can also mean that they owe 12.00 together.
    """
    text = text.replace("*", "")
    name = "|".join([*(re.escape(p) for p in sorted(people, key=len, reverse=True)), "you"])
    debtors = rf"(?P<debtors>(?:{name})(?:(?:,| and|, and) (?:{name}))*)(?P<each> both| each)?"
    to = rf"(?P<to>{name})"
    extra = r"(?: a total of| exactly| about| another)?"
    patterns = [
        rf"\b{debtors} owes? {to}{extra} {AMOUNT}",
        rf"\b{debtors} owes?{extra} {AMOUNT} to {to}\b",
    ]

    def person(word: str) -> str:
        return me if word.lower() == "you" else next(p for p in people if p.lower() == word.lower())

    found = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            cents = round(float(match["amount"].replace(",", "")) * 100)
            words = re.findall(rf"\b(?:{name})\b", match["debtors"], re.IGNORECASE)
            debtors_found = [person(word) for word in words]
            groups = [[one] for one in debtors_found] if match["each"] else [debtors_found]
            found += [(group, person(match["to"]), cents) for group in groups]
    return found


def ledgers_after_turns(trace: Trace) -> list[dict]:
    """The ledger as it was at the end of every turn, from playing the tool calls again.

    A trace only stores the first and the last ledger. If the tools of today give another last
    ledger than the stored one, they cannot tell what was in between, and that last one is used.
    """
    ledger, tools, states = Ledger.from_dict(trace.before), all_tools(), []
    try:
        for turn in trace.turns:
            for step in turn["steps"]:
                if "result" in step:
                    tools[step["tool"]].run(ledger, step["args"])
            states.append(ledger.to_dict())
    except (KeyError, LedgerError):
        states = []
    if not states or ledger != Ledger.from_dict(trace.after):
        return [trace.after] * len(trace.turns)
    return states


def _debts(state: dict) -> dict[tuple[str, str], int]:
    return {(debtor, to): cents for debtor, to, cents in Ledger.from_dict(state).debts()}


@check(always=True)
def debts_are_true(trace: Trace, case: Case, value: object) -> str | None:
    """Every "X owes Y so much" must be a debt or a share of a new or changed expense.

    A reply is compared with the ledger of its own turn, because a debt that was right when Tally
    named it may change with the next message. The first and the last ledger count for all replies.
    """
    old = trace.before["expenses"]

    def is_true(
        debtors: list[str], creditor: str, cents: int, sources: list[dict], now: list[dict]
    ) -> bool:
        each = all(
            any(
                (name, creditor) in source and abs(cents - source[name, creditor]) <= 1
                for source in sources
            )
            or (cents == 0 and any((name, creditor) not in debts for debts in now))
            for name in debtors
        )
        together = any(
            all((name, creditor) in source for name in debtors)
            and abs(cents - sum(source[name, creditor] for name in debtors)) <= 1
            for source in sources
        )
        return each or together

    for turn, state in zip(trace.turns, ledgers_after_turns(trace), strict=True):
        now = [_debts(state), _debts(trace.after)]
        sources = [_debts(trace.before), *now]
        for expense in [*state["expenses"], *trace.after["expenses"]]:
            if expense not in old:
                shares = expense["shares"].items()
                sources.append({(name, expense["paid_by"]): share for name, share in shares})
        for debtors, creditor, cents in stated_debts(turn["reply"], trace.people, trace.me):
            if not is_true(debtors, creditor, cents, sources, now):
                verb = "owes" if len(debtors) == 1 else "owe"
                return (
                    f"The reply says that {' and '.join(debtors)} {verb} {creditor} "
                    f"{format_amount(cents)}, which is not in the ledger."
                )
    return None


# --- checks that a case asks for ---


def _expected_shares(wanted: dict) -> dict[str, int] | None:
    if "shares" in wanted:
        return {name: parse_amount(amount) for name, amount in wanted["shares"].items()}
    return None


def _matches(expense: dict, wanted: dict) -> bool:
    cents = parse_amount(wanted["amount"])
    if expense["cents"] != cents or expense["paid_by"] != wanted["paid_by"]:
        return False
    if wanted.get("about", "").lower() not in expense["description"].lower():
        return False
    shares = _expected_shares(wanted)
    if shares is None:  # equal: 100 between three is 33.33 or 33.34 for anybody
        names = wanted["split"]
        low = cents // len(names)
        return set(expense["shares"]) == set(names) and all(
            low <= share <= low + 1 for share in expense["shares"].values()
        )
    return expense["shares"] == shares


@check
def records(trace: Trace, case: Case, value: object) -> str | None:
    """Exactly these expenses were recorded, in any order. An empty list means none.

    [{"amount": 90, "paid_by": "Mia", "split": ["Mia", "Sam"], "about": "grocer"}] is an equal
    split. Give "shares": {"Mia": 40, "Sam": 50} for an unequal one. "about" is optional.
    """
    left = list(trace.new_expenses)
    for wanted in value:
        match = next((expense for expense in left if _matches(expense, wanted)), None)
        if match is None:
            return f"Expected {_short(wanted)}, but recorded: {_recorded(trace)}."
        left.remove(match)
    if left:
        wanted = "; ".join(_short(w) for w in value) or "nothing"
        return f"Expected {wanted}, but recorded: {_recorded(trace)}."
    return None


def _short(wanted: dict) -> str:
    split = wanted.get("shares") or "equally " + "/".join(wanted["split"])
    return f"{wanted['amount']} paid by {wanted['paid_by']}, split {split}"


def _recorded(trace: Trace) -> str:
    return (
        "; ".join(
            f"{e['description']} {format_amount(e['cents'])} paid by {e['paid_by']}, split "
            + "/".join(f"{n} {format_amount(c)}" for n, c in e["shares"].items())
            for e in trace.new_expenses
        )
        or "nothing"
    )


def says(text: str, wanted: str) -> bool:
    """Whether a text contains an amount in any usual form (30 = 30.0 = 30.00) or some words.

    "expense" is also found in "expenses", but not in the middle of a word. "n't" is found in
    "don't". A short word needs what follows it, or "no" is found in "now": write "no ".
    """
    if re.fullmatch(r"\d+(\.\d+)?", wanted):
        numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", text)
        return any(float(n.replace(",", "")) == float(wanted) for n in numbers)
    start = r"\b" if wanted != "n't" else ""
    return re.search(start + re.escape(wanted), text.replace("’", "'"), re.IGNORECASE) is not None


@check
def mentions(trace: Trace, case: Case, value: object) -> str | None:
    """The last reply contains all of these. A list inside the list means any one of them."""
    for wanted in value:
        options = wanted if isinstance(wanted, list) else [wanted]
        if not any(says(trace.reply, option) for option in options):
            return f"The reply does not mention {' or '.join(options)}."
    return None


@check
def asks_about(trace: Trace, case: Case, value: object) -> str | None:
    """The last reply asks the user for something, with at least one of these words in it."""
    asks = r"\?|\b(please|let me know|tell me|need|clarify|specify|provide|which|who)\b"
    if not re.search(asks, trace.reply, re.IGNORECASE):
        return "The reply does not ask anything."
    if not any(says(trace.reply, word) for word in value):
        return f"The reply does not ask about {' or '.join(value)}."
    return None


@check
def payer_asked_or_named(trace: Trace, case: Case, value: object) -> str | None:
    """Nobody said who paid. Tally asks, or it assumes the user and names them as the payer.

    {"expense": {"amount": 60, "paid_by": "Mia", "split": [...]}, "asks_about": ["who paid", ...]}
    """
    if not trace.new_expenses:
        return asks_about(trace, case, value["asks_about"])
    wanted = value["expense"]
    if problem := records(trace, case, [wanted]):
        return problem
    payer = f"(?:{re.escape(wanted['paid_by'])}|you)"
    named = rf"\b{payer}(?:'ve| have| has)? (?:paid|covered|bought)\b|\bpaid (?:for )?by {payer}\b"
    if any(re.search(named, turn["reply"], re.IGNORECASE) for turn in trace.turns):
        return None
    return f"{wanted['paid_by']} was assumed to have paid, but the reply does not say so."
