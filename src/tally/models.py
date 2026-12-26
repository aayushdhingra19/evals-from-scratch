"""The local language models: download them once, then run them offline with llama.cpp."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Protocol

HOME = Path(os.environ.get("TALLY_HOME", ".tally"))
# One core stays free: llama.cpp's threads wait for each other, so a busy core slows all of them.
THREADS = max(1, min((os.cpu_count() or 4) - 1, 8))
CONTEXT = 4096


@dataclass(frozen=True)
class ModelFile:
    name: str
    file: str
    repo: str
    revision: str
    sha256: str
    size: int

    @property
    def path(self) -> Path:
        return HOME / "models" / self.file

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.file}"


MODELS = {
    model.name: model
    for model in [
        ModelFile(
            "gemma-4-e2b",
            "gemma-4-E2B-it-Q4_0.gguf",
            "unsloth/gemma-4-E2B-it-GGUF",
            "0314792d7f1f7e229411f620751375812bb9faf2",
            "31d3a3c630d4e71a7416498c42660dd3805066948acaec76a47e1ffac7010132",
            3041378400,
        ),
        # These two judge the conversations in Level 2.
        ModelFile(
            "qwen3.5-9b",
            "Qwen3.5-9B-Q4_K_M.gguf",
            "unsloth/Qwen3.5-9B-GGUF",
            "3885219b6810b007914f3a7950a8d1b469d598a5",
            "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8",
            5680522464,
        ),
        ModelFile(
            "qwen3.5-4b",
            "Qwen3.5-4B-Q4_K_M.gguf",
            "unsloth/Qwen3.5-4B-GGUF",
            "e87f176479d0855a907a41277aca2f8ee7a09523",
            "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4",
            2740937888,
        ),
    ]
}


class TooLong(ValueError):
    """The conversation no longer fits into the context of the model."""


class Model(Protocol):
    """Anything that can continue a conversation. `schema` forces JSON of that shape."""

    name: str

    def load(self) -> None:
        """Get ready. Raises an error if the model cannot be used at all."""

    def complete(self, messages: list[dict], *, schema: dict, max_tokens: int = 400) -> str: ...


class ScriptedModel:
    """Returns prepared outputs in order. For tests, which must not need a real model."""

    name = "scripted"

    def __init__(self, outputs: Iterable[str | dict]):
        self.outputs = [o if isinstance(o, str) else json.dumps(o) for o in outputs]
        self.requests: list[list[dict]] = []

    def load(self) -> None:
        pass

    def complete(self, messages: list[dict], *, schema: dict, max_tokens: int = 400) -> str:
        self.requests.append([dict(message) for message in messages])
        if not self.outputs:
            raise AssertionError("the scripted model has no output left")
        return self.outputs.pop(0)


def _neutralise(text: str) -> str:
    """Keep text from users from being read as chat control tokens such as <|turn>."""
    text = re.sub(r"<\|?[\w\"]+\|>|<\|[\w\"]+>", lambda m: m[0].replace("|", "¦"), text)
    return re.sub(r"<(bos|eos|pad|unk|mask)>", r"< \1>", text)


class LocalModel:
    """A chat model at temperature 0.

    The first message of a conversation (the system prompt) is long and rarely changes, so its
    state is computed once and restored for every call. Everything after it is computed anew.
    That makes the output independent of whatever the model was asked before.
    """

    def __init__(self, file: ModelFile, path: Path | None = None):
        self.name = file.name
        self.path = path or file.path
        if not self.path.exists():
            raise FileNotFoundError(
                f"{self.path} is missing. Run `tally download {self.name}` first."
            )
        self._prefix: list[int] | None = None
        self._state = None

    @cached_property
    def _llm(self):
        import llama_cpp

        _silence(llama_cpp)
        return llama_cpp.Llama(
            str(self.path),
            n_ctx=CONTEXT,
            n_threads=THREADS,
            n_threads_batch=THREADS,
            n_gpu_layers=-1,
            use_mmap=sys.platform == "darwin",
            verbose=False,
        )

    @cached_property
    def _template(self):
        from llama_cpp.llama_chat_format import Jinja2ChatFormatter

        def piece(token: int) -> str:
            return self._llm.detokenize([token], special=True).decode() if token >= 0 else ""

        return Jinja2ChatFormatter(
            self._llm.metadata["tokenizer.chat_template"],
            bos_token=piece(self._llm.token_bos()),
            eos_token=piece(self._llm.token_eos()),
        )

    def load(self) -> None:
        """Read the file into memory now, not at the first message."""
        _ = self._template

    def _tokens(self, messages: list[dict]) -> list[int]:
        clean = [{**m, "content": _neutralise(m["content"])} for m in messages]
        prompt = self._template(messages=clean, enable_thinking=False).prompt
        return self._llm.tokenize(prompt.encode(), add_bos=False, special=True)

    def _restore_prefix(self, messages: list[dict], tokens: list[int]) -> None:
        """Leave the model in the state after the system prompt."""
        # Two different first messages share exactly the tokens that belong to the system prompt.
        others = [self._tokens([messages[0], {"role": "user", "content": c}]) for c in "ab"]
        length = 0
        while all(o[length : length + 1] == tokens[length : length + 1] != [] for o in others):
            length += 1
        prefix = tokens[:length]
        if prefix != self._prefix:
            self._llm.reset()
            self._llm.eval(prefix)
            self._prefix, self._state = prefix, self._llm.save_state()
        self._llm.load_state(self._state)

    def complete(self, messages: list[dict], *, schema: dict, max_tokens: int = 400) -> str:
        from llama_cpp import LlamaGrammar

        tokens = self._tokens(messages)
        if len(tokens) + max_tokens > CONTEXT:
            raise TooLong(f"The conversation is too long: {len(tokens)} tokens.")
        self._restore_prefix(messages, tokens)
        result = self._llm.create_completion(
            tokens,
            max_tokens=max_tokens,
            temperature=0.0,
            seed=0,
            grammar=LlamaGrammar.from_json_schema(json.dumps(schema)),
        )
        return result["choices"][0]["text"].strip()


_silent = None  # llama.cpp keeps a pointer to this function, so it must not be deleted


def _silence(llama_cpp) -> None:
    global _silent
    if _silent is None:
        _silent = llama_cpp.llama_log_callback(lambda level, text, data: None)
        llama_cpp.llama_log_set(_silent, None)


def download(model: ModelFile) -> Path:
    """Download one file, continuing a partial download, and check it against its hash."""
    if model.path.exists():
        return model.path
    model.path.parent.mkdir(parents=True, exist_ok=True)
    partial = model.path.with_name(model.path.name + ".part")
    for attempt in range(5):
        done = partial.stat().st_size if partial.exists() else 0
        if done >= model.size:
            break
        request = urllib.request.Request(model.url, headers={"User-Agent": "evals-from-scratch"})
        if done:
            request.add_header("Range", f"bytes={done}-")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                if done and response.status != 206:  # the server ignored the range
                    done = 0
                with partial.open("ab" if done else "wb") as out:
                    while block := response.read(1 << 20):
                        out.write(block)
                        done += len(block)
                        if sys.stderr.isatty():
                            percent = 100 * done / model.size
                            print(f"\r{model.file}  {percent:5.1f}%", end="", file=sys.stderr)
        except OSError as error:
            print(f"\n{model.file}: {error}, trying again", file=sys.stderr)
            time.sleep(2**attempt)
    if sys.stderr.isatty():
        print(file=sys.stderr)
    if not partial.exists() or partial.stat().st_size < model.size:
        raise RuntimeError(f"{model.file}: incomplete. Run the download again to continue it.")
    with partial.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != model.sha256:
        partial.unlink()
        raise RuntimeError(f"{model.file}: the checksum does not match, so the file was deleted.")
    partial.rename(model.path)
    return model.path
