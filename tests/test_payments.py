import pytest

from tally.ledger import Ledger, LedgerError


def test_payments_on_old_ledger():
    ledger = Ledger.from_dict({"me": "Mia", "people": ["Mia", "Sam"]})
    ledger.add_expense("taxi", 501, "Mia", {"Sam": 501})
    for cents, debts in [(500, [("Sam", "Mia", 1)]), (1, []), (100, [("Mia", "Sam", 100)])]:
        ledger.add_payment("Sam", "me", cents)
        assert ledger.debts() == debts
        assert sum(ledger.balances().values()) == 0
        assert Ledger.from_dict(ledger.to_dict()) == ledger
    assert ledger.balances() == {"Mia": -100, "Sam": 100}


def test_invalid_payment_changes_nothing():
    ledger = Ledger("Mia", ["Mia", "Sam"])
    before = ledger.to_dict()
    for args in [("Mia", "me", 1), ("Sam", "Jim", 1), ("Sam", "Mia", 0), ("Sam", "Mia", True)]:
        with pytest.raises(LedgerError):
            ledger.add_payment(*args)
        assert ledger.to_dict() == before


def test_settled_chain_stays_settled():
    ledger = Ledger("A", list("ABCDE"))
    ledger.add_expense("ride", 100, "B", {"A": 100})
    ledger.add_expense("meal", 100, "C", {"B": 100})
    ledger.add_payment("A", "C", 100)
    ledger.add_expense("tea", 50, "D", {"E": 50})
    assert ledger.debts() == [("E", "D", 50)]


def test_unrelated_payment_preserves_pairwise_debts():
    ledger = Ledger("A", list("ABCDE"))
    ledger.add_expense("ride", 100, "B", {"A": 100})
    ledger.add_expense("meal", 100, "C", {"B": 100})
    ledger.add_payment("D", "E", 1)
    assert ledger.debts() == [("A", "B", 100), ("B", "C", 100), ("E", "D", 1)]


def test_large_plan_can_be_recorded():
    from tally.ledger import MAX_CENTS, format_amount, parse_amount

    ledger = Ledger("A", ["A", "B"])
    for _ in range(2):
        ledger.add_expense("large", MAX_CENTS, "A", {"B": MAX_CENTS})
    for a, b, n in ledger.settlement():
        ledger.add_payment(a, b, parse_amount(format_amount(n)))
    assert not ledger.debts()


def test_unrelated_payment_leaves_other_groups_cycles_alone():
    ledger = Ledger("A", list("ABCDE"))
    for a, b in [("A", "B"), ("B", "C"), ("C", "A")]:
        ledger.add_expense("meal", 100, b, {a: 100})
    before = ledger.debts()
    ledger.add_payment("D", "E", 1)
    assert ledger.debts() == before + [("E", "D", 1)]
