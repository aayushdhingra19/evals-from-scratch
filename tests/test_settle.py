from helpers import make_case, play, say

from evals.cases import load_cases
from evals.checks import grade
from tally.ledger import Ledger, format_amount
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
        outputs = perfect_settlement(case)
        assert all(r.passed for r in grade(play(case, *outputs), case)), case.id
        assert not all(r.passed for r in grade(play(case, say("OK.")), case))


def test_plan_checks_direction_and_amount():
    case = next(c for c in load_cases(["settle"]) if c.scenario == "plan")
    for reply, ok in [
        ("Sam should pay 20 to you.", True),
        ("You should pay Sam 20.", False),
        ("Sam pays you 20.01.", False),
        ("Sam should pay you 20. Mia pays Sam 20. That settles everything.", False),
        ("Sam gets 20 from Mia.", False),
        ("Sam pays Mia 20. Mia pays Sam 20.", False),
    ]:
        trace = play(case, dict(tool="suggest_payments", args={}), say(reply))
        assert all(r.passed for r in grade(trace, case)) is ok


def perfect_settlement(case):
    args = case.expect["settles"]
    if args == "plan":
        plan = case.ledger().settlement()
        text = " ".join(f"{a} pays {b} {format_amount(c)}." for a, b, c in plan)
        outputs = [dict(tool="suggest_payments", args={}), say(text)]
    elif args:
        outputs = [dict(tool="record_payment", args=args), say("Payment saved.")]
    else:
        outputs = [
            say("Who is in the group?" if case.scenario == "unknown person" else "How much?")
        ]
    return outputs


def test_natural_settlement_replies():
    cases = {c.id: c for c in load_cases(["settle"])}
    for number, reply in [
        (15, "There is nobody called Joe in this group."),
        (18, "Please tell me how much Sam paid you."),
        (22, "Sam should pay you 20. That settles everything."),
        (24, "Mia should pay Ana 20. Sam should pay Ana 20."),
        (22, "Sam needs to pay you 20"),
        (22, "**Sam** should pay you back 20"),
        (24, "You and Sam should each pay Ana 20"),
        (25, "Here is who should pay whom: 1. Sam pays Mia 10.75 2. Ana pays Mia 9.25"),
    ]:
        case = cases[f"settle-{number}"]
        trace = play(case, *perfect_settlement(case)[:-1], say(reply))
        assert all(r.passed for r in grade(trace, case)), reply
    case = cases["settle-15"]
    assert not all(r.passed for r in grade(play(case, say("Hi?")), case))


def test_plan_from_balances_still_requires_all_transfers():
    for payer, people, reply, ok in [
        ("Mia", ["Mia", "Sam"], "Sam owes you 13.00.", True),
        ("Ana", ["Mia", "Sam", "Ana"], "Mia owes Ana 13.00, and Sam owes Ana 13.00.", True),
        ("Ana", ["Mia", "Sam", "Ana"], "Mia owes Ana 13.00.", False),
        ("Mia", ["Mia", "Sam"], "You owe Sam 13.00.", False),
    ]:
        case = make_case(
            skill="settle",
            scenario="plan",
            turns=["How do we settle?"],
            expect={"settles": "plan"},
            expenses=[
                dict(
                    description="meal",
                    paid_by=payer,
                    amount=13 * len(people),
                    split=[dict(name=n) for n in people],
                )
            ],
        )
        trace = play(case, dict(tool="get_balances", args={}), say(reply))
        assert all(result.passed for result in grade(trace, case)) is ok
