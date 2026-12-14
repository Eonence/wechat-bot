"""SQLite storage for reminders and memos ($BRAIN_DATA/brain.db).

Who owns what: every row carries a person key (see tools.Context.person_key) and
the chat it was created in. A reminder is delivered back into that chat.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

DATA_DIR = os.environ.get("BRAIN_DATA", "/data")
DB_PATH = os.path.join(DATA_DIR, "brain.db")
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    chat        TEXT NOT NULL,      -- chat title to send to, e.g. "家人群(3)"
    chat_key    TEXT NOT NULL,
    is_group    INTEGER NOT NULL,
    person_key  TEXT NOT NULL,
    person_name TEXT NOT NULL,
    content     TEXT NOT NULL,
    due_ts      REAL NOT NULL,      -- next time it fires (epoch seconds)
    repeat      TEXT NOT NULL DEFAULT 'none',  -- none | daily | weekdays | weekly | monthly | yearly | days:.. | lunar:M-D
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | done | cancelled | failed
    attempts    INTEGER NOT NULL DEFAULT 0,
    created_ts  REAL NOT NULL,
    sent_ts     REAL
);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, due_ts);
CREATE TABLE IF NOT EXISTS memos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    person_key  TEXT NOT NULL,
    person_name TEXT NOT NULL,
    chat_key    TEXT NOT NULL,
    content     TEXT NOT NULL,
    created_ts  REAL NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS memos_person ON memos(person_key, deleted);
CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    person_key  TEXT NOT NULL,
    person_name TEXT NOT NULL,
    amount      REAL NOT NULL,       -- positive; income is category '收入'
    currency    TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL,
    note        TEXT NOT NULL DEFAULT '',
    spent_ts    REAL NOT NULL,
    created_ts  REAL NOT NULL,
    deleted     INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS expenses_person ON expenses(person_key, deleted, spent_ts);
CREATE TABLE IF NOT EXISTS list_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_key   TEXT NOT NULL,       -- a person_key, or "group:<chat_key>" for a group's shared lists
    list_name   TEXT NOT NULL,
    item        TEXT NOT NULL,
    added_by    TEXT NOT NULL DEFAULT '',
    done        INTEGER NOT NULL DEFAULT 0,
    created_ts  REAL NOT NULL,
    done_ts     REAL
);
CREATE INDEX IF NOT EXISTS list_items_owner ON list_items(owner_key, list_name);
CREATE TABLE IF NOT EXISTS person_memory (
    person_key  TEXT PRIMARY KEY,
    person_name TEXT NOT NULL,
    facts       TEXT NOT NULL DEFAULT '[]',   -- JSON list of {"text": ..., "ts": ...}
    updated_ts  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_memory (
    chat_key    TEXT PRIMARY KEY,
    summary     TEXT NOT NULL DEFAULT '',
    upto_ts     REAL NOT NULL DEFAULT 0,      -- history items up to here are consolidated
    updated_ts  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL                 -- JSON
);
CREATE TABLE IF NOT EXISTS people (
    person_key  TEXT PRIMARY KEY,
    name        TEXT NOT NULL DEFAULT '',
    wxid        TEXT NOT NULL DEFAULT '',
    relation    TEXT NOT NULL DEFAULT '',     -- set from the phone: 爸爸 / 妈妈 / 同事 ...
    notes       TEXT NOT NULL DEFAULT '',
    updated_ts  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    day         TEXT NOT NULL,
    person_key  TEXT NOT NULL,
    replies     INTEGER NOT NULL DEFAULT 0,
    notified    INTEGER NOT NULL DEFAULT 0,   -- "used up for today" already said
    PRIMARY KEY (day, person_key)
);
"""
MIGRATIONS = [
    # (table, column, definition)
    ("reminders", "kind", "TEXT NOT NULL DEFAULT 'remind'"),   # remind | task
    # Monthly reminders: the day of the month asked for (31 stays 31 after a short month).
    ("reminders", "anchor_day", "INTEGER"),
]
_migrated = False


@contextmanager
def conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    with _lock:
        c = sqlite3.connect(DB_PATH, timeout=10)
        c.row_factory = sqlite3.Row
        try:
            global _migrated
            if not _migrated:
                c.executescript(SCHEMA)
                for table, column, definition in MIGRATIONS:
                    cols = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
                    if column not in cols:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
                _migrated = True
            yield c
            c.commit()
        finally:
            c.close()


# ---------------------------------------------------------------- reminders

def add_reminder(chat: str, chat_key: str, is_group: bool, person_key: str, person_name: str,
                 content: str, due_ts: float, repeat: str, kind: str = "remind",
                 anchor_day: int | None = None) -> int:
    """kind 'remind': send `content` as is. kind 'task': at due time the model carries out
    the instruction in `content` (e.g. look up today's specials) and sends the result.
    anchor_day: for monthly and yearly repeats, the day of the month (defaults to due_ts's day)."""
    if repeat in ("monthly", "yearly") and anchor_day is None:
        anchor_day = datetime.fromtimestamp(due_ts, ZoneInfo(os.environ.get("TZ", "Asia/Shanghai"))).day
    with conn() as c:
        cur = c.execute(
            "INSERT INTO reminders (chat, chat_key, is_group, person_key, person_name, content, due_ts,"
            " repeat, created_ts, kind, anchor_day) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (chat, chat_key, int(is_group), person_key, person_name, content, due_ts, repeat, time.time(), kind,
             anchor_day if repeat in ("monthly", "yearly") else None))
        return int(cur.lastrowid)


def pending_reminders(person_key: str | None = None, chat_key: str | None = None) -> list[dict]:
    q, args = "SELECT * FROM reminders WHERE status='pending'", []
    if person_key is not None:
        q += " AND person_key=?"
        args.append(person_key)
    if chat_key is not None:
        q += " AND chat_key=?"
        args.append(chat_key)
    with conn() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY due_ts", args)]


def get_reminder(rid: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM reminders WHERE id=?", (rid,)).fetchone()
        return dict(r) if r else None


def set_reminder(rid: int, **fields) -> None:
    cols = ", ".join(f"{k}=?" for k in fields)
    with conn() as c:
        c.execute(f"UPDATE reminders SET {cols} WHERE id=?", (*fields.values(), rid))


def recent_reminders(limit: int = 30) -> list[dict]:
    """Already sent / cancelled / failed reminders, newest first (for the phone app)."""
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM reminders WHERE status!='pending' ORDER BY COALESCE(sent_ts, due_ts) DESC LIMIT ?",
            (limit,))]


def all_memos(limit: int = 300) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM memos WHERE deleted=0 ORDER BY created_ts DESC LIMIT ?", (limit,))]


def delete_memo_any(mid: int) -> bool:
    with conn() as c:
        return c.execute("UPDATE memos SET deleted=1 WHERE id=? AND deleted=0", (mid,)).rowcount > 0


def due_reminders(now: float) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM reminders WHERE status='pending' AND due_ts<=? ORDER BY due_ts", (now,))]


def next_due_ts() -> float | None:
    with conn() as c:
        r = c.execute("SELECT MIN(due_ts) FROM reminders WHERE status='pending'").fetchone()
        return r[0] if r and r[0] is not None else None


# ---------------------------------------------------------------- memos

def add_memo(person_key: str, person_name: str, chat_key: str, content: str) -> int:
    with conn() as c:
        cur = c.execute("INSERT INTO memos (person_key, person_name, chat_key, content, created_ts)"
                        " VALUES (?,?,?,?,?)", (person_key, person_name, chat_key, content, time.time()))
        return int(cur.lastrowid)


def search_memos(person_key: str, words: list[str], limit: int = 20) -> list[dict]:
    q, args = "SELECT * FROM memos WHERE person_key=? AND deleted=0", [person_key]
    for w in words:
        q += " AND content LIKE ?"
        args.append(f"%{w}%")
    with conn() as c:
        return [dict(r) for r in c.execute(q + " ORDER BY created_ts DESC LIMIT ?", (*args, limit))]


def get_facts(person_key: str) -> list[dict]:
    with conn() as c:
        r = c.execute("SELECT facts FROM person_memory WHERE person_key=?", (person_key,)).fetchone()
    return json.loads(r["facts"]) if r else []


def set_facts(person_key: str, person_name: str, facts: list[dict]) -> None:
    with conn() as c:
        c.execute("INSERT INTO person_memory (person_key, person_name, facts, updated_ts) VALUES (?,?,?,?)"
                  " ON CONFLICT(person_key) DO UPDATE SET person_name=excluded.person_name,"
                  " facts=excluded.facts, updated_ts=excluded.updated_ts",
                  (person_key, person_name, json.dumps(facts, ensure_ascii=False), time.time()))


def get_chat_memory(chat_key: str) -> dict:
    with conn() as c:
        r = c.execute("SELECT * FROM chat_memory WHERE chat_key=?", (chat_key,)).fetchone()
    return dict(r) if r else {"chat_key": chat_key, "summary": "", "upto_ts": 0.0}


def set_chat_memory(chat_key: str, summary: str, upto_ts: float) -> None:
    with conn() as c:
        c.execute("INSERT INTO chat_memory (chat_key, summary, upto_ts, updated_ts) VALUES (?,?,?,?)"
                  " ON CONFLICT(chat_key) DO UPDATE SET summary=excluded.summary,"
                  " upto_ts=excluded.upto_ts, updated_ts=excluded.updated_ts",
                  (chat_key, summary, upto_ts, time.time()))


# ---------------------------------------------------------------- settings / people / usage

def move_private_chat(old_key: str, new_key: str, old_chat: str, new_chat: str) -> int:
    """A private chat got a new title: pending reminders, memos and the chat summary follow it.
    Returns how many reminders moved."""
    with conn() as c:
        n = c.execute("UPDATE reminders SET chat=?, chat_key=?, "
                      "person_name=CASE WHEN person_name=? THEN ? ELSE person_name END "
                      "WHERE chat_key=? AND is_group=0 AND status='pending'",
                      (new_chat, new_key, old_chat, new_chat, old_key)).rowcount
        c.execute("UPDATE memos SET chat_key=? WHERE chat_key=?", (new_key, old_key))
        if not c.execute("SELECT 1 FROM chat_memory WHERE chat_key=?", (new_key,)).fetchone():
            c.execute("UPDATE chat_memory SET chat_key=? WHERE chat_key=?", (new_key, old_key))
    return n


def get_setting(key: str, default=None):
    with conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(r["value"]) if r else default


def set_setting(key: str, value) -> None:
    with conn() as c:
        c.execute("INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value, ensure_ascii=False)))


def get_person(person_key: str) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM people WHERE person_key=?", (person_key,)).fetchone()
    return dict(r) if r else None


def all_people() -> dict[str, dict]:
    with conn() as c:
        return {r["person_key"]: dict(r) for r in c.execute("SELECT * FROM people")}


def upsert_person(person_key: str, **fields) -> None:
    cur = get_person(person_key) or {"name": "", "wxid": "", "relation": "", "notes": ""}
    cur.update({k: v for k, v in fields.items() if v is not None})
    with conn() as c:
        c.execute("INSERT INTO people (person_key, name, wxid, relation, notes, updated_ts) VALUES (?,?,?,?,?,?)"
                  " ON CONFLICT(person_key) DO UPDATE SET name=excluded.name, wxid=excluded.wxid,"
                  " relation=excluded.relation, notes=excluded.notes, updated_ts=excluded.updated_ts",
                  (person_key, cur["name"], cur["wxid"], cur["relation"], cur["notes"], time.time()))


def usage_today(day: str, person_key: str) -> dict:
    with conn() as c:
        r = c.execute("SELECT replies, notified FROM usage WHERE day=? AND person_key=?", (day, person_key)).fetchone()
    return {"replies": r["replies"], "notified": bool(r["notified"])} if r else {"replies": 0, "notified": False}


def add_usage(day: str, person_key: str, replies: int = 0, notified: bool | None = None) -> None:
    with conn() as c:
        c.execute("INSERT INTO usage (day, person_key, replies, notified) VALUES (?,?,?,?)"
                  " ON CONFLICT(day, person_key) DO UPDATE SET replies=replies+excluded.replies,"
                  " notified=MAX(notified, excluded.notified)",
                  (day, person_key, replies, int(bool(notified))))
        c.execute("DELETE FROM usage WHERE day < date(?, '-40 days')", (day,))


def delete_memo(person_key: str, mid: int) -> bool:
    with conn() as c:
        cur = c.execute("UPDATE memos SET deleted=1 WHERE id=? AND person_key=? AND deleted=0",
                        (mid, person_key))
        return cur.rowcount > 0


# ---------------------------------------------------------------- ledger

def add_expense(person_key: str, person_name: str, amount: float, currency: str, category: str, note: str,
                spent_ts: float) -> int:
    with conn() as c:
        cur = c.execute("INSERT INTO expenses (person_key, person_name, amount, currency, category, note, spent_ts,"
                        " created_ts) VALUES (?,?,?,?,?,?,?,?)",
                        (person_key, person_name, amount, currency, category, note, spent_ts, time.time()))
        return cur.lastrowid


def expenses_between(person_key: str, start: float, end: float) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM expenses WHERE person_key=? AND deleted=0 AND spent_ts>=? AND spent_ts<?"
                         " ORDER BY spent_ts DESC, id DESC", (person_key, start, end)).fetchall()
    return [dict(r) for r in rows]


def last_currency(person_key: str) -> str:
    with conn() as c:
        r = c.execute("SELECT currency FROM expenses WHERE person_key=? AND deleted=0 AND currency<>''"
                      " ORDER BY id DESC LIMIT 1", (person_key,)).fetchone()
    return r["currency"] if r else ""


def delete_expense(person_key: str, eid: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM expenses WHERE id=? AND person_key=? AND deleted=0", (eid, person_key)).fetchone()
        if r:
            c.execute("UPDATE expenses SET deleted=1 WHERE id=?", (eid,))
    return dict(r) if r else None


# ---------------------------------------------------------------- lists

def list_add(owner_key: str, list_name: str, items: list[str], added_by: str) -> None:
    now = time.time()
    with conn() as c:
        c.executemany("INSERT INTO list_items (owner_key, list_name, item, added_by, created_ts) VALUES (?,?,?,?,?)",
                      [(owner_key, list_name, it, added_by, now) for it in items])


def list_items(owner_key: str, list_name: str | None = None) -> list[dict]:
    with conn() as c:
        if list_name is None:
            rows = c.execute("SELECT * FROM list_items WHERE owner_key=? ORDER BY list_name, done, id",
                             (owner_key,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM list_items WHERE owner_key=? AND list_name=? ORDER BY done, id",
                             (owner_key, list_name)).fetchall()
    return [dict(r) for r in rows]


def list_set_done(ids: list[int], done: bool = True) -> None:
    with conn() as c:
        c.executemany("UPDATE list_items SET done=?, done_ts=? WHERE id=?",
                      [(1 if done else 0, time.time() if done else None, i) for i in ids])


def list_remove(ids: list[int]) -> None:
    with conn() as c:
        c.executemany("DELETE FROM list_items WHERE id=?", [(i,) for i in ids])
