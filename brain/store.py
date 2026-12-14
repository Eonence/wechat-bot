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


def merge_into(old_key: str, new_key: str, old_name: str = "", new_name: str = "") -> int:
    """Move a chat's history to a new key (the chat was renamed), before anything already
    stored under the new key. Messages signed `old_name` are signed `new_name` from now on:
    it is the same person, and the model should not wonder who "老王" was.
    Returns how many items moved."""
    old, new = _path(old_key), _path(new_key)
    if old == new:
        return 0
    with _lock:
        try:
            with open(old, encoding="utf-8") as f:
                moved = f.readlines()
        except FileNotFoundError:
            return 0
        try:
            with open(new, encoding="utf-8") as f:
                kept = f.readlines()
        except FileNotFoundError:
            kept = []
        moved = [_renamed(line, old_key, new_key, old_name, new_name) for line in moved]
        tmp = new + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.writelines(line if line.endswith("\n") else line + "\n" for line in moved + kept)
        os.replace(tmp, new)
        os.remove(old)
    return len(moved)


def _renamed(line: str, old_key: str, new_key: str, old_name: str, new_name: str) -> str:
    try:
        it = json.loads(line)
    except ValueError:
        return line
    for field in ("sender", "chat"):
        if old_name and new_name and it.get(field) == old_name:
            it[field] = new_name
    if it.get("to") == old_key:    # a reply's target (a private chat's due key is its chat key)
        it["to"] = new_key
    return json.dumps(it, ensure_ascii=False) + "\n"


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
