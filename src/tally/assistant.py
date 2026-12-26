"""The conversation loop: the model asks for tools until it has a reply."""

from __future__ import annotations

import json
import time
from importlib import resources

from tally.ledger import Ledger, LedgerError
from tally.models import Model
from tally.skills import Tool, all_tools

DEFAULT_PROMPT = "v1"
MAX_STEPS = 5
GAVE_UP = "Sorry, I could not finish that. Please try again in other words."


def load_prompt(version: str) -> str:
    file = resources.files("tally") / "prompts" / f"{version}.md"
    if not file.is_file():
        raise FileNotFoundError(f"there is no prompt {version!r}")
    return file.read_text(encoding="utf-8")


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
    reply = {
        "type": "object",
        "properties": {"reply": {"type": "string"}},
        "required": ["reply"],
    }
    return {"anyOf": [*calls, reply]}


class Assistant:
    """One conversation about one ledger."""

    def __init__(self, model: Model, ledger: Ledger, prompt: str = DEFAULT_PROMPT):
        self.model = model
        self.ledger = ledger
        self.tools = all_tools()
        self.schema = action_schema(self.tools)
        described = "\n".join(
            f"- {tool.name}: {tool.description}\n  args: {json.dumps(tool.parameters)}"
            for tool in self.tools.values()
        )
        system = load_prompt(prompt).format(
            me=ledger.me, people=", ".join(ledger.people), tools=described
        )
        self.messages = [{"role": "system", "content": system}]

    def send(self, text: str) -> dict:
        """Answer one message. Returns the turn: the user's text, the tool calls and the reply."""
        started = time.perf_counter()
        steps: list[dict] = []
        self.messages.append({"role": "user", "content": text})
        reply = None
        for _ in range(MAX_STEPS):
            output = self.model.complete(self.messages, schema=self.schema)
            self.messages.append({"role": "assistant", "content": output})
            action = self._parse(output)
            if "reply" in action:
                reply = action["reply"]
                break
            step = self._call(action)
            steps.append(step)
            feedback = {"result": step["result"]} if "result" in step else {"error": step["error"]}
            self.messages.append({"role": "user", "content": f"TOOL: {json.dumps(feedback)}"})
        if reply is None:
            reply = GAVE_UP
            self.messages.append({"role": "assistant", "content": json.dumps({"reply": reply})})
        seconds = round(time.perf_counter() - started, 2)
        return {"user": text, "steps": steps, "reply": reply, "seconds": seconds}

    def _parse(self, output: str) -> dict:
        """A cut-off or malformed output counts as a call that failed, so the model can retry."""
        try:
            action = json.loads(output)
        except json.JSONDecodeError:
            return {"tool": None, "args": {}}
        if isinstance(action, dict) and isinstance(action.get("reply"), str):
            return {"reply": action["reply"].strip()}
        if isinstance(action, dict) and isinstance(action.get("args"), dict):
            return {"tool": action.get("tool"), "args": action["args"]}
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
