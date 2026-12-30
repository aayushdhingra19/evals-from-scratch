"""Read traces in the browser and label them good or bad."""

from __future__ import annotations

import argparse

from evals.cases import read_jsonl
from evals.labels import label_file
from evals.review.server import Review, make_server
from evals.runs import load_run
from evals.traces import Trace
from tally import models

HELP = "read traces in the browser and label them good or bad"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("run_name", metavar="RUN", nargs="?", help="the run to read")
    what.add_argument("--live", action="store_true", help="read your own chats with Tally instead")
    parser.add_argument("--as", dest="person", metavar="NAME", required=True, help="your name")
    parser.add_argument(
        "--questions", action="store_true", help="review questions separately under NAME-questions"
    )
    parser.add_argument("--port", type=int, default=8020, help="default: 8020")
    parser.add_argument(
        "--sample",
        type=int,
        metavar="N",
        help="only N traces, the same ones for everybody; hides the results of the checks",
    )


def load_review(args: argparse.Namespace) -> Review:
    if args.sample is not None and args.sample < 1:
        raise ValueError("--sample needs a number of at least 1")
    if args.live:
        log = models.HOME / "traces.jsonl"
        if not log.exists():
            raise FileNotFoundError(f"no chats in {log} yet. Talk to Tally first: tally chat")
        traces, results, title = [Trace(**row) for row in read_jsonl(log)], [], "your chats"
    else:
        run = load_run(args.run_name)
        traces, results, title = run.traces, run.results, f"run {run.name}"
    if not traces:
        raise ValueError(f"there are no traces in {title}")
    person = args.person
    if getattr(args, "questions", False):
        from evals.judge import applicable

        traces = [t for t in traces if applicable("questions", t)]
        if not traces:
            raise ValueError("No clarification questions to review.")
        person = person.removesuffix("-questions") + "-questions"
        title += " (question quality)"
        results = []
    return Review(traces, results, person, title, args.sample)


def run(args: argparse.Namespace) -> int:
    review = load_review(args)
    try:
        server = make_server(review, args.port)
    except (OSError, OverflowError) as error:
        raise ValueError(f"cannot use port {args.port} ({error}). Try --port 0") from None
    listing = review.listing()
    print(f"{review.title}: {listing['total']} to read, {listing['labelled']} labelled already.")
    print(f"Open http://127.0.0.1:{server.server_port}  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
    listing = review.listing()
    print(f"{listing['labelled']} of {listing['total']} labelled, in {label_file(review.person)}")
    return 0
