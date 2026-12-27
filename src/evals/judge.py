"""Level 2: a language model reads a trace and says whether Tally did well.

The checks of Level 1 need an expected answer. Real conversations have none, so the judge gets only
the conversation itself. How far its verdicts can be trusted is measured in evals/agreement.py.

A judge is a prompt and a model, for example `v2-qwen3.5-9b`. Its verdicts on a run are kept in
runs/<run>/judge-v2-qwen3.5-9b.jsonl, one row per trace:

    {"trace_id", "passed": bool or null, "critique", ...the other fields of the prompt, "input"}

`passed` is null when the model gave no usable answer; "error" then says why. `input` identifies
the text that was judged, so that a verdict on an older prompt or an older trace is not reused.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from importlib import resources
from pathlib import Path

from evals import runs
from evals.cases import read_jsonl
from evals.traces import Trace
from tally import models
from tally.ledger import Ledger, format_amount
from tally.models import Model, TooLong

LIVE = "live"  # stands for the conversations from `tally chat`, where others name a run
MAX_TOKENS = 500
RESERVED = {"trace_id", "passed", "verdict", "input", "error"}  # no names for a prompt's fields


@dataclass(frozen=True)
class JudgePrompt:
    version: str
    fields: list[str]  # what the judge writes before the verdict, in this order
    system: str


def prompt_versions() -> list[str]:
    folder = resources.files("evals") / "judge_prompts"
    return sorted(file.name[:-3] for file in folder.iterdir() if file.name.endswith(".md"))


def load_judge_prompt(version: str) -> JudgePrompt:
    """Read judge_prompts/<version>.md. It starts with the fields that the judge has to write:

    ---
    fields: asked, critique
    ---
    """
    if version not in prompt_versions():
        raise ValueError(f"no judge prompt {version!r}; there are: {', '.join(prompt_versions())}")
    file = resources.files("evals") / "judge_prompts" / f"{version}.md"
    match = re.fullmatch(
        r"---\nfields: *(.+?) *\n---\n(.+)", file.read_text(encoding="utf-8"), re.DOTALL
    )
    fields = re.split(r" *, *", match[1]) if match else []
    names_ok = all(re.fullmatch(r"[a-z_]+", field) for field in fields)
    if not names_ok or "critique" not in fields or RESERVED & set(fields):
        raise ValueError(f"judge prompt {version}: start it with 'fields:' and list 'critique'")
    return JudgePrompt(version, fields, match[2].strip())


def render(trace: Trace) -> str:
    """The conversation as the judge reads it.

    Nothing that hints at the right answer may be in it: not the scenario, the case id, what was
    expected, or the result of the checks. Texts are quoted, so that a message with line breaks
    cannot pass for a tool result.
    """
    people = [f"{name} (the user)" if name == trace.me else name for name in trace.people]
    debts = [
        f"{debtor} owes {creditor} {format_amount(cents)}"
        for debtor, creditor, cents in Ledger.from_dict(trace.before).debts()
    ]
    lines = [
        f"Group: {', '.join(people)}",
        f"Debts before: {'; '.join(debts) or 'none'}",
    ]
    for turn in trace.turns:
        lines.append(f"User: {_quote(turn['user'])}")
        for step in turn["steps"]:
            lines.append(f"Tool call: {step['tool'] or 'invalid'} {_quote(step['args'])}")
            if "result" in step:
                lines.append(f"Tool result: {_quote(step['result'])}")
            else:
                lines.append(f"Tool error: {_quote(step['error'])}")
        if not turn["steps"]:
            lines.append("No tool call.")
        lines.append(f"Tally: {_quote(turn['reply'])}")
    return "\n".join(lines)


def _quote(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def input_id(prompt: JudgePrompt, trace: Trace) -> str:
    text = "\n".join([*prompt.fields, prompt.system, render(trace)])
    return hashlib.sha256(text.encode()).hexdigest()[:12]


class Judge:
    def __init__(self, model: Model, version: str):
        self.model = model
        self.prompt = load_judge_prompt(version)
        self.schema = {
            "type": "object",
            "properties": {
                **{field: {"type": "string"} for field in self.prompt.fields},
                "verdict": {"enum": ["pass", "fail"]},
            },
            "required": [*self.prompt.fields, "verdict"],
        }

    def judge(self, trace: Trace) -> dict:
        messages = [
            {"role": "system", "content": self.prompt.system},
            {"role": "user", "content": render(trace)},
        ]
        row = {"trace_id": trace.id, "passed": None, "critique": ""}
        try:
            output = self.model.complete(messages, schema=self.schema, max_tokens=MAX_TOKENS)
        except TooLong as error:  # any other error, e.g. a broken model file, is not a verdict
            row["error"] = str(error)
        else:
            row |= self._read(output) or {"error": f"no usable answer: {output}"}
        return {**row, "input": input_id(self.prompt, trace)}

    def _read(self, output: str) -> dict | None:
        """The answer as part of a row, or None when it is cut off or not what was asked for."""
        try:
            answer = json.loads(output)
            verdict = {"pass": True, "fail": False}[answer.pop("verdict")]
            texts = {field: answer[field].strip() for field in self.prompt.fields}
            "".join(texts.values()).encode()  # half of an emoji cannot be saved
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        return {"passed": verdict, **texts}


# --- which traces, and where the verdicts are kept ---


def judge_name(version: str, model: str) -> str:
    return f"{version}-{model}"


def split_name(judge: str) -> tuple[str, str]:
    """The prompt version and the model of a judge: "v2-qwen3.5-9b" -> ("v2", "qwen3.5-9b")."""
    for version in sorted(prompt_versions(), key=len, reverse=True):
        if judge.startswith(f"{version}-"):
            return version, judge.removeprefix(f"{version}-")
    raise ValueError(f"no judge {judge!r}; write <prompt>-<model>, for example v2-qwen3.5-9b")


def _hash(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest(), 16)


def split_of(case_id: str) -> str:
    """The prompt is improved on "dev" and measured once on "test".

    This depends on the case alone, so a case is on the same side in every run. Never change it:
    cases that a prompt was improved on would move to the side that has to be new to it.
    """
    # Any number works. With this one the ids of the first two suites are divided evenly.
    return "dev" if _hash(f"131:{case_id}") % 2 else "test"


def load_traces(run: str, split: str = "all") -> list[Trace]:
    """The traces of a run in a mixed order, or all live traces from the oldest to the newest.

    Mixed, because then a run of the judge that was stopped early has seen all kinds of cases.
    """
    if run == LIVE:
        path = models.HOME / "traces.jsonl"
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing. Talk to Tally with `tally chat` first.")
        return [Trace(**row) for row in read_jsonl(path)]
    traces = [t for t in runs.load_run(run).traces if split in ("all", split_of(t.case_id))]
    return sorted(traces, key=lambda trace: _hash(trace.case_id))


def verdict_file(run: str, judge: str) -> Path:
    folder = models.HOME if run == LIVE else runs.RUNS / runs.check_name(run)
    return folder / f"judge-{judge}.jsonl"


def load_verdicts(path: Path, prompt: JudgePrompt, traces: list[Trace]) -> dict[str, dict]:
    """trace id -> the newest verdict on it, without those on an older prompt or an older trace."""
    newest = {row["trace_id"]: row for row in read_jsonl(path)} if path.exists() else {}
    return {
        trace.id: newest[trace.id]
        for trace in traces
        if trace.id in newest and newest[trace.id].get("input") == input_id(prompt, trace)
    }


def add_verdict(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def applicable(version: str, trace: Trace) -> bool:
    """Select likely questions without consulting the expected answer or any judgment."""
    if version != "questions":
        return True
    return any(
        re.search(
            r"\?|\b(?:please (?:tell|give|specify|clarify|provide)|let me know)\b",
            turn["reply"],
            re.I,
        )
        for turn in trace.turns
    )
