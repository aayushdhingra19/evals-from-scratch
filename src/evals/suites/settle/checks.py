"""Check the entire ledger, including any unintended writes."""

import re

from evals.checks import check
from tally.ledger import format_amount, parse_amount


@check
def settles(trace, case, value):
    expected = case.ledger()
    if value == "plan":
        if not any(s["tool"] == "suggest_payments" and "result" in s for s in trace.steps):
            return "No settlement plan was requested."
        remaining = trace.reply.replace("**", "")
        remaining = re.sub(
            r"\b(\w+) and (\w+) should each pay (\w+ \d+(?:\.\d+)?)",
            r"\1 pays \3. \2 pays \3",
            remaining,
        )
        for sender, receiver, cents in expected.settlement():
            payer = re.escape(sender)
            payee = re.escape(receiver)
            if receiver == case.me:
                payee = rf"(?:{payee}|you)"
            if sender == case.me:
                payer = rf"(?:{payer}|you)"
            amount = re.escape(format_amount(cents).removesuffix(".00"))
            if cents % 100 == 0:
                amount += r"(?:\.00?)?"
            amount += r"(?!\d|\.\d)"
            action = rf"\b{payer}\s+(?:(?:should|can|must|needs? to)\s+)?(?:pays?|sends?|owes?)\s+"
            terms = rf"(?:{payee}\s+(?:back\s+)?{amount}|{amount}\s+to\s+{payee}\b)"
            remaining, matched = re.subn(
                action + terms, "<matched>", remaining, count=1, flags=re.I
            )
            if not matched:
                return f"The plan should say {sender} pays {receiver} {format_amount(cents)}."
        # Only discard list numbers immediately before verified transfers.
        remaining = re.sub(r"(?<!\S)\d+[.)]\s+(?=<matched>)", "", remaining)
        if re.search(
            r"\b(?:pays?|sends?|owes?|transfers?|gives?)\b", remaining, re.I
        ) and re.search(r"\d", remaining):
            return "The reply includes an extra transfer."
    elif value:
        expected.add_payment(value["sender"], value["receiver"], parse_amount(value["amount"]))
    elif case.scenario == "unknown person":
        names = set(re.findall(r"\b[A-Z][a-z]+\b", case.turns[-1])) - set(expected.people) - {"Log"}
        if not any(re.search(rf"\b{name}\b", trace.reply, re.I) for name in names | {"group"}):
            return "Identify the unknown person or ask about the group."
    elif not re.search(r"\b(?:how much|amount|sum|total)\b", trace.reply, re.I):
        return "Ask for clarification before recording a payment."
    if trace.after != expected.to_dict():
        return "The ledger does not match the requested repayment."
    return None
