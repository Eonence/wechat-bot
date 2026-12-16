"""JSON API for the phone apps, plus the web app (brain/web/) for iPhone and any browser.

Served on $APP_PORT (8810); the phone reaches it through the tailscale container
(https://<TS_HOSTNAME>.<Tailnet DNS name> -> brain:8810, see docker-compose.yml).
Every call needs `Authorization: Bearer $APP_TOKEN`. Path segments are URL-encoded
(person keys look like "id:wxid_abc", chat keys can be Chinese).

    GET    /api/status
    GET    /api/reminders                    pending + recently finished (reminders and tasks)
    POST   /api/reminders                    {chat, isGroup, mention, content, time, repeat, kind}
                                             repeat: none|daily|weekdays|weekly|monthly|yearly|days:1,3,5|lunar:8-15
                                             or perDay {"1": "周一的内容", "3": "..."} + time (its clock
                                             time is used): one weekly reminder per day
    PUT    /api/reminders/<id>               {content?, time?, repeat?}
    DELETE /api/reminders/<id>
    GET    /api/memos | POST {content} | DELETE /api/memos/<id>
    GET    /api/chats                        conversations with their last message
    GET    /api/chats/<key>/messages?limit=&before=
    GET    /api/people                       everyone seen or in 通讯录, with relation / notes / facts
    PUT    /api/people/<key>                 {relation?, notes?}
    GET    /api/contacts                     pick list: friends, groups, recent chats
    POST   /api/contacts/sync                read WeChat's 通讯录 again (takes a few seconds)
    GET    /api/settings | PUT {replyTo?, limits?}
    POST   /api/owners/bind                  one-time code; the new owner sends "绑定 <code>" to the bot
    DELETE /api/owners/bind                  void the code (the phone closed the dialog)
    POST   /api/owners                       {wxid, name?} add an owner by hand
    POST   /api/owners/admin                 {wxid} the owner who gets system notices
    DELETE /api/owners/<wxid>
"""

from __future__ import annotations

import hmac
import json
import os
import re
import threading
import time
import urllib.parse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import contacts
import db
import llm
import memory
import settings
import store
import tools
import version
import voice

APP_PORT = int(os.environ.get("APP_PORT", "8810"))
# The web app: only these files are served (from web-custom/ first: this install's own icon / name).
WEB_DIRS = [os.path.join(os.path.dirname(os.path.abspath(__file__)), d) for d in ("web-custom", "web")]
WEB_FILES = {
    "index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8",
    "app.css": "text/css; charset=utf-8", "sw.js": "text/javascript; charset=utf-8",
    "manifest.webmanifest": "application/manifest+json", "icon-192.png": "image/png",
    "icon-512.png": "image/png", "apple-touch-icon.png": "image/png",
}
WEB_HEADERS = {
    # Everything from WeChat is untrusted text: no inline scripts, nothing from other origins.
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
                               "img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
    "Cache-Control": "no-cache",
}
APP_TOKEN = os.environ.get("APP_TOKEN", "")
MAX_BODY = 1_000_000


class ApiError(Exception):
    def __init__(self, code: int, msg: str):
        super().__init__(msg)
        self.code = code


def _chat_key(title: str) -> str:
    first = (title or "").strip().split("\n")[0]
    return " ".join(re.sub(r"\s*[(（]\d+[)）]\s*$", "", first).split()).lower()


def _local(ts: float) -> str:
    return datetime.fromtimestamp(ts, tools.TZ).strftime("%Y-%m-%d %H:%M")


def _reminder(r: dict) -> dict:
    return {"id": r["id"], "kind": r.get("kind") or "remind", "chat": r["chat"], "isGroup": bool(r["is_group"]),
            "mention": r["person_name"], "content": r["content"], "time": _local(r["due_ts"]),
            "display": tools.fmt(r["due_ts"]), "repeat": r["repeat"], "repeatText": tools.repeat_cn(r["repeat"]),
            "status": r["status"],
            "sent": tools.fmt(r["sent_ts"]) if r.get("sent_ts") else ""}


# ---------------------------------------------------------------- chats and people

def _title(key: str, items: list[dict]) -> tuple[str, bool]:
    titles = [it["chat"] for it in items if it.get("chat")]
    # Older items have no "group" flag; there a 微信号 on a message meant a group.
    group = any(it.get("group") for it in items) or any(it.get("senderId") for it in items if "group" not in it)
    title = re.sub(r"\s*[(（]\d+[)）]\s*$", "", titles[-1]) if titles else _known_title(key)
    return title, group


def _known_title(key: str) -> str:
    """Older items don't carry the chat title; find its proper spelling elsewhere."""
    rt = settings.reply_to()
    c = contacts.cached()
    names = c.get("groups", []) + c.get("friends", []) + rt["groups"] + rt["private"] + settings.owner_chats()
    names += [r["chat"] for r in db.pending_reminders() + db.recent_reminders()]
    hit = next((n for n in names if n and _chat_key(n) == key), key)
    return re.sub(r"\s*[(（]\d+[)）]\s*$", "", hit)


def chats() -> list[dict]:
    out = []
    for key in store.chat_keys():
        items = store.all_items(key)
        if not items:
            continue
        title, group = _title(key, items)
        last = items[-1]
        out.append({"key": key, "title": title, "isGroup": group, "count": len(items),
                    "last": {"role": last.get("role"), "sender": last.get("sender", ""),
                             "text": _preview(last), "time": _local(last.get("ts") or 0)},
                    "lastTs": last.get("ts") or 0})
    return sorted(out, key=lambda c: c["lastTs"], reverse=True)


def memo_list() -> list[dict]:
    """Memos, each with the chat it was written in (title, group?) so the app can turn it
    into a reminder sent back to that chat. Memos added in the app have no chat."""
    memos = db.all_memos()
    where = {}
    for key in {m["chat_key"] for m in memos}:
        items = store.all_items(key) if key and key != "app" else []
        where[key] = _title(key, items) if items else ("", False)
    return [{"id": m["id"], "person": m["person_name"], "content": m["content"], "saved": tools.fmt(m["created_ts"]),
             "chat": where[m["chat_key"]][0], "isGroup": where[m["chat_key"]][1]} for m in memos]


def _preview(it: dict) -> str:
    kind = it.get("type", "text")
    return {"image": "[图片]", "sticker": "[表情]", "file": f"[文件] {it.get('fileName', '')}",
            "voice": f"[语音] {it.get('text', '')}"}.get(kind, it.get("text", ""))[:120]


def messages(key: str, limit: int, before: int | None) -> dict:
    items = store.all_items(key)
    end = len(items) if before is None else max(0, min(before, len(items)))
    start = max(0, end - limit)
    people = db.all_people()
    rows = []
    for i in range(start, end):
        it = items[i]
        p = memory.person_of(it, key)
        rows.append({"index": i, "role": it.get("role"), "sender": it.get("sender", "") if it.get("role") == "user"
                     else (llm.BOT_NAME or "机器人"), "relation": (people.get(p[0]) or {}).get("relation", "") if p else "",
                     "owner": bool(it.get("owner")), "type": it.get("type", "text"), "text": _preview(it)
                     if it.get("type") not in (None, "text") else it.get("text", ""),
                     "time": _local(it.get("ts") or 0), "actions": it.get("actions", [])})
    return {"key": key, "title": _title(key, items)[0], "messages": rows, "start": start, "total": len(items)}


def people() -> list[dict]:
    known = db.all_people()
    found: dict[str, dict] = {}
    for key in store.chat_keys():
        items = store.all_items(key)
        title, _ = _title(key, items)
        for it in items:
            p = memory.person_of(it, key)
            if not p or p[0] == "owner":
                continue
            e = found.setdefault(p[0], {"key": p[0], "name": p[1], "wxid": it.get("senderId", ""),
                                        "chats": [], "lastSeen": 0})
            e["name"] = p[1] or e["name"]
            e["wxid"] = it.get("senderId") or e["wxid"]
            if title not in e["chats"]:
                e["chats"].append(title)
            e["lastSeen"] = max(e["lastSeen"], it.get("ts") or 0)
    # A private chat read before senders were resolved there shows up as "chat:<key>"
    # next to the same person's "id:<微信号>": keep the 微信号 one.
    for k in [k for k in found if k.startswith("chat:")]:
        e = found[k]
        if any(o is not e and o["wxid"] and e["name"] in (o["name"], *o["chats"]) for o in found.values()):
            row = known.get(k) or {}
            twin = next(o for o in found.values() if o is not e and o["wxid"] and e["name"] in (o["name"], *o["chats"]))
            if (row.get("relation") or row.get("notes")) and not (known.get(twin["key"]) or {}).get("relation"):
                db.upsert_person(twin["key"], relation=row.get("relation", ""), notes=row.get("notes", ""))
                known[twin["key"]] = db.get_person(twin["key"])
            del found[k]
    # Friends from 通讯录 who never talked to the bot: label them under "chat:<key>";
    # the label moves to their 微信号 once they do (app.py _remember_person).
    names = {e["name"] for e in found.values()} | {c for e in found.values() for c in e["chats"]}
    for name in contacts.cached().get("friends", []):
        if name not in names and name != settings.OWNER_CHAT:
            k = f"chat:{_chat_key(name)}"
            found[k] = {"key": k, "name": name, "wxid": "", "chats": [], "lastSeen": 0}
    out = []
    for k, e in found.items():
        row = known.get(k) or {}
        out.append({**e, "relation": row.get("relation", ""), "notes": row.get("notes", ""),
                    "isOwner": settings.is_owner_id(e["wxid"]),
                    "facts": memory.facts_for(k), "lastSeen": _local(e["lastSeen"]) if e["lastSeen"] else ""})
    return sorted(out, key=lambda e: (not e["isOwner"], not e["lastSeen"], e["name"]))


def contact_list() -> dict:
    """Everyone the bot can send to: 通讯录 friends and groups, plus every chat in the history."""
    rel = {}
    for p in people():
        if p["relation"] or p["isOwner"]:
            for n in [p["name"], *p["chats"]]:
                rel.setdefault(n, {"relation": p["relation"], "isOwner": p["isOwner"]})
    entries: dict[tuple[str, bool], dict] = {}

    def add(name: str, group: bool, last: float = 0) -> None:
        name = re.sub(r"\s*[(（]\d+[)）]\s*$", "", (name or "").strip())   # "群名(3)" -> "群名"
        if not name or name == "*":
            return
        e = entries.setdefault((name, group), {"name": name, "isGroup": group, "lastTs": 0,
                                               **({} if group else rel.get(name, {}))})
        e["lastTs"] = max(e["lastTs"], last)

    c = contacts.cached()
    for n in c.get("friends", []):
        add(n, False)
    for n in c.get("groups", []):
        add(n, True)
    for ch in chats():
        add(ch["title"], ch["isGroup"], ch["lastTs"])
    rt = settings.reply_to()
    for n in rt["private"]:
        add(n, False)
    for n in rt["groups"]:
        add(n, True)
    for n in settings.owner_chats():
        add(n, False)
    add(settings.OWNER_CHAT, False)
    out = []
    for e in entries.values():
        e["recent"] = _local(e["lastTs"]) if e["lastTs"] else ""
        e.setdefault("relation", "")
        e.setdefault("isOwner", False)
        e["self"] = e["name"] == settings.OWNER_CHAT
        out.append(e)
    out.sort(key=lambda e: (not e["self"], -e["lastTs"], e["isGroup"], e["name"]))
    for e in out:
        e.pop("lastTs", None)
    return {"contacts": out, "syncedAt": _local(c["ts"]) if c.get("ts") else "", "syncing": contacts.syncing()}


# ---------------------------------------------------------------- routing

def api(method: str, path: str, query: dict, body: dict) -> dict:
    parts = [urllib.parse.unquote(p) for p in path.split("/") if p][1:]   # drop "api"
    res = parts[0] if parts else ""
    arg = parts[1] if len(parts) > 1 else None
    rid = int(arg) if arg and arg.isdigit() else None

    if res == "status" and method == "GET":
        return {"version": version.VERSION, "model": llm.MODEL, "tz": tools.TZ.key, "voice": voice.enabled(),
                "voiceCreditsToday": round(voice.used_today()), "voiceDailyCredits": int(voice.DAILY_CHARS),
                "pendingReminders": len(db.pending_reminders()), "owners": settings.owners_view(),
                "botName": llm.BOT_NAME or "机器人"}

    if res == "reminders":
        if method == "GET":
            return {"pending": [_reminder(r) for r in db.pending_reminders()],
                    "recent": [_reminder(r) for r in db.recent_reminders()]}
        if method == "POST":
            chat = (body.get("chat") or "").strip()
            content = (body.get("content") or "").strip()
            kind = body.get("kind") or "remind"
            if kind not in ("remind", "task"):
                raise ApiError(400, "kind 只能是 remind 或 task")
            if not chat:
                raise ApiError(400, "要选发给谁")
            group = bool(body.get("isGroup"))
            mention = (body.get("mention") or "").strip() if group else chat
            if group and not mention:
                raise ApiError(400, "群里要选一个 @ 的人")
            try:
                due = tools._parse_time(body.get("time", ""))
            except ValueError as e:
                raise ApiError(400, str(e))
            per_day = {int(k): (v or "").strip() for k, v in (body.get("perDay") or {}).items()
                       if str(k).isdigit() and 1 <= int(k) <= 7 and (v or "").strip()}
            if per_day:   # a different text for each chosen weekday: one weekly reminder per day
                made = []
                now = time.time()
                for day, text in sorted(per_day.items()):
                    first = tools.align_first(due, f"days:{day}")
                    if first < now:
                        first = tools.next_occurrence(first, f"days:{day}", now)
                    rid_new = db.add_reminder(chat, _chat_key(chat), group, "app", mention or chat, text, first,
                                              f"days:{day}", kind=kind)
                    made.append(_reminder(db.get_reminder(rid_new)))
                return {"ok": True, "reminders": made}
            if not content:
                raise ApiError(400, "要填内容")
            try:
                repeat = tools.normalize_repeat(body.get("repeat") or "none")
            except ValueError as e:
                raise ApiError(400, str(e))
            due = tools.align_first(due, repeat)
            anchor = datetime.fromtimestamp(due, tools.TZ).day if repeat in ("monthly", "yearly") else None
            if due < time.time() - 60:
                if repeat == "none":
                    raise ApiError(400, "这个时间已经过去了")
                due = tools.next_occurrence(due, repeat, time.time(), anchor)
            new_id = db.add_reminder(chat, _chat_key(chat), group, "app", mention or chat, content, due, repeat,
                                     kind=kind, anchor_day=anchor)
            return {"ok": True, "reminder": _reminder(db.get_reminder(new_id))}
        if rid is not None:
            r = db.get_reminder(rid)
            if not r or r["status"] != "pending":
                raise ApiError(404, "没有这个待发的提醒")
            if method == "DELETE":
                db.set_reminder(rid, status="cancelled")
                return {"ok": True}
            if method == "PUT":
                fields = {}
                if body.get("content"):
                    fields["content"] = body["content"].strip()
                try:
                    if body.get("repeat"):
                        fields["repeat"] = tools.normalize_repeat(body["repeat"])
                    if body.get("time"):
                        fields["due_ts"] = tools.align_first(tools._parse_time(body["time"]),
                                                             fields.get("repeat", r["repeat"]))
                except ValueError as e:
                    raise ApiError(400, str(e))
                rep = fields.get("repeat", r["repeat"])
                if rep in ("monthly", "yearly") and ("due_ts" in fields or "repeat" in fields):
                    fields["anchor_day"] = datetime.fromtimestamp(fields.get("due_ts", r["due_ts"]), tools.TZ).day
                if "due_ts" in fields and fields["due_ts"] < time.time() - 60:
                    if rep == "none":
                        raise ApiError(400, "这个时间已经过去了")
                    fields["due_ts"] = tools.next_occurrence(fields["due_ts"], rep, time.time(),
                                                             fields.get("anchor_day"))
                if fields:
                    db.set_reminder(rid, **fields)
                return {"ok": True, "reminder": _reminder(db.get_reminder(rid))}

    if res == "memos":
        if method == "GET":
            return {"memos": memo_list()}
        if method == "POST":
            content = (body.get("content") or "").strip()
            if not content:
                raise ApiError(400, "备忘内容不能为空")
            return {"ok": True, "id": db.add_memo("owner", "机主", "app", content)}
        if method == "DELETE" and rid is not None:
            if not db.delete_memo_any(rid):
                raise ApiError(404, "没有这条备忘")
            return {"ok": True}

    if res == "chats" and method == "GET":
        if arg is None:
            return {"chats": chats()}
        if len(parts) > 2 and parts[2] == "messages":
            limit = max(1, min(200, int(query.get("limit", ["60"])[0])))
            before = int(query["before"][0]) if "before" in query else None
            return messages(arg, limit, before)

    if res == "people":
        if method == "GET":
            return {"people": people()}
        if method == "PUT" and arg:
            db.upsert_person(arg, relation=(body.get("relation") or "").strip()[:30],
                             notes=(body.get("notes") or "").strip()[:500])
            return {"ok": True}

    if res == "contacts":
        if method == "GET" and arg is None:
            return contact_list()
        if method == "POST" and arg == "sync":
            try:
                contacts.sync()
            except RuntimeError as e:
                raise ApiError(503, str(e))
            return contact_list()

    if res == "settings":
        if method == "GET":
            b = db.get_setting("bind", {})
            return {"owners": settings.owners_view(), "replyTo": settings.reply_to(), "limits": settings.limits(),
                    "ownerChat": settings.OWNER_CHAT,
                    "binding": {"active": settings.binding_active(), "expires": b.get("expires", 0)}}
        if method == "PUT":
            if "replyTo" in body:
                rt = body["replyTo"] or {}
                settings.set_reply_to(rt.get("private"), rt.get("groups"))
            if "limits" in body:
                settings.set_limits(body["limits"])
            return api("GET", "/api/settings", {}, {})

    if res == "owners":
        if method == "POST" and arg == "bind":
            return settings.new_bind_code()
        if method == "DELETE" and arg == "bind":
            db.set_setting("bind", {})
            return {"ok": True}
        if method == "POST" and arg == "admin":
            if not settings.set_admin((body.get("wxid") or "").strip()):
                raise ApiError(404, "没有这个主人")
            return {"ok": True, "owners": settings.owners_view()}
        if method == "POST" and arg is None:
            wxid = (body.get("wxid") or "").strip()
            if not wxid:
                raise ApiError(400, "要填微信号")
            settings.add_owner(wxid, body.get("name", ""), body.get("chat", ""))
            return {"ok": True, "owners": settings.owners_view()}
        if method == "DELETE" and arg:
            if not settings.remove_owner(arg):
                raise ApiError(404, "没有这个主人")
            return {"ok": True, "owners": settings.owners_view()}

    raise ApiError(404, "没有这个接口")


class Handler(BaseHTTPRequestHandler):
    server_version = "wechat-brain-api/1"

    def log_message(self, fmt, *args):
        pass

    def _json(self, code: int, obj: dict) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _static(self, path: str) -> None:
        name = path.lstrip("/") or "index.html"
        if name not in WEB_FILES:
            self._json(404, {"error": "not found"})
            return
        for d in WEB_DIRS:
            p = os.path.join(d, name)
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", WEB_FILES[name])
                self.send_header("Content-Length", str(len(data)))
                for k, v in WEB_HEADERS.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)
                return
        self._json(404, {"error": "not found"})

    def _handle(self, method: str) -> None:
        url = urllib.parse.urlsplit(self.path)
        if not url.path.startswith("/api/"):
            if method == "GET":
                self._static(url.path)
            else:
                self._json(404, {"error": "not found"})
            return
        given = self.headers.get("Authorization") or ""
        if not APP_TOKEN or not hmac.compare_digest(given.encode(), f"Bearer {APP_TOKEN}".encode()):
            self._json(401, {"error": "口令不对"})
            return
        body = {}
        if method in ("POST", "PUT"):
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = -1
            if length < 0:
                self._json(400, {"error": "bad Content-Length"})
                return
            if length > MAX_BODY:
                self._json(413, {"error": "too large"})
                return
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self._json(400, {"error": "bad json"})
                return
            if not isinstance(body, dict):
                self._json(400, {"error": "body must be a JSON object"})
                return
        try:
            self._json(200, api(method, url.path, urllib.parse.parse_qs(url.query), body))
        except ApiError as e:
            self._json(e.code, {"error": str(e)})
        except ValueError as e:
            self._json(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")

    def do_PUT(self):
        self._handle("PUT")

    def do_DELETE(self):
        self._handle("DELETE")


def serve(log) -> None:
    if not APP_TOKEN:
        log("APP_TOKEN is not set: phone app API disabled")
        return
    server = ThreadingHTTPServer(("0.0.0.0", APP_PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="app").start()
    log(f"phone app API on :{APP_PORT}")
