import subprocess
import sys

import pytest
from helpers import add, make_case, play, say

from evals import cases, cli, commands, labels, runs
from evals.checks import CHECKS, check, grade
from evals.cli import main
from evals.runs import Run, load_run, result_row, run_names

GROUP = ["Mia", "Sam", "Ana"]


def failed(trace, case):
    return {result.check for result in grade(trace, case) if not result.passed}


def test_record_keeps_both_states():
    case = make_case(expenses=[{"description": "x", "amount": 9, "paid_by": "Sam",
                                "split": [{"name": "Mia"}, {"name": "Sam"}]}])  # fmt: skip
    trace = play(case, add(90, GROUP), say("Done."))
    assert len(trace.before["expenses"]) == 1
    assert [e["cents"] for e in trace.new_expenses] == [9000]
    assert trace.reply == "Done." and trace.steps[0]["tool"] == "add_expense"
    assert failed(trace, case) == set()


def test_crash_is_a_failed_result():
    case = make_case()
    trace = play(case)  # the model has nothing to say
    assert "AssertionError" in trace.error
    assert failed(trace, case) == {"no_crash"}


@pytest.mark.parametrize(
    ("reply", "name"),
    [
        ("The id is exp_0b5b105f.", "no_internal_ids"),
        ("  ", "reply_is_text"),
        ('{"tool": 1}', "reply_is_text"),
    ],
)
def test_generic_checks_catch(reply, name):
    case = make_case()
    assert failed(play(case, say(reply)), case) == {name}


def test_generic_checks_look_at_every_turn():
    case = make_case(turns=["a", "b"])
    assert failed(play(case, say("exp_0b5b105f"), say("fine")), case) == {"no_internal_ids"}


def test_checks_get_their_value_and_unknown_checks_stop():
    @check
    def says(trace, case, value):
        return None if value in trace.reply else f"{value} is missing"

    try:
        case = make_case(expect={"says": "30"})
        assert failed(play(case, say("30 each")), case) == set()
        assert failed(play(case, say("done")), case) == {"says"}
    finally:
        del CHECKS["says"]
    case = make_case(expect={"tpyo": 1})
    with pytest.raises(ValueError, match="tpyo"):
        grade(play(case, say("x")), case)


def test_runs_are_saved_and_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path)
    case = make_case()
    trace = play(case, say("ok — é"))
    row = result_row(trace, grade(trace, case))
    Run("b-first", {"started": "2026-01-01"}, [trace], [row]).save()
    Run("a-second", {"started": "2026-01-02"}, [trace], [row]).save()
    assert run_names() == ["b-first", "a-second"]
    assert load_run("b-first").traces == [trace]
    assert load_run("b-first").results[0]["passed"] is True
    with pytest.raises(FileNotFoundError, match="b-first"):
        load_run("nope")
    with pytest.raises(ValueError):
        load_run("../x")


def test_no_run_is_called_like_the_chats():
    """The traces of `tally chat` have ids such as live/20260101-120000."""
    with pytest.raises(ValueError, match="tally chat"):
        runs.check_name("live")
    assert runs.check_name("live-2") == "live-2"


def test_newest_label_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(labels, "LABELS", tmp_path)
    labels.add_label("mia", "r/1", True)
    labels.add_label("mia", "r/1", False, " wrong amount ")
    assert labels.load_labels("mia")["r/1"]["critique"] == "wrong amount"
    assert labels.load_labels("mia")["r/1"]["passed"] is False
    assert labels.load_labels("sam") == {} and labels.labellers() == ["mia"]
    with pytest.raises(ValueError):
        labels.label_file("../mia")


def test_a_label_file_without_a_last_line_break_is_not_damaged(tmp_path, monkeypatch):
    monkeypatch.setattr(labels, "LABELS", tmp_path)
    labels.add_label("mia", "r/1", True)
    path = labels.label_file("mia")
    path.write_text(path.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
    labels.add_label("mia", "r/2", True)
    assert set(labels.load_labels("mia")) == {"r/1", "r/2"}


def test_the_checks_of_all_suites_are_loaded(tmp_path, monkeypatch):
    """A check with always=True counts for every trace, whichever suite is being run."""
    for skill in ("one", "two"):
        (tmp_path / skill).mkdir()
        (tmp_path / skill / "cases.jsonl").write_text("", encoding="utf-8")
    (tmp_path / "two" / "checks.py").write_text("", encoding="utf-8")
    loaded = []
    monkeypatch.setattr(cases, "SUITES", tmp_path)
    monkeypatch.setattr(cases.importlib, "import_module", loaded.append)
    assert cases.load_cases(["one"]) == []
    assert loaded == ["evals.suites.two.checks"]


def test_all_suites_are_valid():
    for case in cases.load_cases():
        case.ledger()
        assert set(case.expect) <= set(CHECKS), case.id


def test_cases_need_text_and_a_known_source():
    with pytest.raises(ValueError):
        make_case(turns=[" "])
    with pytest.raises(ValueError):
        make_case(source="guess")


@pytest.mark.parametrize("lines", [1, 20_000])
def test_a_reader_that_stops_early_is_not_an_error(lines):
    """`evals show r | head -1`: head closes the pipe while there is still something to print."""
    code = (
        "import sys; from evals import cli; from evals.commands import cases as c; "
        f"c.run = lambda args: print('x\\n' * {lines}) or 0; "
        "sys.stdin.readline(); sys.exit(cli.main(['cases']))"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    process.stdout.close()
    process.stdin.write("go\n")
    process.stdin.close()
    assert process.stderr.read() == ""
    process.stderr.close()
    assert process.wait(timeout=30) == cli.PIPE_CLOSED


def test_cli(capsys):
    assert main(["cases"]) == 0
    assert "cases" in capsys.readouterr().out
    assert main(["cases", "--skill", "nope"]) == 2


def test_a_command_may_have_an_argument_called_run(tmp_path, monkeypatch, capsys):
    (tmp_path / "sort_of.py").write_text(
        "HELP = 'for this test'\n"
        "def add_arguments(parser): parser.add_argument('run')\n"
        "def run(args): print('got', args.run); return 0\n"
    )
    monkeypatch.setattr(commands, "__path__", [*commands.__path__, str(tmp_path)])
    assert main(["sort_of", "first"]) == 0
    assert "got first" in capsys.readouterr().out
