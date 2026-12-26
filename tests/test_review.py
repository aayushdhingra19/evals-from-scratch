import http.client
import json
import threading

import pytest
from helpers import add, make_case, play, say

from evals import labels, runs
from evals.checks import grade
from evals.cli import build_parser, main
from evals.commands import review as command
from evals.review.server import Review, make_server
from evals.runs import Run, result_row
from tally import models

GROUP = ["Mia", "Sam", "Ana"]


def make_trace(number, **changes):
    case = make_case(id=f"missing-amount-{number}", scenario="missing amount", **changes)
    trace = play(case, add(90, GROUP), say("Recorded."))
    return trace, result_row(trace, grade(trace, case))


@pytest.fixture(autouse=True)
def label_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(labels, "LABELS", tmp_path / "labels")


@pytest.fixture
def site():
    pairs = [make_trace(n) for n in range(5)]
    review = Review([t for t, _ in pairs], [r for _, r in pairs], "mia", "run test")
    server = make_server(review, 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def call(server, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    if isinstance(body, dict):
        body = json.dumps(body)
        headers = {"Content-Type": "application/json", **(headers or {})}
    connection.request(method, path, body, headers or {})
    response = connection.getresponse()
    data = response.read()
    connection.close()
    if response.headers["Content-Type"].startswith("application/json"):
        data = json.loads(data)
    return response.status, data


def ids(server, query=""):
    return [row["id"] for row in call(server, "GET", f"/api/traces{query}")[1]["traces"]]


def test_the_page_is_served(site):
    status, page = call(site, "GET", "/")
    assert status == 200 and b"<html" in page
    assert b"innerHTML" not in page


def test_nothing_gives_the_answer_away_before_labelling(site):
    first = ids(site)[0]
    listing = call(site, "GET", "/api/traces")[1]
    view = call(site, "GET", f"/api/trace?id={first}")[1]
    assert view["revealed"] is None and view["label"] is None
    for hidden in ("missing amount", "missing-amount", "no_crash"):
        assert hidden not in json.dumps(view)
        assert hidden not in json.dumps(listing["traces"])
    assert listing["scenarios"] == ["missing amount"]


def test_the_view_shows_the_ledger_and_the_conversation(site):
    view = call(site, "GET", f"/api/trace?id={ids(site)[0]}")[1]
    assert view["me"] == "Mia" and view["people"] == GROUP
    assert view["ledger"]["before_debts"] == []
    assert {"from": "Sam", "to": "Mia", "amount": "30.00"} in view["ledger"]["after_debts"]
    assert view["ledger"]["added"][0]["amount"] == "90.00"
    assert view["turns"][0]["reply"] == "Recorded."


def test_labelling_saves_and_reveals(site):
    first = ids(site)[0]
    body = {"id": first, "passed": False, "critique": " wrong split "}
    status, answer = call(site, "POST", "/api/label", body)
    assert status == 200 and answer["labelled"] == 1 and answer["total"] == 5
    assert answer["trace"]["revealed"]["scenario"] == "missing amount"
    assert answer["trace"]["revealed"]["checks"] == {"passed": True, "failed": []}
    saved = list(labels.load_labels("mia").values())
    assert saved[0]["critique"] == "wrong split" and saved[0]["passed"] is False
    assert call(site, "GET", "/api/traces")[1]["traces"][0]["label"] is False
    call(site, "POST", "/api/label", {"id": first, "passed": True, "critique": ""})
    assert call(site, "GET", f"/api/trace?id={first}")[1]["label"]["passed"] is True
    assert labels.labellers() == ["mia"]


def test_a_sample_never_gives_the_answer_away():
    trace, row = make_trace(1)
    review = Review([trace], [row], "mia", "run test", sample=100)
    key = next(iter(review.traces))
    answer = review.label({"id": key, "passed": True})
    assert answer["labelled"] == 1 and answer["trace"]["revealed"] is None
    assert review.listing(scenario="something else")["traces"], "the scenario filter is off"
    for shown in (answer, review.view(key), review.listing()):
        for hidden in ("missing amount", "missing-amount", "no_crash"):
            assert hidden not in json.dumps(shown)

    everything = Review([trace], [row], "mia", "run test")
    assert everything.view(key)["revealed"]["scenario"] == "missing amount"


def test_other_peoples_labels_are_not_shown(site):
    first = ids(site)[0]
    trace_id = next(t for key, t in site.review.traces.items() if key == first).id
    labels.add_label("sam", trace_id, False, "secret opinion")
    assert "secret" not in json.dumps(call(site, "GET", f"/api/trace?id={first}")[1])
    assert call(site, "GET", "/api/traces")[1]["labelled"] == 0


def test_filters(site):
    every = ids(site)
    call(site, "POST", "/api/label", {"id": every[0], "passed": True, "critique": ""})
    call(site, "POST", "/api/label", {"id": every[1], "passed": False, "critique": "no"})
    assert ids(site, "?status=labelled") == every[:2]
    assert ids(site, "?status=unlabelled") == every[2:]
    assert ids(site, "?status=bad") == [every[1]]
    assert ids(site, "?scenario=missing+amount&skill=expenses&source=handwritten") == every
    assert ids(site, "?skill=balances") == []


@pytest.mark.parametrize(
    "body",
    [
        {"passed": False, "critique": "  "},
        {"passed": "yes", "critique": "x"},
        {"passed": True, "critique": 3},
        {"passed": True, "critique": "\ud800"},
    ],
)
def test_bad_labels_are_refused(site, body):
    status, answer = call(site, "POST", "/api/label", {"id": ids(site)[0], **body})
    assert status == 400 and answer["error"]
    assert labels.load_labels("mia") == {}


def test_unknown_ids_and_paths(site):
    assert call(site, "GET", "/api/trace?id=nope")[0] == 404
    assert call(site, "GET", "/../cli.py")[0] == 404
    assert call(site, "POST", "/api/label", {"id": "nope", "passed": True})[0] == 404
    assert call(site, "POST", "/api/label", {"id": ["x"], "passed": True})[0] == 404


def test_requests_from_elsewhere_are_refused(site):
    good = {"id": ids(site)[0], "passed": True, "critique": ""}
    host = f"127.0.0.1:{site.server_port}"
    assert call(site, "GET", "/api/traces", headers={"Host": "evil.example"})[0] == 403
    assert call(site, "GET", "/", headers={"Host": "127.0.0.1:1"})[0] == 403
    evil = {"Origin": "http://evil.example"}
    assert call(site, "POST", "/api/label", good, evil)[0] == 403
    plain = {"Content-Type": "text/plain"}
    assert call(site, "POST", "/api/label", json.dumps(good), plain)[0] == 415
    assert labels.load_labels("mia") == {}
    assert call(site, "POST", "/api/label", good, {"Origin": f"http://{host}"})[0] == 200
    local = {"Host": f"localhost:{site.server_port}"}
    assert call(site, "GET", "/api/traces", headers=local)[0] == 200


def test_broken_bodies(site):
    json_type = {"Content-Type": "application/json"}
    for body in ("{", "[1]", "\xff"):
        assert call(site, "POST", "/api/label", body, json_type)[0] == 400
    assert call(site, "POST", "/api/label", "x" * 100_000, json_type)[0] == 413


def test_a_failed_save_is_reported(site, monkeypatch, tmp_path):
    (tmp_path / "in-the-way").write_text("")
    monkeypatch.setattr(labels, "LABELS", tmp_path / "in-the-way")
    body = {"id": ids(site)[0], "passed": True, "critique": ""}
    status, answer = call(site, "POST", "/api/label", body)
    assert status == 500 and "could not be saved" in answer["error"]


def test_concurrent_posts_all_arrive(site):
    every = ids(site) * 8
    body = {"passed": False, "critique": "x" * 2000}
    threads = [
        threading.Thread(target=call, args=(site, "POST", "/api/label", {"id": i, **body}))
        for i in every
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(labels.label_file("mia").read_text(encoding="utf-8").splitlines()) == 40


def test_order_and_sample_are_the_same_for_everybody():
    traces = [make_trace(n)[0] for n in range(8)]
    mine = Review(traces, [], "mia", "x", sample=3)
    theirs = Review(list(reversed(traces)), [], "sam", "x", sample=3)
    assert list(mine.traces) == list(theirs.traces) and len(mine.traces) == 3
    assert [t.id for t in Review(traces, [], "mia", "x").traces.values()] != [t.id for t in traces]


def test_the_command_loads_runs_and_live_chats(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(models, "HOME", tmp_path / "tally")
    trace, row = make_trace(1)
    Run("first", {"started": "2026-01-01"}, [trace], [row]).save()
    parse = build_parser().parse_args
    review = command.load_review(parse(["review", "first", "--as", "mia"]))
    assert len(review.traces) == 1
    with pytest.raises(FileNotFoundError, match="tally chat"):
        command.load_review(parse(["review", "--live", "--as", "mia"]))
    (tmp_path / "tally").mkdir()
    line = json.dumps({**trace.to_dict(), "id": "live/1", "source": "real"})
    (tmp_path / "tally" / "traces.jsonl").write_text(line + "\n", encoding="utf-8")
    review = command.load_review(parse(["review", "--live", "--as", "mia"]))
    assert [t.id for t in review.traces.values()] == ["live/1"]


def test_the_command_refuses_wrong_input(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runs, "RUNS", tmp_path / "runs")
    Run("empty", {"started": "2026-01-01"}).save()
    assert main(["review", "nope", "--as", "mia"]) == 2
    assert main(["review", "empty", "--as", "mia"]) == 2
    assert main(["review", "empty", "--as", "../x"]) == 2
    assert main(["review", "empty", "--as", "mia", "--sample", "0"]) == 2
    with pytest.raises(SystemExit):
        main(["review", "--as", "mia"])
    with pytest.raises(SystemExit):
        main(["review", "empty", "--live", "--as", "mia"])
