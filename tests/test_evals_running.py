"""run, grade and show, without a model."""

import json
from importlib import resources
from pathlib import Path

import pytest
from helpers import add, make_case, say

from evals import cases, labels, running, runs
from evals.cli import main
from evals.commands import run as run_command
from evals.runs import load_run
from tally import assistant
from tally.assistant import Assistant
from tally.models import ScriptedModel
from tally.skills import all_tools

GROUP = ["Mia", "Sam", "Ana"]


@pytest.fixture(autouse=True)
def runs_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path)
    monkeypatch.setattr(labels, "LABELS", tmp_path / "labels")
    return tmp_path


def three_cases():
    return [make_case(id=f"c-{i}", turns=[f"message {i} é"]) for i in range(1, 4)]


class Stopping(ScriptedModel):
    """Behaves like Ctrl-C when the prepared outputs are used up."""

    def complete(self, messages, **options):
        if not self.outputs:
            raise KeyboardInterrupt
        return super().complete(messages, **options)


def execute(cases_, model, name="r", **options):
    return running.execute(cases_, model, "v1", name, **options)


def test_a_run_is_saved_with_its_settings(runs_folder, capsys):
    execute(three_cases(), ScriptedModel([say("a"), say(""), say("c")]))
    run = load_run("r")
    assert [r["passed"] for r in run.results] == [True, False, True]
    assert run.meta["cases"] == 3 and run.meta["model"] == "scripted"
    assert run.meta["tools"] == list(all_tools())
    assert len(run.meta["prompt_sha256"]) == len(run.meta["tools_sha256"]) == 64
    assert run.meta["seconds"] == round(sum(t.turns[0]["seconds"] for t in run.traces), 2)
    assert run.meta["started"] <= run.meta["finished"]
    assert not (runs_folder / "r" / "partial.jsonl").exists()
    progress = capsys.readouterr().err
    assert "2/3" in progress and "FAIL" in progress and "The reply is empty." in progress


def test_an_interrupted_run_continues_with_the_missing_cases(runs_folder, capsys):
    with pytest.raises(KeyboardInterrupt):
        execute(three_cases(), Stopping([say("a"), say("b")]))
    partial = runs_folder / "r" / "partial.jsonl"
    assert len(partial.read_bytes().splitlines()) == 3  # settings and two traces
    assert "same command" in capsys.readouterr().err
    with partial.open("ab") as handle:  # cut off in the middle of a letter
        handle.write('{"id": "r/c-3", "reply": "é'.encode()[:-1])
    model = ScriptedModel([say("c")])
    execute(three_cases(), model)
    assert len(model.requests) == 1
    assert [t.reply for t in load_run("r").traces] == ["a", "b", "c"]
    assert not partial.exists()


def test_a_cut_off_settings_line_starts_again(runs_folder):
    (runs_folder / "r").mkdir()
    (runs_folder / "r" / "partial.jsonl").write_bytes(b'{"settings": {"mod')
    execute(three_cases()[:1], ScriptedModel([say("a")]))
    assert load_run("r").traces[0].reply == "a"


@pytest.mark.parametrize(
    ("change", "word"),
    [
        (lambda c: c[:2], "cases"),
        (lambda c: [*c[:2], make_case(id="c-3", turns=["other"])], "cases"),
    ],
)
def test_other_settings_do_not_continue(change, word):
    with pytest.raises(KeyboardInterrupt):
        execute(three_cases(), Stopping([say("a")]))
    with pytest.raises(ValueError, match=word):
        execute(change(three_cases()), ScriptedModel([]))


def test_a_finished_run_is_kept_unless_replaced():
    execute(three_cases()[:1], ScriptedModel([say("old")]))
    with pytest.raises(ValueError, match="--replace"):
        execute(three_cases()[:1], ScriptedModel([say("new")]))
    assert load_run("r").traces[0].reply == "old"
    execute(three_cases()[:1], ScriptedModel([say("new")]), replace=True)
    assert load_run("r").traces[0].reply == "new"


def test_nothing_to_run_and_unknown_checks_stop_before_the_model(runs_folder):
    with pytest.raises(ValueError, match="no cases"):
        execute([], ScriptedModel([]))
    with pytest.raises(ValueError, match="tpyo"):
        execute([make_case(expect={"tpyo": 1})], ScriptedModel([]))
    assert not (runs_folder / "r").exists()


def test_a_model_that_cannot_be_loaded_is_not_a_result(runs_folder):
    class Broken(ScriptedModel):
        def load(self):
            raise ValueError("Failed to load model from file")

    with pytest.raises(ValueError, match="Failed to load"):
        execute(three_cases(), Broken([]))
    assert not (runs_folder / "r" / "meta.json").exists()
    execute(three_cases(), ScriptedModel([say("a"), say("b"), say("c")]))
    assert len(load_run("r").traces) == 3


def test_a_prompt_that_cannot_be_filled_in_stops_before_the_model(runs_folder, monkeypatch):
    """JSON in a prompt needs doubled braces. Without them every case would crash and "fail"."""
    monkeypatch.setattr(assistant, "load_prompt", lambda version: 'Answer {"reply": "..."}')
    model = ScriptedModel([])
    with pytest.raises(ValueError, match="{{"):
        execute(three_cases(), model)
    assert not model.requests and not (runs_folder / "r").exists()


def test_every_prompt_can_be_filled_in():
    for file in (resources.files("tally") / "prompts").iterdir():
        if file.name.endswith(".md"):
            ledger = make_case().ledger()
            Assistant(ScriptedModel([]), ledger, file.name.removesuffix(".md"))


def test_a_run_is_finished_only_when_its_settings_are_complete(runs_folder, monkeypatch):
    """meta.json marks a finished run, so an interruption must not leave half of it."""

    def stop(self, target):
        if self.name.startswith("meta.json"):
            raise KeyboardInterrupt
        return replace(self, target)

    replace = Path.replace
    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", stop)
        with pytest.raises(KeyboardInterrupt):
            execute(three_cases()[:1], ScriptedModel([say("a")]))
    assert not (runs_folder / "r" / "meta.json").exists()
    execute(three_cases()[:1], ScriptedModel([]))  # continues, and has nothing left to ask
    assert load_run("r").traces[0].reply == "a"


def test_a_labelled_run_is_not_replaced():
    """Labels name a trace by run and case, so they would move to other conversations."""
    execute(three_cases()[:1], ScriptedModel([say("old")]))
    labels.add_label("mia", "r/c-1", True)
    labels.add_label("sam", "r-2/c-1", True)
    with pytest.raises(ValueError, match="mia"):
        execute(three_cases()[:1], ScriptedModel([say("new")]), replace=True)
    assert load_run("r").traces[0].reply == "old"
    execute(three_cases()[:1], ScriptedModel([say("x")]), name="r-3")


def test_run_command(monkeypatch, capsys):
    monkeypatch.setattr(run_command, "load_cases", lambda skills: three_cases())
    outputs = [say("a"), say("")]
    monkeypatch.setattr(run_command, "LocalModel", lambda file: ScriptedModel(outputs))
    assert main(["run", "r", "--case", "c-3", "--case", "c-1", "--limit", "5"]) == 0
    assert [t.case_id for t in load_run("r").traces] == ["c-1", "c-3"]
    assert "1/2 passed (50%)" in capsys.readouterr().out
    assert main(["run", "other", "--case", "nope"]) == 2
    assert main(["run", "r"]) == 2  # exists already
    with pytest.raises(SystemExit):
        main(["run", "x", "--limit", "0"])


def test_grade_again(runs_folder, monkeypatch, capsys):
    before = three_cases()
    execute(before, ScriptedModel([add(90, GROUP), say("a"), say("b"), say("c")]))
    changed = [
        make_case(id="c-1", turns=["message 1 é"]),
        make_case(id="c-2", turns=["new words"]),
    ]
    monkeypatch.setattr(running, "load_cases", lambda: changed)
    path = runs_folder / "r" / "results.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        row["passed"] = False
    cases.write_jsonl(path, rows)
    assert main(["grade", "r"]) == 0
    out = capsys.readouterr().out
    assert "fail -> pass  c-1" in out
    assert "c-2" in out and "conversation" in out
    assert "c-3" in out and "no longer exists" in out
    assert [r["passed"] for r in load_run("r").results] == [True, False, False]


def test_grade_accepts_a_crashed_conversation(monkeypatch):
    case = make_case(turns=["a", "b"])
    execute([case], ScriptedModel([say("x")]))  # crashes at the second message
    monkeypatch.setattr(running, "load_cases", lambda: [case])
    rows, changed, skipped = running.regrade(load_run("r"))
    assert not skipped and not changed and rows[0]["passed"] is False


def test_show(capsys):
    long = "very long reply " * 20
    execute(three_cases(), ScriptedModel([add(90, GROUP), say("Saved é"), say(""), say(long)]))
    capsys.readouterr()
    assert main(["show", "r"]) == 0
    out = capsys.readouterr().out
    assert "2/3 passed (67%)" in out and "reply_is_text" in out and "message 2" not in out
    assert main(["show", "r", "--failed"]) == 0
    out = capsys.readouterr().out
    assert "message 2 é" in out and "The reply is empty." in out and "message 1" not in out
    assert main(["show", "r", "--case", "c-1"]) == 0
    out = capsys.readouterr().out
    assert "add_expense" in out and "Saved é" in out and "no_internal_ids" in out
    assert main(["show", "r", "--case", "c-3"]) == 0
    assert max(map(len, capsys.readouterr().out.splitlines())) <= 100
    assert main(["show", "r", "--case", "nope"]) == 2
    assert main(["show", "nope"]) == 2


def test_show_a_crashed_conversation(capsys):
    case = make_case(id="c-1", turns=["a", "why did this crash"])
    execute([case], ScriptedModel([say("x")]))
    capsys.readouterr()
    for options in (["--failed"], ["--case", "c-1"]):
        assert main(["show", "r", *options]) == 0
        out = capsys.readouterr().out
        assert "why did this crash" in out and "AssertionError" in out
        assert out.count("reply:") == 1  # there was no second one


def test_show_an_empty_run(capsys):
    runs.Run("empty", {}).save()
    assert main(["show", "empty", "--failed"]) == 0
    assert "0/0 passed" in capsys.readouterr().out


def test_finished_run_keeps_case_fingerprint(runs_folder):
    execute(three_cases(), ScriptedModel([say("a"), say("b"), say("c")]))
    assert len(load_run("r").meta["cases_sha256"]) == 64


def test_run_without_fingerprint_loads_opens_and_regrades(runs_folder, monkeypatch):
    from argparse import Namespace

    from evals.commands.review import load_review

    case = make_case(id="legacy", turns=["Hello"])
    saved = execute([case], ScriptedModel([say("Welcome.")]), name="old")
    # Finished runs before fingerprinting had the same files without this field.
    saved.meta.pop("cases_sha256", None)
    saved.save()

    loaded = load_run("old")
    assert "cases_sha256" not in loaded.meta
    review = load_review(Namespace(run_name="old", live=False, person="reader", sample=1))
    key = review.listing()["traces"][0]["id"]
    assert review.view(key)["turns"][0]["reply"] == "Welcome."

    monkeypatch.setattr(running, "load_cases", lambda: [case])
    rows, changed, skipped = running.regrade(loaded)
    assert not skipped and not changed
    assert len(rows) == 1 and rows[0]["passed"]
