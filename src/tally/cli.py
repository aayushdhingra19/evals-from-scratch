"""`tally download` and `tally chat`."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from tally.assistant import DEFAULT_PROMPT, Assistant
from tally.experiments import PROMPTS, assign
from tally.ledger import Ledger, LedgerError
from tally.models import HOME, MODELS, LocalModel, TooLong, download

DEFAULT_MODEL = "gemma-4-e2b"


def _download(args: argparse.Namespace) -> int:
    for name in args.model or [DEFAULT_MODEL]:
        print(download(MODELS[name]))
    return 0


def _load_ledger(path: Path, me: str | None, people: str | None) -> Ledger:
    if path.exists():
        if me or people:
            raise LedgerError(f"{path} exists already. Leave out --me and --people to use it.")
        try:
            return Ledger.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, TypeError, AttributeError, KeyError) as error:
            raise LedgerError(f"{path} is damaged ({error}). Repair or move it.") from None
    if not me or not people:
        raise LedgerError("For a new ledger, say who is in it: --me Mia --people Mia,Sam,Ana")
    me, names = me.strip(), [name.strip() for name in people.split(",")]
    listed = next((name for name in names if name.lower() == me.lower()), None)
    return Ledger(listed or me, names if listed else [me, *names])


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def _public(text: str) -> str:
    return re.sub(r"\b[a-z]{2,5}_[0-9a-f]{8}\b", "that entry", text, flags=re.I)


def _talk(assistant: Assistant, path: Path, trace: bool) -> None:
    """Answer messages until an empty line. The ledger is saved whatever happens."""
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not text:
            return
        try:
            turn = assistant.send(text.encode("utf-8", "replace").decode())
        finally:
            _save(path, json.dumps(assistant.ledger.to_dict(), indent=2, ensure_ascii=False) + "\n")
        for step in turn["steps"] if trace else []:
            print("  ", _public(json.dumps(step, ensure_ascii=False)))
        print(_public(turn["reply"]))


def _chat(args: argparse.Namespace) -> int:
    path = Path(args.ledger)
    ledger = _load_ledger(path, args.me, args.people)
    before = ledger.to_dict()
    experiment = {}
    prompt = args.prompt
    if args.experiment is not None:
        user = args.user if args.user is not None else ledger.me
        if not user.strip() or not args.experiment.strip():
            raise LedgerError("Give a non-empty user and experiment.")
        variant = assign(user, args.experiment)
        prompt = PROMPTS[variant]
        experiment = {"user": user, "experiment": args.experiment, "variant": variant}
    elif args.user is not None:
        raise LedgerError("--user needs --experiment.")
    model = LocalModel(MODELS[args.model])
    model.load()
    assistant = Assistant(model, ledger, prompt)
    started = datetime.now(UTC)
    error = None
    print(f"You are {ledger.me}. The group: {', '.join(ledger.people)}. Empty line to stop.")
    try:
        _talk(assistant, path, args.trace)
    except KeyboardInterrupt:
        error = "stopped by the user before there was a reply"
        print()
    except TooLong as problem:
        error = f"{type(problem).__name__}: {problem}"
        print(f"{problem} Start a new chat; the ledger is kept.")
    except Exception as problem:
        error = f"{type(problem).__name__}: {problem}"
        raise
    finally:
        if assistant.turns:
            _log(assistant, prompt, started, before, error, experiment)
    return 0


def _log(
    assistant: Assistant,
    prompt: str,
    started: datetime,
    before: dict,
    error: str | None,
    experiment: dict,
) -> None:
    """Add the conversation to traces.jsonl, in the same form as evals.traces.Trace."""
    name = f"{started:%Y%m%d-%H%M%S}"
    trace = {
        "id": f"live/{name}",
        "case_id": name,
        "skill": "live",
        "scenario": "live",
        "persona": "live",
        "source": "real",
        "model": assistant.model.name,
        "prompt": prompt,
        **experiment,
        "created": started.isoformat(timespec="seconds"),
        "before": before,
        "turns": [dict(t, reply=_public(t["reply"])) for t in assistant.turns],
        "after": assistant.ledger.to_dict(),
        "error": error,
    }
    log = HOME / "traces.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(trace, ensure_ascii=False) + "\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tally", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    get = commands.add_parser("download", help="download the model once (3 GB)")
    get.add_argument("model", nargs="*", help=f"one of {', '.join(MODELS)}")
    get.set_defaults(run=_download)
    chat = commands.add_parser("chat", help="talk to Tally")
    chat.add_argument("--ledger", default=str(HOME / "ledger.json"), help="where to keep it")
    chat.add_argument("--me", help="your name, for a new ledger")
    chat.add_argument("--people", help="everyone in the group, separated by commas")
    chat.add_argument("--model", default=DEFAULT_MODEL, choices=list(MODELS))
    chat.add_argument("--user", help="stable experiment user ID (default: ledger name)")
    choice = chat.add_mutually_exclusive_group()
    choice.add_argument("--experiment", help="experiment name (A uses v1, B uses v2)")
    choice.add_argument("--prompt", default=DEFAULT_PROMPT, help="version of the system prompt")
    chat.add_argument("--trace", action="store_true", help="show the tool calls")
    chat.set_defaults(run=_chat)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "download" and (wrong := set(args.model) - set(MODELS)):
        print(f"tally: unknown model {', '.join(sorted(wrong))}", file=sys.stderr)
        return 2
    try:
        return args.run(args)
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        print(f"tally: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
