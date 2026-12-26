import json
import random

import pytest

from evals import checks, judge, labels, runs
from evals.agreement import Table, Z, corrected, corrected_interval, kappa, wilson
from evals.cli import main
from evals.judge import Judge, add_verdict, input_id, split_of, verdict_file
from evals.runs import Run
from evals.traces import Trace
from tally import models
from tally.models import ScriptedModel

# --- the numbers ---


@pytest.mark.parametrize(
    ("hits", "n", "low", "high"),
    [  # Newcombe (1998), "Two-sided confidence intervals for the single proportion", method 3
        (81, 263, 0.2553, 0.3662),
        (15, 148, 0.0624, 0.1605),
        (0, 20, 0.0, 0.1611),
        (1, 29, 0.0061, 0.1718),
    ],
)
def test_wilson_against_published_values(hits, n, low, high):
    assert wilson(hits, n) == pytest.approx((low, high), abs=5e-5)


def test_wilson_ends_are_as_far_away_as_they_may_be():
    """Its definition: the shares p whose distance to the seen share is Z standard errors of p."""
    for hits, n in [(8, 10), (3, 40), (29, 30)]:
        for p in wilson(hits, n):
            assert abs(hits / n - p) == pytest.approx(Z * (p * (1 - p) / n) ** 0.5)


def test_table_counts_each_kind_of_pair():
    pairs = [(False, False)] * 1 + [(False, True)] * 2 + [(True, False)] * 3 + [(True, True)] * 4
    table = Table.of(pairs)
    assert (table.bad_fail, table.bad_pass, table.good_fail, table.good_pass) == (1, 2, 3, 4)
    assert (table.bad, table.good, table.total) == (3, 7, 10)
    assert table.agreement == 0.5


def test_kappa_by_hand():
    # The usual textbook example: 20 yes/yes, 5 yes/no, 10 no/yes, 15 no/no.
    # Agreement 0.7, by chance 0.5 * 0.6 + 0.5 * 0.4 = 0.5, so kappa = 0.2 / 0.5.
    table = Table(bad_fail=15, bad_pass=10, good_fail=5, good_pass=20)
    assert table.chance_agreement == pytest.approx(0.5)
    assert kappa(table) == pytest.approx(0.4)
    assert kappa(Table(3, 0, 0, 7)) == 1
    assert kappa(Table(0, 5, 5, 0)) == -1
    assert kappa(Table(0, 0, 0, 7)) is None


def test_corrected_by_hand():
    # 100 traces, 80 good. The judge passes 72 of the good (0.9) and 6 of the 20 bad (catches 0.7).
    assert corrected(0.78, good_passed=0.9, caught=0.7) == pytest.approx(0.8)
    assert corrected(0.78, good_passed=1, caught=1) == pytest.approx(0.78)
    assert corrected(0.99, good_passed=0.9, caught=0.7) == 1
    assert corrected(0.1, good_passed=0.9, caught=0.7) == 0


@pytest.mark.parametrize(("good_passed", "caught"), [(1, 0), (0.5, 0.5), (0.3, 0.4), (0.9, 0.15)])
def test_a_judge_that_guesses_is_not_corrected(good_passed, caught):
    assert corrected(0.8, good_passed, caught) is None


def simulate(rng, share_good, good_passed, caught, n):
    """What a judge with these error rates says about n traces: pairs of (really good, passed)."""
    pairs = []
    for _ in range(n):
        good = rng.random() < share_good
        pairs.append((good, rng.random() < (good_passed if good else 1 - caught)))
    return pairs


def test_correction_recovers_the_truth_from_traces_without_labels():
    rng = random.Random(2)
    table = Table.of(simulate(rng, 0.5, 0.9, 0.7, 40_000))  # another mix than the live traces
    live = [passed for _, passed in simulate(rng, 0.85, 0.9, 0.7, 40_000)]
    seen = sum(live) / len(live)
    assert seen == pytest.approx(0.81, abs=0.01)
    result = corrected(seen, table.good_pass / table.good, table.bad_fail / table.bad)
    assert result == pytest.approx(0.85, abs=0.01)


def test_correction_on_the_same_traces_gives_their_true_share():
    table = Table.of(simulate(random.Random(3), 0.7, 0.8, 0.6, 200))
    seen = (table.good_pass + table.bad_pass) / table.total
    rates = table.good_pass / table.good, table.bad_fail / table.bad
    assert corrected(seen, *rates) == pytest.approx(table.good / table.total)


def test_interval_covers_the_truth():
    rng = random.Random(4)
    covered = 0
    for seed in range(60):
        table = Table.of(simulate(rng, 0.6, 0.9, 0.8, 60))
        live = [passed for _, passed in simulate(rng, 0.8, 0.9, 0.8, 60)]
        low, high = corrected_interval(table, sum(live), len(live), seed)
        covered += low <= 0.8 <= high
    assert covered >= 54  # 57 expected, 53 or fewer has a probability of 3%


def test_interval_includes_the_uncertainty_of_both_rates():
    def width(table):
        low, high = corrected_interval(table, 750, 1000)
        return high - low

    precise = Table(bad_fail=800, bad_pass=200, good_fail=100, good_pass=900)
    assert width(Table(8, 2, 100, 900)) > 2 * width(precise)  # few bad traces
    assert width(Table(800, 200, 1, 9)) > 2 * width(precise)  # few good traces
    assert width(Table(5, 0, 0, 5)) > 0.2  # a perfect score on few traces is not certain
    assert corrected_interval(precise, 750, 1000) == corrected_interval(precise, 750, 1000)
    assert corrected_interval(Table(1, 9, 1, 9), 9, 10) == (0, 1)


# --- the command ---


def a_trace(run, case, crashed=False):
    ledger = {"me": "Mia", "people": ["Mia", "Sam"], "expenses": [], "next_number": 1}
    turns = [] if crashed else [{"user": f"say {case}", "steps": [], "reply": "ok", "seconds": 1}]
    return Trace(
        f"{run}/{case}", case, "expenses", "s", "plain", "handwritten", "m", "v1", "2026-01-01",
        ledger, turns, ledger, "ValueError: boom" if crashed else None,
    )  # fmt: skip


def a_result(trace, *failed):
    found = [{"check": name, "passed": False, "detail": f"{name} went wrong"} for name in failed]
    return {
        "trace_id": trace.id,
        "case_id": trace.case_id,
        "passed": not failed,
        "checks": [{"check": "no_crash", "passed": True, "detail": ""}, *found],
    }


@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(labels, "LABELS", tmp_path / "labels")
    monkeypatch.setattr(models, "HOME", tmp_path / "home")
    monkeypatch.setattr(checks, "STYLE", {"wording"}, raising=False)
    (tmp_path / "home").mkdir()


def judged(trace, passed, critique="because"):
    verdict = {True: "pass", False: "fail"}.get(passed)
    answer = {"critique": critique, "verdict": verdict}
    model = ScriptedModel([answer if verdict else "{"])
    model.name = "m"
    return Judge(model, "v1").judge(trace)


def save_run(name, rows, judge_name="v1-m"):
    """rows: case id -> (names of the failed checks, what the judge says)"""
    traces = [a_trace(name, case) for case in rows]
    results = [a_result(t, *rows[t.case_id][0]) for t in traces]
    Run(name, {"started": "2026"}, traces, results).save()
    for trace in traces:
        if rows[trace.case_id][1] != "skip":
            add_verdict(verdict_file(name, judge_name), judged(trace, rows[trace.case_id][1]))
    return traces


ROWS = {
    "caught": (["records"], False),
    "missed": (["records"], True),
    "kept": ([], True),
    "kept-too": ([], True),
    "wording": (["wording"], True),
    "wronged": ([], False),
    "garbled": ([], None),
    "waiting": ([], "skip"),
}


def test_judge_against_checks(folders, capsys):
    save_run("base", ROWS)
    assert main(["agree", "base", "--judge", "v1-m", "--split", "all"]) == 0
    out = capsys.readouterr().out
    assert "6 traces of 6 different cases" in out
    assert "left out: 1 not judged yet" in out
    assert "left out: 1 without a usable answer" in out
    assert "failures caught    50%  (1 of 2" in out
    assert "good ones passed   75%  (3 of 4" in out
    assert 'raw agreement      67%  (always saying "pass" would get 67%)' in out
    assert "only 2 truly bad" in out and "only 4 truly good" in out
    assert "the judge passes 67% of 6, corrected 67%" in out
    missed, wronged = out.split("The judge missed a failure: 1")[1].split("The judge failed")
    assert "base/missed" in missed and "records: records went wrong" in missed
    assert "base/wronged" in wronged and "because" in wronged


def test_live_traces_are_corrected_with_the_same_errors(folders, capsys):
    save_run("base", ROWS)
    live = [a_trace("live", f"c{i}") for i in range(4)]
    path = models.HOME / "traces.jsonl"
    path.write_text("".join(json.dumps(t.to_dict()) + "\n" for t in live), encoding="utf-8")
    for trace in live:
        add_verdict(verdict_file("live", "v1-m"), judged(trace, True))
    assert main(["agree", "base", "--judge", "v1-m", "--split", "all"]) == 0
    assert "live: the judge passes 100% of 4, corrected 100%" in capsys.readouterr().out
    assert main(["agree", "live", "--judge", "v1-m"]) == 2
    assert "need a run" in capsys.readouterr().err
    labels.add_label("mia", "live/c1", False, "rude")
    assert main(["agree", "live", "--judge", "v1-m", "--with", "mia"]) == 0
    out = capsys.readouterr().out
    assert "left out: 3 not labelled by mia" in out and "mia: rude" in out


def test_split_and_several_runs(folders, capsys):
    for name in ("one", "two"):
        save_run(name, ROWS)
    assert main(["agree", "one", "two", "one", "--judge", "v1-m", "--split", "all"]) == 0
    out = capsys.readouterr().out
    assert "12 traces of 6 different cases" in out and "less evidence" in out
    counts = []
    for split in ("dev", "test"):
        main(["agree", "one", "--judge", "v1-m", "--split", split])
        counts.append(int(capsys.readouterr().out.splitlines()[1].split()[0]))
    assert sum(counts) == 6
    main(["agree", "one", "--judge", "v1-m"])
    judged_dev = [c for c, (_, says) in ROWS.items() if split_of(c) == "dev" and says in (0, 1)]
    assert f"{len(judged_dev)} traces" in capsys.readouterr().out


def test_verdicts_on_a_changed_trace_or_prompt_do_not_count(folders, capsys, monkeypatch):
    traces = save_run("base", {"a": ([], True), "b": (["records"], False)})
    changed = a_trace("base", "a")
    changed.turns[0]["reply"] = "something else"
    Run("base", {}, [changed, traces[1]], [a_result(changed), a_result(traces[1], "x")]).save()
    main(["agree", "base", "--judge", "v1-m", "--split", "all"])
    assert "1 traces of 1" in capsys.readouterr().out
    prompt = judge.load_judge_prompt("v1")
    edited = judge.JudgePrompt("v1", prompt.fields, prompt.system + " Be strict.")
    assert input_id(edited, changed) != input_id(prompt, changed)


def test_crashed_traces_are_left_out(folders, capsys):
    crashed = a_trace("base", "boom", crashed=True)
    fine = a_trace("base", "fine")
    Run("base", {}, [crashed, fine], [a_result(crashed, "no_crash"), a_result(fine)]).save()
    add_verdict(verdict_file("base", "v1-m"), judged(fine, True))
    assert main(["agree", "base", "--judge", "v1-m", "--split", "all"]) == 0
    out = capsys.readouterr().out
    assert "left out: 1 crashed" in out and "failures caught      -  (there are none)" in out
    assert "Cannot be corrected" in out


def test_a_failure_of_wording_alone_is_explained(folders, capsys):
    save_run("base", {"a": (["wording"], False), "b": (["records", "wording"], True)})
    main(["agree", "base", "--judge", "v1-m", "--split", "all"])
    missed, wronged = capsys.readouterr().out.split("The judge failed a good one: 1")
    assert "checks: records: records went wrong\n" in missed
    assert "checks: only the wording is wrong: wording: wording went wrong" in wronged


def test_a_judge_that_always_passes_is_called_out(folders, capsys):
    save_run("base", {"a": (["records"], True), "b": ([], True), "c": ([], True)})
    main(["agree", "base", "--judge", "v1-m", "--split", "all"])
    assert "hardly better than guessing" in capsys.readouterr().out


def test_two_people(folders, capsys):
    for case, mia, sam in [("a", 1, 1), ("b", 1, 0), ("c", 0, 0), ("d", 1, 1), ("e", 1, None)]:
        labels.add_label("mia", f"base/{case}", bool(mia), "")
        if sam is not None:
            labels.add_label("sam", f"base/{case}", bool(sam), "sam says so")
    labels.add_label("sam", "other/a", True)
    labels.add_label("mia", "other/a", False)
    assert main(["agree", "base", "--person", "mia", "--with", "sam"]) == 0
    out = capsys.readouterr().out
    assert "left out: 1 not labelled by sam" in out and "labelled by mia" not in out
    assert "4 traces of 4" in out and "agreement          75%  (50% by chance)" in out
    assert "Cohen's kappa     0.50" in out
    assert "Good only for mia: 1\n  base/b\n    mia: -\n    sam: sam says so" in out
    assert main(["agree", "--person", "mia", "--with", "sam"]) == 0
    assert "5 traces of 4" in capsys.readouterr().out


def test_a_person_can_be_compared_with_the_checks(folders, capsys):
    save_run("base", {"a": (["records"], "skip"), "b": ([], "skip")})
    labels.add_label("mia", "base/a", False)
    labels.add_label("mia", "base/b", True)
    assert main(["agree", "base", "--person", "mia"]) == 0
    assert "agreement         100%" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["base", "--judge", "v1-other"], "evals judge base --version v1 --model other"),
        (["base", "--judge", "nope"], "write <prompt>-<model>"),
        (["nope", "--judge", "v1-m"], "no finished run"),
        (["--judge", "v1-m"], "name the run"),
        (["--judge", "v1-m", "--with", "mia"], "name the run"),
        (["base", "--judge", "v1-m", "--with", "sam"], "no labels by 'sam'; there are: mia"),
        (["--person", "mia"], "need a run"),
        (["--person", "mia", "--with", "mia"], "two different"),
    ],
)
def test_mistakes_are_explained(folders, capsys, arguments, message):
    save_run("base", {"a": ([], True)})
    labels.add_label("mia", "base/a", True)
    assert main(["agree", *arguments]) == 2
    assert message in capsys.readouterr().err


def test_nothing_in_common(folders, capsys):
    save_run("base", {"a": ([], True)})
    labels.add_label("mia", "elsewhere/a", True)
    arguments = ["agree", "base", "--judge", "v1-m", "--with", "mia", "--split", "all"]
    assert main(arguments) == 0
    out = capsys.readouterr().out
    assert "0 traces" in out and "1 not labelled by mia" in out
