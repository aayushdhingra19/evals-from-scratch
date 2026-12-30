"""Record repayments or suggest a way to settle the group."""

from tally.ledger import Ledger, format_amount, parse_amount
from tally.skills import Tool


def record_payment(ledger: Ledger, args: dict) -> dict:
    payment = ledger.add_payment(
        args.get("sender"), args.get("receiver"), parse_amount(args.get("amount"))
    )
    return dict(
        sender=payment.sender, receiver=payment.receiver, amount=format_amount(payment.cents)
    )


def suggest_payments(ledger: Ledger, args: dict) -> dict:
    return {
        "payments": [
            dict(sender=s, receiver=r, amount=format_amount(c)) for s, r, c in ledger.settlement()
        ]
    }


TOOLS = [
    Tool(
        "record_payment",
        "Record money already sent to repay someone. Ask for missing details.",
        {
            "type": "object",
            "properties": {
                "sender": {"type": "string"},
                "receiver": {"type": "string"},
                "amount": {"type": "number"},
            },
            "required": ["sender", "receiver", "amount"],
        },
        record_payment,
    ),
    Tool(
        "suggest_payments",
        "Suggest who should pay whom to settle up. Do not record these.",
        {"type": "object", "properties": {}},
        suggest_payments,
    ),
]
