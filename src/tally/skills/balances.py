"""Answer who owes whom."""

from __future__ import annotations

from tally.ledger import Ledger, format_amount
from tally.skills import Tool


def get_balances(ledger: Ledger, args: dict) -> dict:
    person = args.get("person")
    name = ledger.person(person) if person is not None else None
    debts = [
        {"from": debtor, "to": creditor, "amount": format_amount(cents)}
        for debtor, creditor, cents in ledger.debts()
        if name is None or name in (debtor, creditor)
    ]
    totals = {
        who: format_amount(cents)
        for who, cents in ledger.balances().items()
        if name is None or who == name
    }
    return {"debts": debts, "totals": totals}


TOOLS = [
    Tool(
        name="get_balances",
        description=(
            "Look up who owes whom. `debts` lists who owes how much to whom. `totals` is positive "
            "for a person who gets money back overall and negative for a person who owes. "
            "Give `person` to see only that person's debts."
        ),
        parameters={
            "type": "object",
            "properties": {"person": {"type": "string"}},
        },
        run=get_balances,
    )
]
