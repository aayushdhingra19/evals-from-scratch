"""The conversation loop: the model asks for tools until it has a reply."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from importlib import resources

from tally.ledger import Ledger, LedgerError
from tally.models import Model, TooLong
from tally.skills import Tool, all_tools

Guard = Callable[[dict], dict[str, str]]
DEFAULT_PROMPT = "v1"
MAX_STEPS = 5
GAVE_UP = "Sorry, I could not finish that. Please try again in other words."
GAVE_UP_CHANGED = (
    "Sorry, I could not finish that, but a part of it is recorded already. "
    "Please check who owes whom before you try again."
)


def load_prompt(version: str) -> str:
    file = resources.files("tally") / "prompts" / f"{version}.md"
    if not file.is_file():
        raise FileNotFoundError(f"there is no prompt {version!r}")
    return file.read_text(encoding="utf-8")


def fill_prompt(version: str, **values: str) -> str:
    try:
        return load_prompt(version).format(**values)
    except (KeyError, IndexError, ValueError) as error:
        raise ValueError(
            f"prompt {version!r} cannot be filled in ({error}). "
            f"It may use {{{'}, {'.join(values)}}}; write other braces twice, as {{{{ and }}}}."
        ) from None


REPLY_SCHEMA = {
    "type": "object",
    "properties": {"reply": {"type": "string"}},
    "required": ["reply"],
}


def action_schema(tools: dict[str, Tool]) -> dict:
    """The only two shapes a model output can have: a tool call or a reply."""
    calls = [
        {
            "type": "object",
            "properties": {"tool": {"const": tool.name}, "args": tool.parameters},
            "required": ["tool", "args"],
        }
        for tool in tools.values()
    ]
    return {"anyOf": [*calls, REPLY_SCHEMA]}


class Assistant:
    """One conversation about one ledger."""

    def __init__(
        self,
        model: Model,
        ledger: Ledger,
        prompt: str = DEFAULT_PROMPT,
        *,
        guard: Guard | None = None,
    ):
        self.guard = guard
        self.model = model
        self.ledger = ledger
        self.tools = all_tools()
        self.schema = action_schema(self.tools)
        described = "\n".join(
            f"- {tool.name}: {tool.description}\n  args: {json.dumps(tool.parameters)}"
            for tool in self.tools.values()
        )
        system = fill_prompt(prompt, me=ledger.me, people=", ".join(ledger.people), tools=described)
        self.messages = [{"role": "system", "content": system}]
        self.turns: list[dict] = []  # all turns, also one that broke off without a reply

    def send(self, text: str) -> dict:
        """Answer one message. Returns the turn: the user's text, the tool calls and the reply."""
        turn = {"user": text, "steps": [], "reply": "", "seconds": 0.0}
        self.turns.append(turn)
        self.messages.append({"role": "user", "content": text})
        started = time.perf_counter()
        try:
            before = self.ledger.to_dict() if self.guard else None
            turn["reply"] = self._answer(turn["steps"])
            self._review(turn, before)
        finally:
            turn["seconds"] = round(time.perf_counter() - started, 2)
        return turn

    def _answer(self, steps: list[dict]) -> str:
        """Let the model work until it has a reply. Every tool call is added to `steps`."""
        before = self.ledger.to_dict()
        for _ in range(MAX_STEPS):
            output = self.model.complete(self.messages, schema=self.schema)
            self.messages.append({"role": "assistant", "content": output})
            action = self._parse(output)
            if "reply" in action:
                return action["reply"]
            step = self._call(action)
            steps.append(step)
            feedback = {"result": step["result"]} if "result" in step else {"error": step["error"]}
            self.messages.append({"role": "user", "content": f"TOOL: {json.dumps(feedback)}"})
        reply = GAVE_UP if self.ledger.to_dict() == before else GAVE_UP_CHANGED
        self.messages.append({"role": "assistant", "content": json.dumps({"reply": reply})})
        return reply

    def _review(self, turn: dict, before: dict | None) -> None:
        if self.guard and (failures := self.guard(turn)):
            turn["guarded"] = list(failures)
            feedback = "Rewrite only your reply. Do not call tools. " + " ".join(failures.values())
            messages = [*self.messages, {"role": "user", "content": feedback}]
            try:
                output = self.model.complete(messages, schema=REPLY_SCHEMA)
            except TooLong:
                # The feedback can exceed the remaining context window.
                output = ""
            # Even a model that ignores the reply schema cannot dispatch another tool.
            turn["reply"] = self._parse(output).get("reply", "")
            if not turn["reply"] or self.guard(turn):
                turn["reply"] = (
                    GAVE_UP_CHANGED
                    if before != self.ledger.to_dict()
                    else "Sorry, I could not verify my reply."
                )
            self.messages[-1]["content"] = json.dumps({"reply": turn["reply"]})

    def _parse(self, output: str) -> dict:
        """A cut-off or malformed output counts as a call that failed, so the model can retry."""
        try:
            action = json.loads(output)
            # half an emoji and an infinite number cannot be saved
            json.dumps(action, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError):
            return {"tool": None, "args": {}}
        if isinstance(action, dict) and isinstance(action.get("reply"), str):
            return {"reply": action["reply"].strip()}
        if isinstance(action, dict) and isinstance(action.get("args"), dict):
            tool = action.get("tool")
            return {"tool": tool if isinstance(tool, str) else None, "args": action["args"]}
        return {"tool": None, "args": {}}

    def _call(self, action: dict) -> dict:
        tool = self.tools.get(action["tool"])
        step = {"tool": action["tool"], "args": action["args"]}
        if tool is None:
            return {**step, "error": "That was not a valid tool call or reply."}
        try:
            return {**step, "result": tool.run(self.ledger, action["args"])}
        except LedgerError as error:
            return {**step, "error": str(error)}
