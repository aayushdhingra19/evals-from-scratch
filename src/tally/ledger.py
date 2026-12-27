"""Who paid for what, and who owes whom. Amounts are whole cents, never floats."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation

MAX_CENTS = 100_000_000_00


class LedgerError(ValueError):
    """A request the ledger refuses. The message is written for the assistant to pass on."""


def parse_amount(value: object) -> int:
    """Turn 12, 12.5, "12.50" or "1,250.00" into cents. Refuse what is not a positive amount."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        raise LedgerError("The amount is missing or not a number.")
    text = str(value).strip()
    if "," in text:
        # 1,250 and 1,00,000 are clear, but 12,50 is not 1250
        if not re.fullmatch(r"\d{1,3}(,\d{2,3})*,\d{3}(\.\d+)?", text):
            raise LedgerError(f"{value!r} is not clear. Write amounts like 12.50 or 1,250.00.")
        text = text.replace(",", "")
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise LedgerError(f"{value!r} is not an amount.") from None
    if not amount.is_finite():
        raise LedgerError(f"{value!r} is not an amount.")
    if amount <= 0:
        raise LedgerError("The amount must be more than zero.")
    if amount > MAX_CENTS // 100:
        raise LedgerError("The amount is too large.")
    rounded = amount.quantize(Decimal("0.01"))
    if amount != rounded:
        raise LedgerError("Amounts can have at most two decimals.")
    return int(rounded * 100)


def format_amount(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def split_equally(cents: int, names: list[str]) -> dict[str, int]:
    """Equal shares that add up exactly. Leftover cents go to the first names."""
    base, extra = divmod(cents, len(names))
    return {name: base + (1 if i < extra else 0) for i, name in enumerate(names)}


@dataclass
class Expense:
    id: str
    description: str
    cents: int
    paid_by: str
    shares: dict[str, int]


@dataclass
class Ledger:
    me: str
    people: list[str]
    expenses: list[Expense] = field(default_factory=list)
    next_number: int = 1

    def __post_init__(self) -> None:
        lowered = [name.strip().lower() for name in self.people]
        if "" in lowered or len(set(lowered)) != len(lowered):
            raise LedgerError("Every person needs a different, non-empty name.")
        if self.me not in self.people:
            raise LedgerError(f"{self.me} is not in the group.")

    def new_id(self, prefix: str) -> str:
        """An internal id. It looks random, but the same ledger always produces the same ids."""
        digest = hashlib.sha256(f"{prefix}-{self.next_number}".encode()).hexdigest()
        self.next_number += 1
        return f"{prefix}_{digest[:8]}"

    def person(self, name: object) -> str:
        """The person as spelled in the ledger. "me" and "I" mean the user."""
        if not isinstance(name, str) or not name.strip():
            raise LedgerError("A name is missing.")
        wanted = name.strip().lower()
        for person in self.people:
            if person.lower() == wanted:
                return person
        if wanted in {"me", "i", "myself"}:
            return self.me
        raise LedgerError(
            f"There is nobody called {name.strip()} in this group. "
            f"The group is {', '.join(self.people)}."
        )

    def add_expense(
        self, description: str, cents: int, paid_by: str, shares: dict[str, int]
    ) -> Expense:
        if sum(shares.values()) != cents:
            raise LedgerError(
                f"The shares add up to {format_amount(sum(shares.values()))}, "
                f"but the expense is {format_amount(cents)}."
            )
        expense = Expense(self.new_id("exp"), description, cents, paid_by, shares)
        self.expenses.append(expense)
        return expense

    def balances(self) -> dict[str, int]:
        """What each person is owed (positive) or owes (negative) in total."""
        net = dict.fromkeys(self.people, 0)
        for expense in self.expenses:
            net[expense.paid_by] += expense.cents
            for name, share in expense.shares.items():
                net[name] -= share
        return net

    def debts(self) -> list[tuple[str, str, int]]:
        """(debtor, creditor, cents) for every pair, after setting mutual debts off."""
        owed: dict[tuple[str, str], int] = {}
        for expense in self.expenses:
            for name, share in expense.shares.items():
                if name != expense.paid_by:
                    key = (name, expense.paid_by)
                    owed[key] = owed.get(key, 0) + share
        result = []
        for i, first in enumerate(self.people):
            for second in self.people[i + 1 :]:
                difference = owed.get((first, second), 0) - owed.get((second, first), 0)
                if difference > 0:
                    result.append((first, second, difference))
                elif difference < 0:
                    result.append((second, first, -difference))
        return result

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Ledger:
        rest = {key: value for key, value in data.items() if key != "expenses"}
        return cls(**rest, expenses=[Expense(**e) for e in data.get("expenses", [])])
