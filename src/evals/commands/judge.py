"""Let a language model judge the traces of a run."""

from __future__ import annotations

import argparse
import sys
import time

from evals.judge import (
    LIVE,
    Judge,
    add_verdict,
    applicable,
    judge_name,
    load_judge_prompt,
    load_traces,
    load_verdicts,
    prompt_versions,
    verdict_file,
)
from tally.models import MODELS, LocalModel

HELP = "let a language model judge the traces of a run (continues where it was stopped)"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "name", metavar="RUN", help=f"name of a run, or {LIVE!r} for your own chats with Tally"
    )
    parser.add_argument("--version", default="v2", choices=prompt_versions(), help="of the prompt")
    parser.add_argument("--model", default="qwen3.5-9b", choices=list(MODELS))
    parser.add_argument(
        "--split",
        default="dev",
        choices=["dev", "test", "all"],
        help="improve the prompt on dev, use test only for the final measurement (default: dev)",
    )
    parser.add_argument("--limit", type=int, metavar="N", help="judge at most N more traces")


def run(args: argparse.Namespace) -> int:
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit must be at least 1")
    path = verdict_file(args.name, judge_name(args.version, args.model))
    traces = [
        trace
        for trace in load_traces(args.name, args.split)
        if not trace.error and applicable(args.version, trace)
    ]
    if not traces:
        raise ValueError(f"there is nothing to judge in {args.name} (split {args.split})")
    done = load_verdicts(path, load_judge_prompt(args.version), traces)
    todo = [trace for trace in traces if trace.id not in done][: args.limit]
    if done:
        print(f"{len(done)} of {len(traces)} traces are judged already", file=sys.stderr)
    if todo:
        judge = Judge(LocalModel(MODELS[args.model]), args.version)
        started = time.perf_counter()
        for number, trace in enumerate(todo, 1):
            row = judge.judge(trace)
            add_verdict(path, row)
            done[trace.id] = row
            elapsed = time.perf_counter() - started
            left = elapsed / number * (len(todo) - number)
            print(
                f"[{number}/{len(todo)}] {trace.id}  {_word(row)}  "
                f"({_clock(elapsed)}, about {_clock(left)} left)",
                file=sys.stderr,
            )
    words = [_word(row) for row in done.values()]
    print(f"{path}: {words.count('pass')} pass, {words.count('fail')} fail", end="")
    unusable = words.count("no answer")
    print(f", {unusable} without a usable answer" if unusable else "")
    return 0


def _word(row: dict) -> str:
    return {True: "pass", False: "fail", None: "no answer"}[row["passed"]]


def _clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"
