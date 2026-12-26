"""What Tally can do. Every module in this package is one skill and lists its tools in TOOLS.

A new skill is a new file here. Nothing else has to change: tools are found by looking through
the package, and their descriptions are written into the prompt.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass

from tally.ledger import Ledger


@dataclass(frozen=True)
class Tool:
    name: str
    description: str  # the model reads this
    parameters: dict  # JSON schema of the arguments, an object
    run: Callable[[Ledger, dict], dict]  # raises LedgerError when it refuses


def all_tools() -> dict[str, Tool]:
    tools: dict[str, Tool] = {}
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda info: info.name):
        module = importlib.import_module(f"{__name__}.{info.name}")
        for tool in module.TOOLS:
            if tool.name in tools:
                raise ValueError(f"two tools are called {tool.name}")
            tools[tool.name] = tool
    return tools
