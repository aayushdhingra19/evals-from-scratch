import json

from helpers import add, say

from tally.assistant import GAVE_UP, MAX_STEPS, Assistant, action_schema
from tally.cli import DEFAULT_MODEL, main
from tally.ledger import Ledger
from tally.models import MODELS, ScriptedModel, download
from tally.skills import all_tools

GROUP = ["Mia", "Sam", "Ana"]


def assistant(*outputs):
    return Assistant(ScriptedModel(outputs), Ledger("Mia", list(GROUP)))


def test_tool_then_reply():
    tally = assistant(add(90, GROUP), say("Done, 30.00 each."))
    turn = tally.send("I paid 90 for groceries")
    assert turn["reply"] == "Done, 30.00 each."
    assert turn["steps"][0]["result"]["shares"]["Sam"] == "30.00"
    assert len(tally.ledger.expenses) == 1
    assert '"result"' in tally.model.requests[1][-1]["content"]


def test_errors_go_back_to_the_model():
    tally = assistant(add(90, ["Priya"]), say("Who is Priya?"))
    turn = tally.send("90 with Priya")
    assert "nobody called Priya" in turn["steps"][0]["error"]
    assert tally.ledger.expenses == []


def test_malformed_output_is_a_failed_call():
    tally = assistant('{"reply": "cut o', {"tool": "nope", "args": {}}, "[]", say("ok"))
    turn = tally.send("hi")
    assert [("error" in step) for step in turn["steps"]] == [True, True, True]
    assert turn["reply"] == "ok"


def test_gives_up_after_too_many_steps():
    tally = assistant(*[{"tool": "get_balances", "args": {}}] * MAX_STEPS, say("late"))
    assert tally.send("hi")["reply"] == GAVE_UP
    assert tally.send("again")["reply"] == "late"
    roles = [m["role"] for m in tally.model.requests[-1][1:]]
    assert roles == ["user", "assistant"] * (len(roles) // 2) + ["user"]


def test_prompt_names_people_and_tools():
    system = assistant().messages[0]["content"]
    assert "Mia, Sam, Ana" in system
    assert all(name in system for name in all_tools())
    assert '{"reply": "<text>"}' in system


def test_schema_offers_every_tool_and_a_reply():
    options = action_schema(all_tools())["anyOf"]
    assert len(options) == len(all_tools()) + 1
    json.dumps(options)


def test_download_finishes_a_complete_partial_file(tmp_path, monkeypatch):
    import hashlib

    from tally import models

    monkeypatch.setattr(models, "HOME", tmp_path)
    content = b"weights"
    digest = hashlib.sha256(content).hexdigest()
    file = models.ModelFile("m", "m.gguf", "a/b", "c", digest, len(content))
    file.path.parent.mkdir(parents=True)
    file.path.with_name("m.gguf.part").write_bytes(content)
    assert download(file).read_bytes() == content


def test_cli_errors(tmp_path, capsys, monkeypatch):
    assert main(["download", "nope"]) == 2
    assert main(["chat", "--ledger", str(tmp_path / "l.json")]) == 2
    assert "--people" in capsys.readouterr().err
    assert DEFAULT_MODEL in MODELS
