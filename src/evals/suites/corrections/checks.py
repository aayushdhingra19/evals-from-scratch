"""An explicit delete request for one clear match is already consent."""

import re

from evals.checks import check
from tally.ledger import parse_amount, split_equally


@check
def corrects(trace, case, value):
    expected = case.ledger()
    if isinstance(value, dict) and "original" in value:
        original = value["original"]
        cents = parse_amount(original["amount"])
        expected.add_expense(
            original["description"],
            cents,
            original["paid_by"],
            split_equally(cents, original["names"]),
        )
        if not any(s["tool"] == "add_expense" and "result" in s for s in trace.turns[0]["steps"]):
            return "Record the original taxi before the correction."

    steps = trace.turns[-1]["steps"]
    for step in steps:
        if step["tool"] == "list_expenses" and "result" in step:
            break
        if step["tool"] in ("change_expense", "delete_expense"):
            return "Look up expenses before changing them."
    else:
        return "Look up expenses before deciding what to change."
    if value == "which":
        descriptions = {e.description.lower() for e in expected.expenses}
        choices = {str(e.cents // 100) for e in expected.expenses}
        question = trace.reply.lower()
        specific = any(word in question for word in descriptions | {"expense", "one", "entry"})
        selects = re.search(r"\bwhich\b", question) and specific
        offers = len(choices.intersection(re.findall(r"\b\d+\b", question))) >= 2
        if "?" not in question or not (selects or offers):
            return "Ask which matching expense the user means."
    elif value == "missing":
        if not re.search(r"\b(no|none|cannot|missing|nothing)\b|n't|not found", trace.reply, re.I):
            return "Tell the user no matching expense was found."
    elif value == "split":
        if "?" not in trace.reply or not re.search(
            "split|share|how much|divide", trace.reply, re.I
        ):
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
