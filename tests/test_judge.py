import json
import re

import pytest
from helpers import add, make_case, play, say

from evals import cases, judge, runs
from evals.checks import grade
from evals.cli import main
from evals.commands import judge as command
from evals.judge import Judge, load_judge_prompt, prompt_versions, render, split_name, split_of
from evals.runs import Run, result_row
from tally import models
from tally.models import ScriptedModel, TooLong

GROUP = ["Mia", "Sam", "Ana"]
SEATS = {"description": "seats", "amount": 9, "paid_by": "Sam", "split": [{"name": "Mia"}]}


def answer(verdict="pass", version="v1", **changes):
    texts = {field: f"my {field}" for field in load_judge_prompt(version).fields}
    return {**texts, "verdict": verdict, **changes}


# --- what the judge reads ---


def test_render():
    case = make_case(
        turns=["90 for beer with Priya", "ok, with\nSam then"],
        expenses=[SEATS],
    )
    trace = play(case, add(90, ["Priya"]), say("Who is Priya?"), add(90, ["Mia", "Sam"]), say("Ok"))
    assert render(trace).splitlines() == [
        "Group: Mia (the user), Sam, Ana",
        "Debts before: Mia owes Sam 9.00",
        'User: "90 for beer with Priya"',
        'Tool call: add_expense {"description": "groceries", "amount": 90, "paid_by": "Mia", '
        '"split": [{"name": "Priya"}]}',
        'Tool error: "There is nobody called Priya in this group. The group is Mia, Sam, Ana."',
        'Tally: "Who is Priya?"',
        'User: "ok, with\\nSam then"',
        'Tool call: add_expense {"description": "groceries", "amount": 90, "paid_by": "Mia", '
        '"split": [{"name": "Mia"}, {"name": "Sam"}]}',
        f"Tool result: {json.dumps(trace.steps[1]['result'])}",
        'Tally: "Ok"',
    ]


def test_render_without_calls_and_with_a_malformed_one():
    trace = play(make_case(turns=["hé", "hi"]), say("hello"), "{", say("hello"))
    text = render(trace)
    assert 'User: "hé"\nNo tool call.\nTally: "hello"' in text
    assert "Debts before: none" in text
    assert "Tool call: invalid {}\nTool error:" in text


@pytest.mark.parametrize("version", prompt_versions())
def test_the_judge_never_sees_the_expected_answer(version):
    case = make_case(
        id="secret-id-77",
        skill="secret-skill",
        scenario="secret scenario",
        persona="secret persona",
        source="synthetic",
        expect={"records": [{"amount": 7654.32, "paid_by": "Zebulon"}], "mentions": ["Xylo"]},
    )
    trace = play(case, add(90, GROUP), say("Saved as exp_0b5b105f"))
    trace.model, trace.prompt = "secret-model", "secret-prompt"
    model = ScriptedModel([answer(version=version)])
    Judge(model, version).judge(trace)
    seen = json.dumps(model.requests)
    for hidden in ["secret", "synthetic", "test/", "7654", "Zebulon", "Xylo"]:
        assert hidden not in seen, hidden
    assert "I paid 90 for groceries" in seen


# --- the prompts ---


@pytest.mark.parametrize("version", prompt_versions())
def test_examples_in_a_prompt_answer_as_asked(version):
    """An example that contradicts the schema or the format of `render` would teach nonsense."""
    prompt = load_judge_prompt(version)
    labels = "Group|Debts before|User|Tool call|Tool result|Tool error|Tally"
    blocks = prompt.system.split("Example:\n")[1:]
    for block in blocks:
        *conversation, last = block.strip().splitlines()
        assert list(json.loads(last)) == [*prompt.fields, "verdict"]
        assert json.loads(last)["verdict"] in ("pass", "fail")
        for line in conversation:
            assert re.match(rf"({labels}): |No tool call\.$", line), line


def test_examples_in_prompts_are_not_test_cases():
    said, people = set(), set()
    for case in cases.load_cases():
        said |= {json.dumps(text, ensure_ascii=False) for text in case.turns}
        people |= {*case.people}
    for version in prompt_versions():
        system = load_judge_prompt(version).system
        assert not said & set(re.findall(r'^User: (".*")$', system, re.MULTILINE))
        for group in re.findall(r"^Group: (.*)$", system, re.MULTILINE):
            assert not people & set(group.replace(" (the user)", "").split(", "))


def test_a_new_version_is_only_a_file(tmp_path, monkeypatch):
    (tmp_path / "judge_prompts").mkdir()
    monkeypatch.setattr(judge.resources, "files", lambda package: tmp_path)
    file = tmp_path / "judge_prompts" / "v3-short.md"
    file.write_text("---\nfields: guess , critique\n---\nBe\n---\nfair.\n", encoding="utf-8")
    assert prompt_versions() == ["v3-short"]
    assert load_judge_prompt("v3-short").system == "Be\n---\nfair."
    assert split_name("v3-short-qwen3.5-9b") == ("v3-short", "qwen3.5-9b")
    schema = Judge(ScriptedModel([]), "v3-short").schema
    assert list(schema["properties"]) == ["guess", "critique", "verdict"] == schema["required"]
    for head in [
        "",
        "---\nfields: guess\n---\n",
        "---\nfields: critique, verdict\n---\n",
        "---\nfields: passed, critique\n---\n",
    ]:
        file.write_text(f"{head}Be fair.", encoding="utf-8")
        with pytest.raises(ValueError, match="fields"):
            load_judge_prompt("v3-short")


def test_unknown_names():
    with pytest.raises(ValueError, match="there are: .*v2"):
        load_judge_prompt("v99")
    with pytest.raises(ValueError, match="v2-qwen3.5-9b"):
        split_name("v99-qwen3.5-9b")


# --- the verdict ---


def test_verdict_with_all_fields():
    trace = play(make_case(), say("ok"))
    row = Judge(ScriptedModel([answer("fail", "v2", critique=" No. ")]), "v2").judge(trace)
    assert row.pop("input")
    assert row == {
        "trace_id": "test/t-1",
        "passed": False,
        "critique": "No.",
        "asked": "my asked",
        "done": "my done",
        "differences": "my differences",
    }


@pytest.mark.parametrize(
    "output",
    [
        '{"critique": "it is fine", "verd',  # cut off
        "pass",
        "",
        "[]",
        "null",
        '"pass"',
        answer("maybe"),
        answer(["pass"]),
        answer(True),
        {"verdict": "pass"},
        answer(critique=None),
        '{"critique": "\\ud83d", "verdict": "pass"}',  # half of an emoji
    ],
)
def test_unusable_output_is_neither_pass_nor_fail(output):
    row = Judge(ScriptedModel([output]), "v1").judge(play(make_case(), say("ok")))
    assert row["passed"] is None and row["critique"] == ""
    assert row["error"].startswith("no usable answer")
    json.dumps(row, ensure_ascii=False).encode()


def test_a_trace_that_is_too_long_is_not_judged():
    class Full(ScriptedModel):
        def complete(self, messages, *, schema, max_tokens=400):
            raise TooLong("The conversation is too long: 5000 tokens.")

    row = Judge(Full([]), "v1").judge(play(make_case(), say("ok")))
    assert row["passed"] is None and "too long" in row["error"]


def test_a_model_that_does_not_load_is_not_a_verdict():
    class Broken(ScriptedModel):
        def complete(self, messages, *, schema, max_tokens=400):
            raise ValueError("Failed to load model from file")

    with pytest.raises(ValueError, match="load"):
        Judge(Broken([]), "v1").judge(play(make_case(), say("ok")))


# --- the split ---


def test_split_is_fixed_and_about_half():
    names = [f"exp-{i:03}" for i in range(1000)]
    dev = [name for name in names if split_of(name) == "dev"]
    assert 450 < len(dev) < 550
    assert [split_of(name) for name in names[:4]] == [split_of(name) for name in names[:4]]
    assert {split_of(name) for name in names} == {"dev", "test"}


# --- the command ---


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path)
    monkeypatch.setattr(models, "HOME", tmp_path / "home")
    all_cases = [make_case(id=f"c{i}", turns=[f"message {i}"]) for i in range(8)]
    traces = [play(case, say("ok")) for case in all_cases]
    for trace in traces:
        trace.id = f"base/{trace.case_id}"
    crashed = play(make_case(id="c9"))
    results = [result_row(t, grade(t, make_case())) for t in [*traces, crashed]]
    Run("base", {}, [*traces, crashed], results).save()
    return tmp_path / "base" / "judge-v1-qwen3.5-9b.jsonl"


def use(monkeypatch, *outputs):
    """Let the command use a model that gives these outputs."""
    model = ScriptedModel(outputs)
    monkeypatch.setattr(command, "LocalModel", lambda file: model)
    return model


def test_an_interrupted_run_continues(base, monkeypatch, capsys):
    arguments = ["judge", "base", "--version", "v1", "--split", "all"]
    model = use(monkeypatch, *[answer()] * 3)
    monkeypatch.setattr(
        model, "complete", _stop_after(3, model.complete)
    )  # Ctrl-C during the fourth trace
    assert main(arguments) == 130
    first = base.read_text(encoding="utf-8")
    assert first.count("\n") == 3

    use(monkeypatch, *[answer("fail")] * 4, "{")
    assert main(arguments) == 0
    text = base.read_text(encoding="utf-8")
    assert text.startswith(first)
    rows = [json.loads(line) for line in text.splitlines()]
    assert sorted(row["trace_id"] for row in rows) == [f"base/c{i}" for i in range(8)]
    captured = capsys.readouterr()
    assert "3 pass, 4 fail, 1 without a usable answer" in captured.out
    assert "3 of 8 traces are judged already" in captured.err and "[5/5] base/c" in captured.err

    use(monkeypatch)  # nothing left to do, so the model is not asked
    assert main(arguments) == 0
    assert base.read_text(encoding="utf-8") == text


def _stop_after(number, complete):
    def wrapped(*args, **kwargs):
        nonlocal number
        number -= 1
        if number < 0:
            raise KeyboardInterrupt
        return complete(*args, **kwargs)

    return wrapped


def test_a_changed_prompt_is_judged_again(base, monkeypatch, capsys):
    arguments = ["judge", "base", "--version", "v1", "--split", "all"]
    use(monkeypatch, *[answer()] * 8)
    main(arguments)
    old = load_judge_prompt("v1")
    edited = judge.JudgePrompt("v1", old.fields, "Be strict.")
    monkeypatch.setattr(judge, "load_judge_prompt", lambda version: edited)
    monkeypatch.setattr(command, "load_judge_prompt", lambda version: edited)
    use(monkeypatch, *[answer("fail")] * 8)
    capsys.readouterr()
    assert main([*arguments, "--limit", "2"]) == 0
    assert "0 pass, 2 fail" in capsys.readouterr().out
    assert main(arguments) == 0
    assert "0 pass, 8 fail" in capsys.readouterr().out


def test_splits_do_not_overlap(base, monkeypatch, capsys):
    use(monkeypatch, *[answer()] * 8)
    main(["judge", "base", "--version", "v1"])
    dev = {json.loads(line)["trace_id"] for line in base.read_text().splitlines()}
    assert dev == {f"base/c{i}" for i in range(8) if split_of(f"c{i}") == "dev"}
    main(["judge", "base", "--version", "v1", "--split", "test"])
    assert len(base.read_text().splitlines()) == 8


def test_live_traces(base, monkeypatch, capsys):
    arguments = ["judge", "live", "--version", "v1"]
    assert main(arguments) == 2
    assert "tally chat" in capsys.readouterr().err
    trace = play(make_case(), say("ok"))
    trace.id = "live/20260101-120000"
    models.HOME.mkdir()
    path = models.HOME / "traces.jsonl"
    path.write_text(json.dumps(trace.to_dict()) + "\n", encoding="utf-8")
    use(monkeypatch, answer())
    assert main(arguments) == 0
    assert (models.HOME / "judge-v1-qwen3.5-9b.jsonl").exists()


def test_mistakes_are_explained(base, capsys):
    assert main(["judge", "nope"]) == 2
    assert "no finished run" in capsys.readouterr().err
    assert main(["judge", "base", "--limit", "0"]) == 2
    assert main(["judge", "base", "--split", "all"]) == 2
    assert "tally download qwen3.5-9b" in capsys.readouterr().err
    Run("empty", {}).save()
    assert main(["judge", "empty"]) == 2
    assert "nothing to judge" in capsys.readouterr().err
