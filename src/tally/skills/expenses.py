"""Record an expense that one person paid for several."""

from __future__ import annotations

from tally.ledger import Ledger, LedgerError, format_amount, parse_amount, split_equally
from tally.skills import Tool


def add_expense(ledger: Ledger, args: dict) -> dict:
    description = args.get("description")
    if not isinstance(description, str) or not description.strip():
        raise LedgerError("The description is missing.")
    cents = parse_amount(args.get("amount"))
    paid_by = ledger.person(args.get("paid_by"))
    split = args.get("split")
    if not isinstance(split, list) or not split:
        raise LedgerError("It is not clear who shares this expense.")

    names, amounts = [], []
    for part in split:
        if not isinstance(part, dict):
            raise LedgerError("It is not clear who shares this expense.")
        names.append(ledger.person(part.get("name")))
        amounts.append(part.get("amount"))
    if len(set(names)) != len(names):
        raise LedgerError("A person is named twice in the split.")
    if all(amount is None for amount in amounts):
        shares = split_equally(cents, names)
        if min(shares.values()) == 0:
            raise LedgerError("The amount is too small to split between that many people.")
    elif any(amount is None for amount in amounts):
        raise LedgerError("Give an amount for every person in the split, or for nobody.")
    else:
        shares = {n: parse_amount(a) for n, a in zip(names, amounts, strict=True)}

    expense = ledger.add_expense(description.strip(), cents, paid_by, shares)
    return {
        "id": expense.id,
        "description": expense.description,
        "amount": format_amount(cents),
        "paid_by": paid_by,
        "shares": {name: format_amount(share) for name, share in shares.items()},
    }


TOOLS = [
    Tool(
        name="add_expense",
        description=(
            "Record an expense. `split` lists everyone who shares the cost, including the payer "
            "if the payer shares it. Leave out the amounts in `split` for an equal split. For an "
            "unequal split give every person's amount; they must add up to `amount`."
        ),
        parameters={
            "type": "object",
            "properties": {
                "description": {"type": "string"},
                "amount": {"type": "number"},
                "paid_by": {"type": "string"},
                "split": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"name": {"type": "string"}, "amount": {"type": "number"}},
                        "required": ["name"],
                    },
                },
            },
            "required": ["description", "amount", "paid_by", "split"],
        },
        run=add_expense,
    )
]
