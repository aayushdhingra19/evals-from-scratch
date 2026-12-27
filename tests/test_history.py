from helpers import make_case, say

from evals import running, runs
from evals.cli import main
from tally.models import ScriptedModel


def test_history_reports_pass_rates_and_failures(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path)
    cases = [make_case(id=str(i), skill="expenses" if i else "balances") for i in range(4)]
    result = running.execute(
        cases, ScriptedModel([say("OK"), say(""), say(""), say("exp_0b5b105f")]), "v1", "first"
    )
    result.meta["prompt"] = "<script>"
    result.save()
    path = tmp_path / "report.html"
    assert main(["history", "--out", str(path)]) == 0
    page = path.read_text()
    assert "first" in page and "&lt;script&gt;" in page and "<script>" not in page
    assert "25.0%" in page and "4.6%–69.9%" in page
    assert "balances" in page and "100.0%" in page and "expenses" in page and "0/3" in page
    assert page.index("reply_is_text") < page.index("no_internal_ids")
    assert "viewport" in page and "https://" not in page


def test_separate_case_sets_even_if_an_id_is_reused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(runs, "RUNS", tmp_path)
    a, b = make_case(id="a"), make_case(id="b")
    for name, cases in [
        ("first", [a, b]),
        ("second", [b, a]),
        ("subset", [a]),
        ("edited", [make_case(id="a", turns=["new text"])]),
        ("new-group", [make_case(id="a", people=["Mia", "Sam"])]),
    ]:
        running.execute(cases, ScriptedModel([say("OK")] * len(cases)), "v1", name)
    assert main(["history"]) == 0
    sections = (tmp_path / "history.html").read_text().split("<section>")[1:]
    assert len(sections) == 4
    assert any("first" in s and "second" in s for s in sections)
    assert all("not comparable" in s for s in sections)


def test_changed_expectations_and_unverified_legacy_runs_stand_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path)
    for name, value in [("first", 1), ("second", 2), ("old", 1), ("older", 1)]:
        case = make_case(expect={"reply_is_text": value})
        run = running.execute([case], ScriptedModel([say("OK")]), "v1", name)
        if name.startswith("old"):
            run.meta.pop("cases_sha256", None)
            run.save()
    path = tmp_path / "report.html"
    assert main(["history", "--out", str(path)]) == 0
    assert path.read_text().count("<section>") == 4
