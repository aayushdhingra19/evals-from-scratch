import json

from helpers import make_case, play, say

from evals import labels, runs
from evals.cli import main
from evals.commands import errors


def test_private_resumable_choices(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(labels, "LABELS", tmp_path)
    monkeypatch.setattr(runs, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(errors, "split_of", lambda cid: "test" if cid == "hidden" else "dev")
    (tmp_path / "categories.json").write_text('{"Missing": "No entry."}')
    traces = [
        play(make_case(id=i, scenario=i), say(i))
        for i in ("first", "hidden", "next", "last", "good")
    ]
    runs.Run("test", {}, traces).save()
    for person in ("anamika", "aayush"):
        for t in traces:
            labels.add_label(person, t.id, t.case_id == "good", person + t.case_id)
    args = ["errors", "test", "--as", "reader"]
    assert main(args + ["--counts"]) == 0
    assert not (tmp_path / "errors").exists()
    answers = iter(["invalid", "1", "", "q"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert main(args) == 0
    path = tmp_path / "errors/test/reader.json"
    assert json.loads(path.read_text()) == {"test/first": "Missing"}
    out = capsys.readouterr().out
    assert "hidden" not in out and "good" not in out
    assert "anamikafirst" in out and "aayushfirst" in out
    assert "Missing | 1 | 33.3% | expenses (1) | first (1) | 0" in out
    answers = iter(["1", "1"])
    assert main(args) == 0
    out = capsys.readouterr().out
    assert "Tally: first" not in out and "Tally: next" in out
    assert "Missing | 3 | 100.0%" in out
    assert labels.labellers() == ["aayush", "anamika"]
    answers = iter(["1"])
    assert main(args + ["--include-test"]) == 0
    assert len(json.loads(path.read_text())) == 4
    capsys.readouterr()
    assert main(args + ["--counts"]) == 0
    out = capsys.readouterr().out
    assert "hidden" not in out and "first (1)" in out and "| 1 |" in out


def test_rubric_overrides_disagreements_only_for_shared_run():
    traces = [play(make_case(id=i), say("ok")) for i in ("exp-033", "bal-021", "other")]
    for trace in traces:
        trace.id = "shared-1/" + trace.case_id
    reviews = {
        p: {t.id: {"passed": vote} for t in traces}
        for p, vote in zip("ab", [True, False], strict=True)
    }
    assert list(errors.failures(runs.Run("shared-1", {}, traces), reviews)) == [traces[1]]
