"""A small web server for one person on their own computer: the page and a JSON API.

The scenario of a trace and the results of its checks would give the answer away, so they are
only sent once the person has labelled the trace (only a filter by scenario tells it earlier). In a
sample, which several people label one after
the other, they are never sent. Review the run without a sample to see them.

    GET  /                  the page
    GET  /api/traces        ids and labels, filtered by skill, scenario, source and status
    GET  /api/trace?id=     one trace
    POST /api/label         {"id", "passed", "critique"}
"""

from __future__ import annotations

import hashlib
import json
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from urllib.parse import parse_qs, urlsplit

from evals.labels import add_label, label_file, load_labels
from evals.traces import Trace
from tally.ledger import Ledger, format_amount

MAX_BODY = 64 * 1024


class Refused(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status = status


def public_id(trace_id: str) -> str:
    """The id the browser sees. Case ids often name the scenario, so they are hidden in a hash."""
    return hashlib.sha256(trace_id.encode()).hexdigest()[:16]


def _expense(expense: dict) -> dict:
    return {
        "description": expense["description"],
        "amount": format_amount(expense["cents"]),
        "paid_by": expense["paid_by"],
        "shares": {name: format_amount(share) for name, share in expense["shares"].items()},
    }


def _debts(ledger: dict) -> list[dict]:
    return [
        {"from": debtor, "to": creditor, "amount": format_amount(cents)}
        for debtor, creditor, cents in Ledger.from_dict(ledger).debts()
    ]


def ledger_changes(before: dict, after: dict) -> dict:
    old = {expense["id"]: expense for expense in before["expenses"]}
    new = {expense["id"]: expense for expense in after["expenses"]}
    return {
        "before_debts": _debts(before),
        "after_debts": _debts(after),
        "expenses_before": [_expense(e) for e in old.values()],
        "added": [_expense(e) for key, e in new.items() if key not in old],
        "removed": [_expense(e) for key, e in old.items() if key not in new],
        "changed": [
            {"before": _expense(old[key]), "after": _expense(e)}
            for key, e in new.items()
            if key in old and old[key] != e
        ],
    }


class Review:
    """The traces one person labels, in the order everybody gets them."""

    def __init__(
        self,
        traces: list[Trace],
        results: list[dict],
        person: str,
        title: str,
        sample: int | None = None,
    ):
        label_file(person)  # refuses a bad name before anything starts
        keyed = {public_id(trace.id): trace for trace in traces}
        self.traces = {key: keyed[key] for key in sorted(keyed)[:sample]}
        self.results = {row["trace_id"]: row for row in results}
        self.person = person
        self.title = title
        self.blind = sample is not None
        self.lock = threading.Lock()

    def labels(self) -> dict[str, dict]:
        with self.lock:
            return load_labels(self.person)

    def _labelled(self, labels: dict) -> int:
        return sum(trace.id in labels for trace in self.traces.values())

    def listing(self, skill: str = "", scenario: str = "", source: str = "", status: str = ""):
        labels = self.labels()
        if self.blind:
            scenario = ""  # filtering by it would tell the scenario of a trace
        rows = []
        for key, trace in self.traces.items():
            label = labels.get(trace.id)
            passed = label["passed"] if label else None
            wanted = {
                "": True,
                "labelled": passed is not None,
                "unlabelled": passed is None,
                "bad": passed is False,
            }.get(status, True)
            if (
                wanted
                and skill in ("", trace.skill)
                and scenario in ("", trace.scenario)
                and source in ("", trace.source)
            ):
                rows.append({"id": key, "label": passed})
        everything = self.traces.values()
        return {
            "person": self.person,
            "title": self.title,
            "total": len(self.traces),
            "labelled": self._labelled(labels),
            "skills": sorted({t.skill for t in everything}),
            "scenarios": [] if self.blind else sorted({t.scenario for t in everything}),
            "sources": sorted({t.source for t in everything}),
            "traces": rows,
        }

    def _find(self, key: object) -> Trace:
        trace = self.traces.get(key) if isinstance(key, str) else None
        if trace is None:
            raise Refused(HTTPStatus.NOT_FOUND, "There is no such trace.")
        return trace

    def _revealed(self, trace: Trace) -> dict:
        row = self.results.get(trace.id)
        checks = None
        if row:
            failed = [
                {"check": c["check"], "detail": c["detail"]}
                for c in row["checks"]
                if not c["passed"]
            ]
            checks = {"passed": row["passed"], "failed": failed}
        return {"case": trace.case_id, "scenario": trace.scenario, "checks": checks}

    def view(self, key: object) -> dict:
        trace = self._find(key)
        label = self.labels().get(trace.id)
        if label:
            label = {name: label.get(name) for name in ("passed", "critique", "at")}
        return {
            "id": key,
            "skill": trace.skill,
            "persona": trace.persona,
            "source": trace.source,
            "prompt": trace.prompt,
            "model": trace.model,
            "me": trace.me,
            "people": trace.people,
            "turns": trace.turns,
            "error": trace.error,
            "ledger": ledger_changes(trace.before, trace.after),
            "label": label,
            "revealed": self._revealed(trace) if label and not self.blind else None,
        }

    def label(self, request: dict) -> dict:
        trace = self._find(request.get("id"))
        passed, critique = request.get("passed"), request.get("critique", "")
        if not isinstance(passed, bool) or not isinstance(critique, str):
            raise Refused(HTTPStatus.BAD_REQUEST, "A label is good or bad, with a text.")
        if not passed and not critique.strip():
            raise Refused(HTTPStatus.BAD_REQUEST, "Say in one sentence what went wrong.")
        try:
            critique.encode()
        except UnicodeEncodeError:
            raise Refused(HTTPStatus.BAD_REQUEST, "The text has a broken character.") from None
        try:
            with self.lock:
                add_label(self.person, trace.id, passed, critique)
        except OSError as error:
            raise Refused(
                HTTPStatus.INTERNAL_SERVER_ERROR, f"The label could not be saved: {error}"
            ) from None
        return {
            "trace": self.view(request["id"]),
            "total": len(self.traces),
            "labelled": self._labelled(self.labels()),
        }


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # a request that never finishes must not hold its thread for ever

    def log_message(self, format: str, *args: object) -> None:
        pass

    def _send(self, status: int, body: bytes, kind: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; img-src data:; "
            "frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data: dict, status: int = HTTPStatus.OK) -> None:
        self._send(status, json.dumps(data).encode(), "application/json")

    def _check_host(self) -> None:
        """Refuse other names for this computer, which a hostile web site can point here."""
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            raise Refused(HTTPStatus.FORBIDDEN, "Open the page at the address that was printed.")

    def _body(self) -> dict:
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers.get('Host')}":
            raise Refused(HTTPStatus.FORBIDDEN, "Another web site may not save labels.")
        if self.headers.get_content_type() != "application/json":
            raise Refused(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "Send application/json.")
        length = self.headers.get("Content-Length", "")
        if not length.isdigit():
            raise Refused(HTTPStatus.BAD_REQUEST, "The length of the request is missing.")
        if int(length) > MAX_BODY:
            self._drain(int(length))
            raise Refused(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "The text is too long.")
        try:
            data = json.loads(self.rfile.read(int(length)).decode())
        except (ValueError, RecursionError):
            raise Refused(HTTPStatus.BAD_REQUEST, "The request is not JSON.") from None
        if not isinstance(data, dict):
            raise Refused(HTTPStatus.BAD_REQUEST, "The request is not a JSON object.")
        return data

    def _drain(self, length: int) -> None:
        """Read what is being sent, or the browser never gets to see the answer."""
        left = min(length, 16 * MAX_BODY)
        while left > 0 and (block := self.rfile.read(min(left, MAX_BODY))):
            left -= len(block)

    def do_GET(self) -> None:
        review: Review = self.server.review
        url = urlsplit(self.path)
        query = {name: values[0] for name, values in parse_qs(url.query).items()}
        try:
            self._check_host()
            if url.path == "/":
                page = resources.files("evals.review") / "page.html"
                self._send(HTTPStatus.OK, page.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/traces":
                names = ("skill", "scenario", "source", "status")
                self._json(review.listing(**{n: query.get(n, "") for n in names}))
            elif url.path == "/api/trace":
                self._json(review.view(query.get("id")))
            else:
                raise Refused(HTTPStatus.NOT_FOUND, "There is no such page.")
        except Refused as refused:
            self._json({"error": str(refused)}, refused.status)
        except ValueError as error:  # e.g. a label file that was edited by hand
            self._json({"error": str(error)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        try:
            self._check_host()
            if self.path != "/api/label":
                raise Refused(HTTPStatus.NOT_FOUND, "There is no such page.")
            self._json(self.server.review.label(self._body()))
        except Refused as refused:
            self._json({"error": str(refused)}, refused.status)
        except ValueError as error:
            self._json({"error": str(error)}, HTTPStatus.INTERNAL_SERVER_ERROR)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, review: Review, port: int):
        self.review = review
        super().__init__(("127.0.0.1", port), Handler)


def make_server(review: Review, port: int) -> Server:
    return Server(review, port)
