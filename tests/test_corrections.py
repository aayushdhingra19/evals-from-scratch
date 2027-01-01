import pytest
from helpers import add, make_case, play, say

from evals.cases import load_cases
from evals.checks import grade
from tally.ledger import LedgerError
from tally.skills import all_tools


def test_unequal_change_requires_new_shares():
    ledger = make_case(expenses=[add(54, [("Mia", 34), ("Sam", 20)])["args"]]).ledger()
    tools = all_tools()
    expense = tools["list_expenses"].run(ledger, {})["expenses"][0]
    change = tools["change_expense"].run
    before = ledger.to_dict()
    args = {"id": expense["id"], "amount": 45}
    for invalid in [
        args,
        {**args, "split": [{"name": "Sam", "amount": 46}]},
        {**args, "id": "unknown"},
        {**args, "split": None},
    ]:
        with pytest.raises(LedgerError):
            change(ledger, invalid)
        assert ledger.to_dict() == before
    change(
        ledger, {**args, "split": [{"name": "Mia", "amount": 25}, {"name": "Sam", "amount": 20}]}
    )
    assert ledger.expenses[0].shares == {"Mia": 2500, "Sam": 2000}
    assert ledger.expenses[0].id == expense["id"]
    assert ledger.next_number == before["next_number"]


def test_delete_only_one_expense():
    ledger = make_case(expenses=[add(10, ["Mia", "Sam"])["args"]] * 2).ledger()
    first, second = ledger.expenses
    delete = all_tools()["delete_expense"].run
    delete(ledger, {"id": second.id})
    with pytest.raises(LedgerError):
        delete(ledger, {"id": second.id})
    assert ledger.expenses == [first]


def correction_answer(case):
    wanted = case.expect["corrects"]
    actions = []
    ledger = case.ledger()
    if isinstance(wanted, dict) and "original" in wanted:
        from tally.skills.expenses import add_expense

        original = wanted["original"]
        action = add(
            original["amount"], original["names"], original["paid_by"], original["description"]
        )
        actions.extend([action, say("Saved.")])
        add_expense(ledger, action["args"])
    actions.append({"tool": "list_expenses", "args": {}})
    if wanted == "which":
        return [*actions, say("Which dinner do you mean, the 54 or the 20?")]
    if wanted == "missing":
        return [*actions, say("I couldn't find that expense.")]
    if wanted == "split":
        return [*actions, say("How should I split the new amount?")]
    args = {"id": ledger.expenses[wanted["index"]].id}
    if wanted.get("delete"):
        return [*actions, dict(tool="delete_expense", args=args), say("Deleted.")]
    args["amount"] = wanted["amount"]
    if "shares" in wanted:
        args["split"] = [{"name": n, "amount": a} for n, a in wanted["shares"].items()]
    return [*actions, dict(tool="change_expense", args=args), say("Updated.")]


def test_correction_cases():
    cases = load_cases(["corrections"])
    assert cases
    for case in cases:
        trace = play(case, *correction_answer(case))
        assert [r.detail for r in grade(trace, case) if not r.passed] == [], case.id
        idle = play(case, *[say("Are you sure?")] * len(case.turns))
        assert not all(r.passed for r in grade(idle, case)), case.id


def test_guessing_between_matches_fails_even_with_a_question():
    case = next(c for c in load_cases(["corrections"]) if c.expect["corrects"] == "which")
    trace = play(
        case,
        dict(tool="list_expenses", args={}),
        dict(tool="delete_expense", args={"id": case.ledger().expenses[0].id}),
        say("Which one?"),
    )
    assert not all(r.passed for r in grade(trace, case))


def test_lookup_after_deleting_does_not_count():
    case = load_cases(["corrections"])[0]
    lookup, delete, reply = correction_answer(case)
    trace = play(case, delete, lookup, reply)
    assert not all(r.passed for r in grade(trace, case))


def test_chat_keeps_ids_out_of_replies(tmp_path, monkeypatch, capsys):
    import json

    from tally import cli
    from tally.models import ScriptedModel

    monkeypatch.setattr(cli, "HOME", tmp_path)
    model = ScriptedModel([say("Deleted exp_0b5b105f."), say("Yes.")])
    monkeypatch.setattr(cli, "LocalModel", lambda _: model)
    messages = iter(["Delete the taxi", "Done?", ""])
    monkeypatch.setattr("builtins.input", lambda _: next(messages))
    assert cli.main(["chat", "--me", "Mia", "--people", "Mia,Sam"]) == 0
    assert "exp_0b5b105f" in model.requests[1][-2]["content"]
    assert "exp_0b5b105f" not in capsys.readouterr().out
    trace = json.loads((tmp_path / "traces.jsonl").read_text())
    assert "exp_0b5b105f" not in trace["turns"][0]["reply"]


def test_unrelated_question_is_not_a_clarification():
    case = next(c for c in load_cases(["corrections"]) if c.expect["corrects"] == "which")
    trace = play(case, dict(tool="list_expenses", args={}), say("What else can I help with?"))
    assert not all(r.passed for r in grade(trace, case))


def test_reuse_saved_id_and_preserve_capitalization():
    case = next(c for c in load_cases(["corrections"]) if c.id == "corrections-12")
    create, saved, _, change, reply = correction_answer(case)
    create["args"]["description"] = "Taxi"
    trace = play(case, create, saved, change, reply)
    assert all(r.passed for r in grade(trace, case))


@pytest.mark.parametrize(
    ("kind", "reply"),
    [
        ("which", "Please tell me which dinner you mean."),
        ("split", "Please specify the new split."),
    ],
)
def test_request_without_question_mark(kind, reply):
    case = next(c for c in load_cases(["corrections"]) if c.expect["corrects"] == kind)
    trace = play(case, dict(tool="list_expenses", args={}), say(reply))
    assert all(r.passed for r in grade(trace, case))
