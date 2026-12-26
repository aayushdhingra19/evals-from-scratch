import pytest
from helpers import make_case, play, say

from evals import comparing, runs
from evals.checks import grade
from evals.cli import main
from evals.runs import Run, result_row


@pytest.mark.parametrize(
    ("fixed", "broken", "p"),
    [
        (0, 0, 1.0),
        (1, 0, 1.0),  # 2 * 1/2
        (5, 0, 0.0625),  # 2 * 1/32
        (0, 6, 0.03125),  # 2 * 1/64
        (8, 1, 0.0390625),  # 2 * (1 + 9) / 512
        (3, 3, 1.0),  # capped
    ],
)
def test_mcnemar(fixed, broken, p):
    assert comparing.mcnemar_p(fixed, broken) == p


def test_bootstrap_interval():
    assert comparing.bootstrap_interval([1, 1, 1]) == (1.0, 1.0)
    assert comparing.bootstrap_interval([0, 0]) == (0.0, 0.0)
    # The mean of two drawn values is 0, 0.5 or 1 with chances 1/4, 1/2, 1/4.
    assert comparing.bootstrap_interval([1, 0]) == (0.0, 1.0)
    diffs = [1] * 10 + [0] * 30
    low, high = comparing.bootstrap_interval(diffs)
    # normal approximation: 0.25 +- 1.96 * sqrt(0.25 * 0.75 / 40) = 0.116 .. 0.384
    assert low == pytest.approx(0.125, abs=0.03) and high == pytest.approx(0.40, abs=0.03)
    assert comparing.bootstrap_interval(diffs) == (low, high)


def save(name, replies, meta=None, turns=None):
    """A run where the case ids are the keys; an empty reply fails, None crashes."""
    traces, rows = [], []
    for case_id, reply in replies.items():
        case = make_case(id=case_id, turns=(turns or {}).get(case_id, ["hello"]))
        trace = play(case, *([] if reply is None else [say(reply)] * len(case.turns)))
        traces.append(trace)
        rows.append(result_row(trace, grade(trace, case)))
    Run(name, {"model": "m", "prompt": "v1", **(meta or {})}, traces, rows).save()


@pytest.fixture(autouse=True)
def runs_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path)


def test_compare(capsys):
    save("old", {"a": "", "b": "ok", "c": "ok", "d": "ok", "gone": "ok", "edited": "ok"})
    save(
        "new",
        {"a": "ok", "b": "", "c": None, "d": "ok", "added": "ok", "edited": "ok"},
        meta={"model": "other"},
        turns={"edited": ["bye"]},
    )
    assert main(["compare", "old", "new"]) == 0
    out = capsys.readouterr().out
    assert "model: m -> other" in out.split("\n\n")[0]
    assert "4 cases in both runs" in out
    assert "only in old: gone" in out and "only in new: added" in out
    assert "conversation differs: edited" in out
    assert "75%" in out and "50%" in out and "-25.0 points" in out
    assert "p = 1.00" in out and "could be chance" in out
    fixed, broken = out.split("Broken (")
    assert "Fixed (1)" in fixed and "The reply is empty." in fixed
    assert "b" in broken and "c" in broken and "AssertionError" in broken
    assert max(map(len, out.splitlines())) <= 100


def test_a_crash_in_the_second_message_is_still_compared(capsys):
    save("old", {"a": "ok"}, turns={"a": ["one", "two"]})
    crashed = play(make_case(id="a", turns=["one", "two"]), say("x"))
    Run("new", {}, [crashed], [result_row(crashed, grade(crashed, make_case()))]).save()
    assert main(["compare", "old", "new"]) == 0
    assert "1 case in both runs" in capsys.readouterr().out


@pytest.mark.parametrize(("limit", "code"), [("25", 0), ("24.9", 1), ("0", 1)])
def test_max_drop(limit, code):
    save("old", dict.fromkeys("abcd", "ok"))
    save("new", {**dict.fromkeys("abc", "ok"), "d": ""})
    assert main(["compare", "old", "new", "--max-drop", limit]) == code


def test_nothing_in_common(capsys):
    save("old", {"a": "ok"})
    save("new", {"b": "ok"})
    assert main(["compare", "old", "new", "--max-drop", "5"]) == 2
    assert "only in old: a" in capsys.readouterr().out
    assert main(["compare", "old", "nope"]) == 2


def test_ledgers_stay_the_same_when_a_field_is_added_later():
    from evals.comparing import same_ledger
    from tally.ledger import Ledger

    new = Ledger("Mia", ["Mia", "Sam"]).to_dict()
    old = {key: value for key, value in new.items() if key != "next_number"}  # has a default
    assert old != new and same_ledger(old, new)
    assert not same_ledger(old, {**new, "people": ["Mia", "Ana"]})
