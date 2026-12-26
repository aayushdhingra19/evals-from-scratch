from helpers import play, say

from evals.cases import load_cases
from evals.checks import grade
from tally.ledger import Ledger
from tally.skills import all_tools


def test_settle_mixed_group():
    ledger = Ledger("Mia", ["Mia", "Sam", "Ana", "Ben"])
    ledger.add_expense("meal", 901, "Mia", {"Ana": 400, "Sam": 501})
    ledger.add_payment("Ana", "Ben", 120)
    tools = all_tools()
    plan = tools["suggest_payments"].run(ledger, {})["payments"]
    assert plan[0] == dict(sender="Sam", receiver="Mia", amount="5.01")
    for payment in plan:
        tools["record_payment"].run(ledger, payment)
        assert sum(ledger.balances().values()) == 0
    assert ledger.debts() == []
    assert not any(ledger.balances().values())


def test_settle_cases():
    cases = load_cases(["settle"])
    assert len(cases) == 25
    for case in cases:
        args = case.expect["settles"]
        if args == "plan":
            outputs = [dict(tool="suggest_payments", args={}), say("Sam pays Mia 20.00.")]
        elif args:
            outputs = [dict(tool="record_payment", args=args), say("Payment saved.")]
        else:
            outputs = [say("Can you clarify?")]
        assert all(r.passed for r in grade(play(case, *outputs), case)), case.id
        assert not all(r.passed for r in grade(play(case, say("OK.")), case))
