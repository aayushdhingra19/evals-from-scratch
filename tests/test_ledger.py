import pytest

from tally.ledger import Ledger, LedgerError, format_amount, parse_amount, split_equally
from tally.skills import all_tools
from tally.skills.balances import get_balances
from tally.skills.expenses import add_expense

GROUP = ["Mia", "Sam", "Ana"]


@pytest.fixture
def ledger():
    return Ledger("Mia", list(GROUP))


def expense(amount, split, paid_by="Mia"):
    parts = [{"name": s} if isinstance(s, str) else {"name": s[0], "amount": s[1]} for s in split]
    return {"description": "x", "amount": amount, "paid_by": paid_by, "split": parts}


@pytest.mark.parametrize(
    ("value", "cents"),
    [
        (12, 1200),
        (12.5, 1250),
        ("12.50", 1250),
        ("1,200", 120000),
        ("1,234,567.89", 123456789),
        ("1,00,000", 10000000),
        (0.1 + 0.2 - 0.3 + 1, 100),
    ],
)
def test_parse_amount(value, cents):
    if value == 0.1 + 0.2 - 0.3 + 1:
        value = round(value, 2)
    assert parse_amount(value) == cents


@pytest.mark.parametrize("value", [0, -5, "abc", None, True, "nan", "inf", 1.234, 1e20, [], ""])
def test_parse_amount_refuses(value):
    with pytest.raises(LedgerError):
        parse_amount(value)


@pytest.mark.parametrize(
    "value",
    ["12,50", "1,25", "1.250,50", "1,2345", ",5", "1e999999", "1e-999999", "0.01" + "0" * 30 + "1"],
)
def test_parse_amount_does_not_guess(value):
    """In many countries 12,50 is twelve and a half. Reading it as 1250 would be a bad surprise."""
    with pytest.raises(LedgerError):
        parse_amount(value)


def test_format_amount():
    assert [format_amount(c) for c in (0, 5, 1250, -5, -1250)] == [
        "0.00",
        "0.05",
        "12.50",
        "-0.05",
        "-12.50",
    ]


def test_equal_split_adds_up():
    assert split_equally(10000, GROUP) == {"Mia": 3334, "Sam": 3333, "Ana": 3333}
    for cents in range(3, 200):
        assert sum(split_equally(cents, GROUP).values()) == cents


def test_balances_and_debts(ledger):
    add_expense(ledger, expense(90, GROUP))
    add_expense(ledger, expense(24, ["Mia", "Ana"], paid_by="Ana"))
    assert ledger.balances() == {"Mia": 4800, "Sam": -3000, "Ana": -1800}
    assert ledger.debts() == [("Sam", "Mia", 3000), ("Ana", "Mia", 1800)]
    assert get_balances(ledger, {"person": "sam"}) == {
        "debts": [{"from": "Sam", "to": "Mia", "amount": "30.00"}],
        "totals": {"Sam": "-30.00"},
    }


def test_equal_mutual_debts_cancel(ledger):
    add_expense(ledger, expense(20, ["Mia", "Sam"]))
    add_expense(ledger, expense(20, ["Mia", "Sam"], paid_by="Sam"))
    assert ledger.debts() == []


def test_payer_need_not_share(ledger):
    add_expense(ledger, expense(10, ["Sam"]))
    assert ledger.debts() == [("Sam", "Mia", 1000)]


def test_unequal_split(ledger):
    add_expense(ledger, expense(100, [("Sam", 60), ("me", 40)]))
    assert ledger.expenses[0].shares == {"Sam": 6000, "Mia": 4000}


@pytest.mark.parametrize(
    "args",
    [
        expense(100, [("Sam", 60), ("Mia", 30)]),  # does not add up
        expense(100, [("Sam", 60), "Mia"]),  # half-given amounts
        expense(100, ["Sam", "sam"]),
        expense(100, ["Priya"]),
        expense(100, []),
        expense(0.02, GROUP),
        expense(100, GROUP, paid_by=""),
        {**expense(100, GROUP), "description": " "},
        {},
    ],
)
def test_refused_expenses_change_nothing(ledger, args):
    with pytest.raises(LedgerError):
        add_expense(ledger, args)
    assert ledger.expenses == []


def test_ledger_survives_saving(ledger):
    add_expense(ledger, expense(10, GROUP))
    copy = Ledger.from_dict(ledger.to_dict())
    assert copy == ledger
    add_expense(copy, expense(10, GROUP))
    assert copy.expenses[0].id != copy.expenses[1].id


@pytest.mark.parametrize("people", [["Mia", "mia"], ["Mia", ""], ["Sam"]])
def test_bad_groups(people):
    with pytest.raises(LedgerError):
        Ledger("Mia", people)


def test_someone_called_me_is_not_confused():
    ledger = Ledger("Mia", ["Mia", "I"])
    assert ledger.person("I") == "I"
    assert ledger.person("me") == "Mia"


def test_tools_are_found():
    tools = all_tools()
    assert {"add_expense", "get_balances"} <= set(tools)
    assert all(tool.parameters["type"] == "object" for tool in tools.values())
