"""Export reviewed development conversations in Tally's chat format."""

import re
from difflib import SequenceMatcher
from pathlib import Path

from evals.cases import read_jsonl, write_jsonl
from evals.judge import split_of
from evals.labels import labellers, load_labels
from evals.running import _settings
from evals.runs import load_run, run_names
from tally.assistant import MAX_STEPS, Assistant
from tally.ledger import Ledger
from tally.models import ScriptedModel

HELP = "export reviewed development conversations to a new JSONL file"


def add_arguments(parser):
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--corrections", type=Path, help="JSONL with trace_id and replacement final reply"
    )


def _edits(path):
    edits = {}
    for row in read_jsonl(path) if path else []:
        key, reply = row.get("trace_id"), row.get("reply")
        if (
            not isinstance(key, str)
            or not isinstance(reply, str)
            or not reply.strip()
            or key in edits
        ):
            raise ValueError("Each correction needs a unique trace_id and a nonempty reply.")
        edits[key] = reply.strip()
    return edits


def _text(trace):
    words = " ".join(t["user"] for t in trace.turns).casefold()
    return " ".join(re.findall(r"\w+", words))


def _similar(text, others):
    return any(
        SequenceMatcher(None, text, other, autojunk=False).ratio() >= 0.9 for other in others
    )


def _replay(trace, replacement):
    """Use the product loop so chat formatting and actual tool results match."""
    ledger = Ledger.from_dict(trace.before)
    model = ScriptedModel([])
    assistant = Assistant(model, ledger, trace.prompt)
    for index, turn in enumerate(trace.turns):
        reply = turn["reply"]
        if replacement and index == len(trace.turns) - 1:
            reply = replacement
        if not reply.strip() or re.search(r"[a-z]{2,5}_[0-9a-f]{8}", reply, re.I):
            return None
        if len(turn["steps"]) >= MAX_STEPS:
            return None
        actions = []
        for step in turn["steps"]:
            if "result" not in step or step["tool"] not in assistant.tools:
                return None
            actions.append(dict(tool=step["tool"], args=step["args"]))
        model.outputs = ScriptedModel([*actions, dict(reply=reply)]).outputs
        played = assistant.send(turn["user"])
        if played["steps"] != turn["steps"] or played["reply"] != reply:
            return None
    if ledger != Ledger.from_dict(trace.after):
        return None
    return {"messages": assistant.messages}


def _compatible(meta):
    prompt = meta.get("prompt")
    if not isinstance(prompt, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+", prompt):
        return False
    try:
        current = _settings([], ScriptedModel([]), prompt)
    except FileNotFoundError:
        return False
    return all(meta.get(key) == current[key] for key in ("tools_sha256", "prompt_sha256"))


def run(args):
    if args.out.exists():
        raise ValueError("Choose a new output file.")
    edits = _edits(args.corrections)
    reviews = [load_labels(name) for name in labellers() if not name.endswith("-questions")]
    saved = [load_run(name) for name in run_names()]
    excluded = {_text(t) for r in saved for t in r.traces if split_of(t.case_id) == "test"}
    rows = []
    for run in saved:
        if not _compatible(run.meta):
            continue
        results = {row["trace_id"]: row for row in run.results}
        for trace in run.traces:
            if trace.prompt != run.meta["prompt"]:
                continue
            if trace.error or not trace.turns or split_of(trace.case_id) != "dev":
                continue
            decisions = [r[trace.id]["passed"] for r in reviews if trace.id in r]
            if not decisions:
                continue
            replacement = edits.get(trace.id)
            if not all(decisions):
                if not replacement:
                    continue
            else:
                result = results.get(trace.id)
                if replacement or not result or not result["passed"] or not result["checks"]:
                    continue
                if not all(c["passed"] for c in result["checks"]):
                    continue
            text = _text(trace)
            if not text or _similar(text, excluded):
                continue
            conversation = _replay(trace, replacement)
            if conversation:
                rows.append(conversation)
                excluded.add(text)
    write_jsonl(args.out, rows)
    print(f"Wrote {len(rows)} conversations to {args.out}")
    return 0
