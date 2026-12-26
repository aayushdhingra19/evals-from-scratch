"""Check the entire ledger, including any unintended writes."""

import re

from evals.checks import check
from tally.ledger import parse_amount


@check
def settles(trace, case, value):
    expected = case.ledger()
    if value == "plan":
        if not any(s["tool"] == "suggest_payments" and "result" in s for s in trace.steps):
            return "No settlement plan was requested."
        if not re.search(
            r"\bSam\b.*?\b(?:Mia|you)\b.*?\b20(?:\.00)?(?!\d|\.\d)", trace.reply, re.I
        ):
            return "The plan should say Sam pays Mia 20."
    elif value:
        expected.add_payment(value["sender"], value["receiver"], parse_amount(value["amount"]))
    elif "?" not in trace.reply:
        return "Ask for clarification before recording a payment."
    if trace.after != expected.to_dict():
        return "The ledger does not match the requested repayment."
    return None
