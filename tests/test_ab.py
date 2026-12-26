from tally.experiments import assign


def test_stable_balanced_independent_assignments():
    pairs = [(assign(str(i), "one"), assign(str(i), "two")) for i in range(5000)]
    assert [a for a, _ in pairs] == [assign(str(i), "one") for i in range(5000)]
    for a in "AB":
        for b in "AB":
            assert 1100 < pairs.count((a, b)) < 1400


def test_chat_experiment(tmp_path, monkeypatch):
    from helpers import say

    from evals.cases import read_jsonl
    from evals.traces import Trace
    from tally import assistant, cli
    from tally.models import ScriptedModel

    monkeypatch.setattr(cli, "HOME", tmp_path)
    monkeypatch.setattr(cli, "LocalModel", lambda _: ScriptedModel([say("Hello")]))
    monkeypatch.setattr(assistant, "load_prompt", lambda version: version)
    for i in range(10):
        inputs = iter(["Hi", ""])
        monkeypatch.setattr("builtins.input", lambda _, inputs=inputs: next(inputs))
        assert (
            cli.main(
                [
                    "chat",
                    "--ledger",
                    str(tmp_path / str(i)),
                    "--people",
                    "Sam",
                    "--me",
                    "Mia",
                    "--experiment",
                    "demo",
                    "--user",
                    str(i),
                ]
            )
            == 0
        )
    traces = [Trace(**row) for row in read_jsonl(tmp_path / "traces.jsonl")]
    assert {t.prompt for t in traces} == {"v1", "v2"}
    for i, t in enumerate(traces):
        assert t.experiment == "demo" and t.user == str(i)
        assert t.variant == assign(str(i), "demo")
        assert t.prompt == {"A": "v1", "B": "v2"}[t.variant]


def test_analysis_counts_first_answer_per_user(tmp_path, capsys):
    from evals.cases import write_jsonl
    from evals.cli import main

    path = tmp_path / "traces.jsonl"
    users = {assign(str(i), "demo"): str(i) for i in range(50)}

    def row(group, bad):
        return dict(
            experiment="demo",
            user=users[group],
            variant=group,
            prompt={"A": "v1", "B": "v2"}[group],
            turns=[dict(reply="ok", steps=[dict(error="oops")] if bad else [])],
        )

    write_jsonl(path, [{}, row("A", True), row("B", False), row("A", False)])
    assert main(["ab", "demo", "--traces", str(path)]) == 0
    out = capsys.readouterr().out
    assert "A: 0/1" in out and "B: 1/1" in out and "95%" in out


def test_simulated_power_and_false_positives():
    from evals.experiments import simulate, users_per_arm

    assert 1550 < users_per_arm(0.05) < 1600
    assert 380 < users_per_arm(0.10) < 400
    for lift in (0.05, 0.10):
        assert 0.035 < simulate(users_per_arm(lift), 0, 5000) <= 0.05
    assert 0.76 < simulate(400, 0.10, 2000) < 0.84


def test_crash_and_both_fallbacks_count_as_unsuccessful():
    from evals.experiments import outcomes
    from tally.assistant import GAVE_UP, GAVE_UP_CHANGED
    from tally.experiments import PROMPTS

    rows = []
    for user, reply in zip(
        ("u1", "u2", "u3", "u4"),
        ("", GAVE_UP, GAVE_UP_CHANGED, "Sorry, I could not verify my reply."),
        strict=True,
    ):
        group = assign(user, "demo")
        rows.append(
            dict(
                user=user,
                experiment="demo",
                variant=group,
                prompt=PROMPTS[group],
                turns=[dict(reply=reply, steps=[])],
            )
        )
    groups = outcomes(rows, "demo")
    assert groups["A"] + groups["B"] == [False] * 4
