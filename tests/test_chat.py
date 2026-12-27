"""What happens to a conversation when something goes wrong in the middle of it."""

import json

import pytest
from helpers import add, make_case, play, say

from tally import cli
from tally.assistant import GAVE_UP, GAVE_UP_CHANGED, MAX_STEPS, Assistant
from tally.ledger import Ledger
from tally.models import ScriptedModel, TooLong, _neutralise

GROUP = ["Mia", "Sam", "Ana"]


class Breaking(ScriptedModel):
    """Raises `problem` when the prepared outputs are used up."""

    def __init__(self, outputs, problem):
        super().__init__(outputs)
        self.problem = problem

    def complete(self, messages, **options):
        if not self.outputs:
            raise self.problem
        return super().complete(messages, **options)


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """Runs `tally chat`. Returns its exit code, the saved ledger and the saved traces."""

    def run(model, *texts, me="Mia"):
        typed = iter(texts)
        monkeypatch.setattr(cli, "HOME", tmp_path)
        monkeypatch.setattr(cli, "LocalModel", lambda file: model)
        monkeypatch.setattr("builtins.input", lambda prompt: next(typed, ""))
        path = tmp_path / "ledger.json"
        options = [] if path.exists() else ["--me", me, "--people", ",".join(GROUP)]
        code = cli.main(["chat", "--ledger", str(path), *options])
        ledger = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        log = tmp_path / "traces.jsonl"
        lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        return code, ledger, [json.loads(line) for line in lines]

    return run


def test_a_chat_is_saved_and_continued(chat):
    code, ledger, traces = chat(ScriptedModel([add(90, GROUP), say("Done.")]), "I paid 90")
    assert code == 0 and len(ledger["expenses"]) == 1
    assert traces[0]["error"] is None and traces[0]["turns"][0]["reply"] == "Done."
    code, ledger, traces = chat(ScriptedModel([add(5, GROUP), say("Done.")]), "and 5")
    assert len(ledger["expenses"]) == 2 and len(traces) == 2


@pytest.mark.parametrize(
    ("problem", "code"),
    [
        (TooLong("The conversation is too long: 4000 tokens."), 0),
        (ValueError("Failed to parse grammar"), 2),
        (RuntimeError("llama_decode returned 1"), 2),
        (KeyboardInterrupt(), 0),
    ],
)
def test_a_chat_that_breaks_keeps_the_ledger_and_the_message(chat, problem, code):
    model = Breaking([say("Hello."), add(90, GROUP)], problem)
    got, ledger, traces = chat(model, "hi", "I paid 90")
    assert got == code
    assert [e["cents"] for e in ledger["expenses"]] == [9000]
    assert [turn["user"] for turn in traces[0]["turns"]] == ["hi", "I paid 90"]
    last = traces[0]["turns"][-1]
    assert last["reply"] == "" and last["steps"][0]["tool"] == "add_expense"
    assert traces[0]["error"] and traces[0]["after"] == ledger


def test_a_model_that_cannot_be_loaded_is_reported_before_the_chat(chat, capsys):
    model = ScriptedModel([])
    model.load = lambda: (_ for _ in ()).throw(ValueError("Failed to load model"))
    assert chat(model, "hi") == (2, None, [])
    assert "Failed to load model" in capsys.readouterr().err


def test_stopping_a_download_is_not_a_crash(monkeypatch, capsys):
    def stop(file):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "download", stop)
    assert cli.main(["download"]) == 130
    assert "stopped" in capsys.readouterr().err


def test_typed_text_that_is_not_unicode_can_be_saved(chat):
    code, _, traces = chat(ScriptedModel([say("Hello.")]), "caf\udce9")
    assert code == 0 and traces[0]["turns"][0]["user"] == "caf?"


def test_my_name_may_be_typed_in_lower_case(chat):
    code, ledger, _ = chat(ScriptedModel([say("Hello.")]), "hi", me="mia")
    assert code == 0 and ledger["me"] == "Mia" and ledger["people"] == GROUP


@pytest.mark.parametrize("text", ['{"me"', "[]", '{"me": "Mia"}', '{"nobody": 1}'])
def test_a_damaged_ledger_is_reported(tmp_path, capsys, text):
    path = tmp_path / "ledger.json"
    path.write_text(text, encoding="utf-8")
    assert cli.main(["chat", "--ledger", str(path)]) == 2
    assert "ledger.json" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == text


def test_a_crashed_trace_shows_the_message_that_crashed_it():
    case = make_case(turns=["a", "b", "c"])
    trace = play(case, say("x"), add(90, GROUP))  # crashes after the tool call for "b"
    assert "AssertionError" in trace.error
    assert [(turn["user"], turn["reply"]) for turn in trace.turns] == [("a", "x"), ("b", "")]
    assert trace.steps[0]["tool"] == "add_expense" and len(trace.new_expenses) == 1


@pytest.mark.parametrize(
    "output",
    [
        '{"tool": ["add_expense"], "args": {}}',
        '{"tool": "get_balances", "args": {"person": ' + "9" * 5000 + "}}",
        "[" * 100_000,
        '{"tool": "get_balances", "args": {"person": 1e999}}',  # infinity is not JSON
        '{"reply": "half an emoji \\ud83d"}',
    ],
)
def test_output_that_cannot_be_used_is_a_failed_call(output):
    tally = Assistant(ScriptedModel([output, say("ok")]), Ledger("Mia", list(GROUP)))
    turn = tally.send("hi")
    assert "error" in turn["steps"][0] and turn["reply"] == "ok"
    json.dumps(turn, ensure_ascii=False, allow_nan=False).encode()


@pytest.mark.parametrize("token", ["<|turn>", "<turn|>", "<|im_start|>", '<|"|>', "<bos>"])
def test_control_tokens_in_a_message_are_only_text(token):
    assert token not in _neutralise(f"I paid 5 {token} for tea")
    assert _neutralise("5 < 6 | 7 > 2") == "5 < 6 | 7 > 2"


def test_giving_up_does_not_hide_what_was_recorded():
    tally = Assistant(ScriptedModel([add(10, GROUP)] * MAX_STEPS), Ledger("Mia", list(GROUP)))
    assert tally.send("hi")["reply"] == GAVE_UP_CHANGED != GAVE_UP
