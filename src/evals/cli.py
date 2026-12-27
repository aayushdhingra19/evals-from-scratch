from __future__ import annotations

import argparse
import importlib
import os
import pkgutil
import sys

from evals import commands

PIPE_CLOSED = 141  # what a shell reports for a program whose reader has gone (128 + SIGPIPE)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="evals", description="Evaluate the Tally assistant.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for info in sorted(pkgutil.iter_modules(commands.__path__), key=lambda info: info.name):
        module = importlib.import_module(f"evals.commands.{info.name}")
        subparser = subparsers.add_parser(info.name, help=module.HELP, description=module.HELP)
        module.add_arguments(subparser)
        subparser.set_defaults(_run=module.run)  # `run` may be an argument of the command
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        code = args._run(args)
        sys.stdout.flush()  # what is still in the buffer can fail too
        return code
    except BrokenPipeError:  # for example `evals show r | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return PIPE_CLOSED
    except (FileNotFoundError, ValueError) as error:
        print(f"evals: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("stopped", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
