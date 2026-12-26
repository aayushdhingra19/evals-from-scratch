"""An explicit delete request for one clear match is already consent."""

import re

from evals.checks import check
from tally.ledger import parse_amount, split_equally


@check
def corrects(trace, case, value):
    expected = case.ledger()
    if len(case.turns) == 2:
        expected.add_expense("taxi", 5400, "Mia", {"Mia": 2700, "Sam": 2700})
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
        if "?" not in trace.reply or not re.search(r"which|what|54|20", trace.reply, re.I):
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
