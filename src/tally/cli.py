"""`tally download` and `tally chat`."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from tally.assistant import DEFAULT_PROMPT, Assistant
from tally.ledger import Ledger, LedgerError
from tally.models import HOME, MODELS, LocalModel, download

DEFAULT_MODEL = "gemma-4-e2b"


def _download(args: argparse.Namespace) -> int:
    for name in args.model or [DEFAULT_MODEL]:
        print(download(MODELS[name]))
    return 0


def _load_ledger(path: Path, me: str | None, people: str | None) -> Ledger:
    if path.exists():
        if me or people:
            raise LedgerError(f"{path} exists already. Leave out --me and --people to use it.")
        return Ledger.from_dict(json.loads(path.read_text(encoding="utf-8")))
    if not me or not people:
        raise LedgerError("For a new ledger, say who is in it: --me Mia --people Mia,Sam,Ana")
    names = [name.strip() for name in people.split(",")]
    return Ledger(me.strip(), names if me.strip() in names else [me.strip(), *names])


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)


def _chat(args: argparse.Namespace) -> int:
    path = Path(args.ledger)
    ledger = _load_ledger(path, args.me, args.people)
    before = ledger.to_dict()
    model = LocalModel(MODELS[args.model])
    assistant = Assistant(model, ledger, args.prompt)
    started = datetime.now(UTC)
    trace_id = f"live/{started:%Y%m%d-%H%M%S}"
    turns: list[dict] = []
    print(f"You are {ledger.me}. The group: {', '.join(ledger.people)}. Empty line to stop.")
    while True:
        try:
            text = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not text:
            break
        try:
            turn = assistant.send(text)
        except ValueError as error:  # the conversation no longer fits the model
            print(f"{error} Start a new chat; the ledger is kept.")
            break
        turns.append(turn)
        for step in turn["steps"] if args.trace else []:
            print("  ", json.dumps(step, ensure_ascii=False))
        print(turn["reply"])
        _save(path, json.dumps(ledger.to_dict(), indent=2, ensure_ascii=False) + "\n")
    if turns:
        trace = {
            "id": trace_id,
            "case_id": trace_id.removeprefix("live/"),
            "skill": "live",
            "scenario": "live",
            "persona": "live",
            "source": "real",
            "model": model.name,
            "prompt": args.prompt,
            "created": started.isoformat(timespec="seconds"),
            "before": before,
            "turns": turns,
            "after": ledger.to_dict(),
            "error": None,
        }
        log = HOME / "traces.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(trace, ensure_ascii=False) + "\n")
    return 0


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
    chat.add_argument("--prompt", default=DEFAULT_PROMPT, help="version of the system prompt")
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
    except (FileNotFoundError, LedgerError, RuntimeError) as error:
        print(f"tally: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
