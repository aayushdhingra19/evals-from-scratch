import json

from helpers import add, make_case, play, say

from evals import runs
from evals.cases import read_jsonl
from evals.cli import main
from evals.commands import export
from evals.judge import split_of
from tally.assistant import Assistant
from tally.ledger import Ledger
from tally.models import ScriptedModel


def example(i, text):
    return play(make_case(id=i, turns=[text]), add(16, ["Mia", "Sam"]), say("Recorded."))


def test_export_filters_and_replays(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path / "runs")
    ids = [f"mock-{i}" for i in range(60)]
    dev = [i for i in ids if split_of(i) == "dev"]
    held = next(i for i in ids if split_of(i) == "test")
    traces = [
        example(i, text)
        for i, text in zip(
            dev[:6] + [held],
            [
                "I paid 16 for seed packets with Sam",
                "I paid 16 for seed packets with Sam!",
                "Sam and I shared my 16 ferry fare",
                "My glue purchase",
                "My map purchase",
                "My basket purchase",
                "I shared my pottery expense with Sam",
            ],
            strict=True,
        )
    ]
    traces[5].after["expenses"].clear()
    rows = [
        dict(trace_id=t.id, passed=i != 3, checks=[dict(passed=i != 3)])
        for i, t in enumerate(traces)
    ]
    runs.Run("test", export._settings([], ScriptedModel([]), traces[0].prompt), traces, rows).save()
    monkeypatch.setattr(export, "labellers", lambda: ["fixture", "fixture-questions"])
    monkeypatch.setattr(
        export,
        "load_labels",
        lambda name: (
            {traces[0].id: dict(passed=False)}
            if name == "fixture-questions"
            else {t.id: dict(passed=i != 2) for i, t in enumerate(traces) if i != 4}
        ),
    )
    edits = tmp_path / "edits.jsonl"
    edits.write_text(json.dumps(dict(trace_id=traces[2].id, reply="Saved the ferry fare.")) + "\n")
    path = tmp_path / "output.jsonl"
    assert main(["export", "--out", str(path), "--corrections", str(edits)]) == 0
    data = read_jsonl(path)
    assert len(data) == 2
    assert "pottery" not in path.read_text()
    assert "Saved the ferry fare." in path.read_text()
    for row in data:
        messages = row["messages"]
        assert [m["role"] for m in messages] == ["system", "user", "assistant", "user", "assistant"]
        assert messages[3]["content"].startswith("TOOL: ")
        model = ScriptedModel([m["content"] for m in messages if m["role"] == "assistant"])
        ledger = Ledger.from_dict(traces[0].before)
        Assistant(model, ledger).send(messages[1]["content"])
        assert ledger.to_dict() == traces[0].after


def test_require_matching_run_settings():
    meta = export._settings([], ScriptedModel([]), "v1")
    assert export._compatible(meta)
    assert not export._compatible({})
    for key in ("prompt_sha256", "tools_sha256", "prompt"):
        assert not export._compatible({**meta, key: "missing-version"})
