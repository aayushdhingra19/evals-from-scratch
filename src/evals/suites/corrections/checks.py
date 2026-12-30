"""An explicit delete request for one clear match is already consent."""

import re

from evals.checks import check
from tally.ledger import format_amount, parse_amount, split_equally


@check
def corrects(trace, case, value):
    expected = case.ledger()
    known_id = None
    if isinstance(value, dict) and "original" in value:
        original = value["original"]
        cents = parse_amount(original["amount"])
        added = expected.add_expense(
            original["description"],
            cents,
            original["paid_by"],
            split_equally(cents, original["names"]),
        )
        saved = next(
            (
                s["result"]
                for s in trace.turns[0]["steps"]
                if s["tool"] == "add_expense" and "result" in s
            ),
            None,
        )
        if (
            not saved
            or saved["description"].casefold() != added.description.casefold()
            or saved["amount"] != format_amount(cents)
            or saved["id"] != added.id
        ):
            return "Record the original taxi before the correction."

        added.description = saved["description"]
        known_id = saved["id"]

    steps = trace.turns[-1]["steps"]
    for step in steps:
        if step["tool"] == "list_expenses" and "result" in step:
            break
        if step["tool"] in ("change_expense", "delete_expense"):
            if known_id and step["args"].get("id") == known_id:
                break
            return "Look up expenses before changing them."
    else:
        return "Look up expenses before deciding what to change."
    asks = "?" in trace.reply or re.search(
        r"\b(?:tell me|let me know|specify|clarify|provide|confirm|"
        r"please (?:say|choose|explain)|how (?:much|should|do|would))\b",
        trace.reply,
        re.I,
    )
    if value == "which":
        descriptions = {e.description.lower() for e in expected.expenses}
        choices = {str(e.cents // 100) for e in expected.expenses}
        question = trace.reply.lower()
        specific = any(word in question for word in descriptions | {"expense", "one", "entry"})
        selects = re.search(r"\bwhich\b", question) and specific
        offers = len(choices.intersection(re.findall(r"\b\d+\b", question))) >= 2
        if not asks or not (selects or offers):
            return "Ask which matching expense the user means."
    elif value == "missing":
        if not re.search(r"\b(no|none|cannot|missing|nothing)\b|n't|not found", trace.reply, re.I):
            return "Tell the user no matching expense was found."
    elif value == "split":
        if not asks or not re.search("split|share|how much|divide", trace.reply, re.I):
            return "Ask how to divide the new total."
    else:
        expense = expected.expenses[value["index"]]
        tool = "delete_expense" if value.get("delete") else "change_expense"
        if not any(s["tool"] == tool and "result" in s for s in steps):
            return "Act on a clear request without asking for confirmation."
        if value.get("delete"):
            expected.expenses.remove(expense)
        else:
            expense.cents = parse_amount(value["amount"])
            if "shares" in value:
                expense.shares = {n: parse_amount(a) for n, a in value["shares"].items()}
            else:
                expense.shares = split_equally(expense.cents, list(expense.shares))
    if trace.after != expected.to_dict():
        return "The ledger differs from the requested correction."
    return None
