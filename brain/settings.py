"""Settings the phone app can change (stored in brain.db; .env values are the defaults).

    owners     [{"wxid": "...", "name": "...", "chat": "<private chat title>"}, ...]
               Owners are recognised only by WeChat ID (微信号), read from the
               profile card, never by nickname or remark (anyone can call
               themselves "爸爸"). Each is added with a one-time code from the
               phone app: they send "绑定 123456" to the bot in a private chat.
               (Older versions stored a single "owner"; it is read as a list of one.)
    replyTo    {"private": [...], "groups": [...]}   "*" = all
    limits     what other people (not the owner) may use, see DEFAULT_LIMITS
"""

from __future__ import annotations

import hmac
import os
import random
import re
import threading
import time

import db

OWNER_CHAT = os.environ.get("BOT_OWNER_CHAT", "文件传输助手")
DEFAULT_LIMITS = {
    "dailyReplies": 10,    # per person per day; 0 = no limit
    "voice": True,         # may ask for voice replies
    "web": True,           # may use web search / web fetch
    "reminders": False,    # may set reminders for themselves
    "memos": False,        # may keep memos (also expenses and lists)
    "tasks": False,        # may create scheduled AI tasks (they cost API calls every time)
}
BIND_TTL = 600
BIND_MAX_TRIES = 5      # wrong codes before the code is thrown away (6 digits: no guessing in 10 minutes)
_lock = threading.Lock()


def _split(s: str) -> list[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def owners() -> list[dict]:
    lst = db.get_setting("owners", None)
    if lst is None:  # one owner from before multi-owner support
        old = db.get_setting("owner", {})
        lst = [old] if old.get("wxid") else []
        db.set_setting("owners", lst)
    return [o for o in lst if o.get("wxid")]


def owner() -> dict:
    """The first owner (for log lines); {} when nobody is bound."""
    lst = owners()
    return lst[0] if lst else {"wxid": "", "name": "", "chat": ""}


def add_owner(wxid: str, name: str = "", chat: str = "") -> bool:
    """Add or update an owner. Returns False if this 微信号 was already an owner."""
    wxid = (wxid or "").strip()
    if not wxid:
        raise ValueError("微信号不能为空")
    entry = {"wxid": wxid, "name": (name or "").strip(), "chat": (chat or "").strip()}
    with _lock:
        lst = owners()
        for i, o in enumerate(lst):
            if o["wxid"] == wxid:
                lst[i] = {**o, **{k: v for k, v in entry.items() if v}}
                db.set_setting("owners", lst)
                return False
        db.set_setting("owners", lst + [entry])
    return True


def remove_owner(wxid: str) -> bool:
    with _lock:
        lst = owners()
        keep = [o for o in lst if o["wxid"] != wxid]
        db.set_setting("owners", keep)
    return len(keep) != len(lst)


def owner_chats() -> list[str]:
    return [o["chat"] for o in owners() if o.get("chat")]


def reply_to() -> dict:
    return db.get_setting("replyTo", {"private": _split(os.environ.get("BOT_PRIVATE_CHATS", "")),
                                      "groups": _split(os.environ.get("BOT_GROUPS", ""))})


def set_reply_to(private: list[str] | None = None, groups: list[str] | None = None) -> None:
    cur = reply_to()
    if private is not None:
        cur["private"] = [x.strip() for x in private if x.strip()]
    if groups is not None:
        cur["groups"] = [x.strip() for x in groups if x.strip()]
    db.set_setting("replyTo", cur)


def _flag(v) -> bool:
    """JSON true/false, or the strings "true"/"false" (bool("false") would be True)."""
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def limits() -> dict:
    return {**DEFAULT_LIMITS, **db.get_setting("limits", {})}


def set_limits(new: dict) -> dict:
    cur = limits()
    for k, v in (new or {}).items():
        if k not in DEFAULT_LIMITS:
            continue
        cur[k] = max(0, int(v)) if isinstance(DEFAULT_LIMITS[k], int) and not isinstance(DEFAULT_LIMITS[k], bool) \
            else _flag(v)
    db.set_setting("limits", cur)
    return cur


def is_owner_id(wxid: str) -> bool:
    return bool(wxid) and any(o["wxid"] == wxid for o in owners())


# ---------------------------------------------------------------- binding

def new_bind_code() -> dict:
    code = f"{random.SystemRandom().randint(0, 999999):06d}"
    expires = time.time() + BIND_TTL
    db.set_setting("bind", {"code": code, "expires": expires})
    return {"code": code, "expires": expires, "seconds": BIND_TTL}


def binding_active() -> bool:
    b = db.get_setting("bind", {})
    return bool(b.get("code")) and time.time() < b.get("expires", 0)


BIND_RE = re.compile(r"^\s*绑定\s*(\d{6})\s*$")


def try_bind(text: str, wxid: str, name: str, chat: str) -> str | None:
    """If `text` is "绑定 <valid code>", add the sender as an owner. Returns a reply, or None."""
    m = BIND_RE.match(text or "")
    if not m:
        return None
    with _lock:
        b = db.get_setting("bind", {})
        if not b.get("code") or time.time() > b.get("expires", 0):
            return "这个绑定码不对或者已经过期啦，在手机 APP 里重新生成一个吧。"
        if not hmac.compare_digest(m.group(1), b["code"]):
            tries = b.get("tries", 0) + 1
            if tries >= BIND_MAX_TRIES:
                db.set_setting("bind", {})  # too many wrong guesses: void it
                return "绑定码错了太多次，这个码已经作废，在手机 APP 里重新生成一个吧。"
            db.set_setting("bind", {**b, "tries": tries})
            return "这个绑定码不对或者已经过期啦，在手机 APP 里重新生成一个吧。"
        if not wxid:
            return "我还没读到你的微信号，过几秒再发一次「绑定 + 验证码」试试？"
        db.set_setting("bind", {})
    if not add_owner(wxid, name, chat):
        return f"你（微信号 {wxid}）本来就是我的主人呀~"
    return f"绑定成功！以后你（微信号 {wxid}）就是我的主人啦~"
