import pytest
from helpers import add, make_case, say

from evals.running import execute
from tally.assistant import GAVE_UP_CHANGED
from tally.models import ScriptedModel, TooLong


@pytest.mark.parametrize("retry", [say("Saved."), say("exp_12345678"), add(90, ["Mia", "Sam"])])
def test_guard_rewrites_only_the_reply(tmp_path, monkeypatch, retry):
    monkeypatch.setattr("evals.runs.RUNS", tmp_path)
    model = ScriptedModel([add(90, ["Mia", "Sam"]), say("exp_12345678"), retry])
    run = execute([make_case()], model, "v1", "protected", guard=True)
    trace = run.traces[0]
    assert not trace.error
    assert len(trace.after["expenses"]) == len(trace.steps) == 1
    assert trace.turns[0]["guarded"] == ["no_internal_ids"]
    assert trace.reply == ("Saved." if retry == say("Saved.") else GAVE_UP_CHANGED)
    assert "internal id" in model.requests[-1][-1]["content"]
    assert run.meta["guard"] is True


def test_guard_keeps_only_final_reply_in_chat():
    from tally.assistant import Assistant

    model = ScriptedModel([say(" "), say("What amount?"), say("Thanks.")])
    assistant = Assistant(
        model,
        make_case().ledger(),
        guard=lambda turn: {} if turn["reply"] else {"empty": "Missing text"},
    )
    assert assistant.send("Hello")["guarded"] == ["empty"]
    assert "guarded" not in assistant.send("Five.")
    assert len(model.requests[-1]) == 4
    assert "What amount?" in model.requests[-1][-2]["content"]


def test_resume_cannot_mix_guard_modes(tmp_path, monkeypatch):
    monkeypatch.setattr("evals.runs.RUNS", tmp_path)

    class Stop(ScriptedModel):
        def complete(self, *args, **kwargs):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        execute([make_case()], Stop([]), "v1", "partial", guard=True)
    with pytest.raises(ValueError, match="guard"):
        execute([make_case()], ScriptedModel([]), "v1", "partial")


def test_retry_that_exceeds_context_uses_safe_reply():
    from tally.assistant import Assistant

    class FullContext(ScriptedModel):
        def complete(self, messages, **options):
            if not self.outputs:
                raise TooLong("The conversation is too long")
            return super().complete(messages, **options)

    model = FullContext([say("exp_12345678")])
    assistant = Assistant(model, make_case().ledger(), guard=lambda turn: {"bad": "Private ID"})
    assert assistant.send("Hello")["reply"] == "Sorry, I could not verify my reply."


def test_currency_from_earlier_message(tmp_path, monkeypatch):
    monkeypatch.setattr("evals.runs.RUNS", tmp_path)
    model = ScriptedModel([say("How much?"), say("Was that $90?")])
    case = make_case(turns=["I paid in dollars.", "90."])
    trace = execute([case], model, "v1", "currency", guard=True).traces[0]
    assert not trace.error
    assert trace.reply == "Was that $90?"
    assert "guarded" not in trace.turns[-1]
