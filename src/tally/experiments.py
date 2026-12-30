"""Stable assignment across chats, independent for each experiment."""

import hashlib
import json

PROMPTS = {"A": "v1", "B": "v2"}


def assign(user: str, experiment: str) -> str:
    key = json.dumps([user, experiment]).encode()
    return "AB"[hashlib.sha256(key).digest()[0] % 2]
