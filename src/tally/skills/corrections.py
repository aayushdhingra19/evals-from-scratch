"""Look up and correct expenses. Only show descriptions, names and amounts to the user."""

from tally.ledger import Expense, Ledger, LedgerError, format_amount, parse_amount, split_equally
from tally.skills import Tool
from tally.skills.expenses import TOOLS as EXPENSE_TOOLS
from tally.skills.expenses import add_expense


def list_expenses(ledger: Ledger, args: dict) -> dict:
    return {
        "expenses": [
            {
                "id": e.id,
                "description": e.description,
                "paid_by": e.paid_by,
                "amount": format_amount(e.cents),
                "shares": {n: format_amount(c) for n, c in e.shares.items()},
            }
            for e in ledger.expenses
        ]
    }


def _find(ledger: Ledger, args: dict) -> Expense:
    for expense in ledger.expenses:
        if expense.id == args.get("id"):
            return expense
    raise LedgerError("No matching expense. Use list_expenses to check.")


def change_expense(ledger: Ledger, args: dict) -> dict:
    old = _find(ledger, args)
    changes = {k: v for k, v in args.items() if k != "id"}
    if not changes or changes.keys() - {"description", "paid_by", "amount", "split"}:
        raise LedgerError("Specify which expense details to change.")
    amount = changes.get("amount", format_amount(old.cents))
    if "split" in changes:
        split = changes["split"]
    elif parse_amount(amount) == old.cents:
        split = [{"name": n, "amount": format_amount(c)} for n, c in old.shares.items()]
    elif old.shares == split_equally(old.cents, list(old.shares)):
        split = [{"name": n} for n in old.shares]
    else:
        raise LedgerError("The original split was unequal. Ask how to split the new amount.")

    # Validate with the same rules as a new expense before touching the real ledger.
    scratch = Ledger(ledger.me, ledger.people)
    result = add_expense(
        scratch,
        dict(
            description=changes.get("description", old.description),
            paid_by=changes.get("paid_by", old.paid_by),
            amount=amount,
            split=split,
        ),
    )
    replacement = scratch.expenses[0]
    replacement.id = old.id
    ledger.expenses[ledger.expenses.index(old)] = replacement
    return {**result, "id": old.id}


def delete_expense(ledger: Ledger, args: dict) -> dict:
    expense = _find(ledger, args)
    ledger.expenses.remove(expense)
    return {"deleted": expense.description, "amount": format_amount(expense.cents)}


ID = {"id": {"type": "string"}}
TOOLS = [
    Tool(
        "delete_expense",
        "Delete one clear match by id from list_expenses. An explicit request "
        "is enough. Never guess between matches.",
        {"type": "object", "properties": ID, "required": ["id"]},
        delete_expense,
    ),
    Tool(
        "list_expenses",
        "List expenses before changing or deleting. Keep ids private. "
        "If several match, ask which one before acting.",
        {"type": "object", "properties": {}},
        list_expenses,
    ),
    Tool(
        "change_expense",
        "Use the id from list_expenses and only the fields to correct. "
        "When changing an unequal total ask for a new split unless given.",
        {
            "type": "object",
            "properties": {
                **ID,
                **next(tool for tool in EXPENSE_TOOLS if tool.name == "add_expense").parameters[
                    "properties"
                ],
            },
            "required": ["id"],
        },
        change_expense,
    ),
]
