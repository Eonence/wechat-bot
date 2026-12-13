"""Per-chat message history, one JSON-lines file per chat under $BRAIN_DATA/chats/."""

from __future__ import annotations

import json
import os
import re
import threading

DATA_DIR = os.environ.get("BRAIN_DATA", "/data")
CHAT_DIR = os.path.join(DATA_DIR, "chats")
_lock = threading.Lock()


def _path(chat_key: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", chat_key).strip() or "_"
    return os.path.join(CHAT_DIR, safe[:100] + ".jsonl")


def append(chat_key: str, item: dict) -> None:
    os.makedirs(CHAT_DIR, exist_ok=True)
    line = json.dumps(item, ensure_ascii=False)
    with _lock, open(_path(chat_key), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def chat_keys() -> list[str]:
    try:
        return sorted(f[:-len(".jsonl")] for f in os.listdir(CHAT_DIR) if f.endswith(".jsonl"))
    except FileNotFoundError:
        return []


def all_items(chat_key: str) -> list[dict]:
    """Every stored item, in file order (line index = position)."""
    try:
        with _lock, open(_path(chat_key), encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            out.append({"role": "user", "text": "", "ts": 0, "broken": True})
    return out


def recent(chat_key: str, n: int) -> list[dict]:
    try:
        with _lock, open(_path(chat_key), encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines[-n:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out
