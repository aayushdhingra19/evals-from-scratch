"""Plain text tables for the terminal."""

from __future__ import annotations

import textwrap
import unicodedata

WIDTH = 100


def clean(text: object) -> str:
    """The text on one line, without characters that would disturb the terminal."""
    joined = " ".join(str(text).replace("\t", " ").splitlines())
    return "".join("?" if unicodedata.category(c) == "Cc" else c for c in joined)


def cut(text: object, width: int = WIDTH) -> str:
    text = clean(text)
    return text if len(text) <= width else text[: width - 3] + "..."


def wrap(label: str, text: object) -> str:
    """`label` and then the text, continued below itself on further lines."""
    return (
        textwrap.fill(
            clean(text),
            WIDTH,
            initial_indent=label,
            subsequent_indent=" " * len(label),
            break_on_hyphens=False,
        )
        or label.rstrip()
    )


def percent(passed: int, total: int) -> str:
    return f"{100 * passed / total:.0f}%" if total else "-"


def table(header: list[str], rows: list[list], left: int = 1) -> str:
    """The first `left` columns are text, aligned left; the others are numbers."""
    cells = [header, *([cut(value, 40) for value in row] for row in rows)]
    widths = [max(len(row[i]) for row in cells) for i in range(len(header))]
    lines = []
    for row in cells:
        aligned = (
            value.ljust(width) if i < left else value.rjust(width)
            for i, (value, width) in enumerate(zip(row, widths, strict=True))
        )
        lines.append("  ".join(aligned).rstrip())
    return "\n".join(lines)


def pass_table(results: list[dict], *keys: str) -> str:
    """Passed cases counted by the given fields of the result rows."""
    groups: dict[tuple, list[bool]] = {}
    for row in results:
        groups.setdefault(tuple(row[key] for key in keys), []).append(row["passed"])
    rows = [
        [*group, sum(passed), len(passed), percent(sum(passed), len(passed))]
        for group, passed in sorted(groups.items())
    ]
    return table([*keys, "passed", "cases", "rate"], rows, left=len(keys))


def total_line(results: list[dict]) -> str:
    passed = sum(row["passed"] for row in results)
    return f"{passed}/{len(results)} passed ({percent(passed, len(results))})"
