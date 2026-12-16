"""Settings the phone app can change (stored in brain.db; .env values are the defaults).

    owners     [{"wxid": "...", "name": "...", "chat": "<private chat title>"}, ...]
               Owners are recognised only by WeChat ID (微信号), read from the
               profile card, never by nickname or remark (anyone can call
               themselves "爸爸"). Each is added with a one-time code from the
               phone app: they send "绑定 123456" to the bot in a private chat.
               (Older versions stored a single "owner"; it is read as a list of one.)
    admin      微信号 of the owner who gets system notices (a reminder that could not be sent...).
               Picked in the phone app; unset or no longer an owner = the first owner.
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
import unicodedata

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
        if db.get_setting("admin", "") == wxid:
            db.set_setting("admin", "")
    return len(keep) != len(lst)


def owner_chats() -> list[str]:
    return [o["chat"] for o in owners() if o.get("chat")]


def set_owner_chat(wxid: str, chat: str) -> bool:
    """An owner wrote to the bot in their private chat: that title is their chat (owners added
    by hand in the app have none, or a mistyped one). Returns True if it changed."""
    chat = (chat or "").strip()
    with _lock:
        lst = owners()
        for i, o in enumerate(lst):
            if o["wxid"] == wxid and chat and o.get("chat") != chat:
                lst[i] = {**o, "chat": chat}
                db.set_setting("owners", lst)
                return True
    return False


def admin() -> dict:
    """The owner who gets system notices: the one picked in the app, else the first; {} if none."""
    lst = owners()
    picked = db.get_setting("admin", "")
    return next((o for o in lst if o["wxid"] == picked), lst[0] if lst else {})


def set_admin(wxid: str) -> bool:
    with _lock:
        if not any(o["wxid"] == wxid for o in owners()):
            return False
        db.set_setting("admin", wxid)
    return True


def owners_view() -> list[dict]:
    """Owners for the phone app, the admin marked."""
    a = admin().get("wxid")
    return [{**o, "admin": o["wxid"] == a} for o in owners()]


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


# "绑定 123456" as people really type it: "绑定：123456", "绑定码 123 456", "绑定123456。",
# full-width digits from a Chinese keyboard, or just the six digits.
BIND_RE = re.compile(r"^(绑定\s*(?:验证码|码)?)?[\s:：]*((?:[0-9]\s*){6})[\s。.!！~～]*$")
# "绑定" followed by a number of the wrong length: a typo, not a guess (doesn't use up a try).
BIND_LOOSE_RE = re.compile(r"^绑定\s*(?:验证码|码)?[\s:：]*[0-9][0-9\s]*[\s。.!！~～]*$")
NO_BINDING = "现在没有在等绑定，验证码可能已经过期或作废了。要绑定的话，在手机 APP 里「添加主人」重新生成一个吧。"
BIND_FORMAT = "绑定码是 6 位数字，照手机 APP 上显示的发「绑定 123456」这样就行。"


def _bind_match(text: str):
    return BIND_RE.match(unicodedata.normalize("NFKC", text or "").strip())


def says_bind(text: str) -> bool:
    """"绑定" + a number (any length; not a bare number: that could be anything)."""
    return bool(BIND_LOOSE_RE.match(unicodedata.normalize("NFKC", text or "").strip()))


def try_bind(text: str, wxid: str, name: str, chat: str) -> str | None:
    """While a code is waiting: if `text` is a code, check it and add the sender as an owner.
    Returns a reply, or None if `text` is not a code."""
    m = _bind_match(text)
    if not m:
        return None
    given = re.sub(r"\s", "", m.group(2))
    with _lock:
        b = db.get_setting("bind", {})
        if not b.get("code") or time.time() > b.get("expires", 0):
            return NO_BINDING
        if not hmac.compare_digest(given.encode(), b["code"].encode()):
            tries = b.get("tries", 0) + 1
            if tries >= BIND_MAX_TRIES:
                db.set_setting("bind", {})  # too many wrong guesses: void it
                return "绑定码错了太多次，这个码已经作废了。在手机 APP 里「添加主人」重新生成一个吧。"
            db.set_setting("bind", {**b, "tries": tries})
            return f"绑定码不对哦，对一下手机 APP 上显示的 6 位数字再发一次（还能试 {BIND_MAX_TRIES - tries} 次）。"
        if not wxid:
            return "我还没读到你的微信号，过几秒再发一次「绑定 + 验证码」试试？"
        db.set_setting("bind", {})
    if not add_owner(wxid, name, chat):
        return f"你（微信号 {wxid}）本来就是我的主人呀~"
    return f"绑定成功！以后你（微信号 {wxid}）就是我的主人啦~"


# ---------------------------------------------------------------- renamed chats

def rename_chat(old_key: str, new_chat: str, key_of) -> list[str]:
    """A private chat changed its title (the contact's remark was changed): keep it in the
    reply list and as the owner's chat. Returns what was changed."""
    changed = []
    with _lock:
        rt = reply_to()
        if any(key_of(n) == old_key for n in rt["private"]):
            rt["private"] = list(dict.fromkeys(new_chat if key_of(n) == old_key else n for n in rt["private"]))
            db.set_setting("replyTo", rt)
            changed.append("回复名单")
        lst = owners()
        if any(key_of(o.get("chat", "")) == old_key for o in lst):
            db.set_setting("owners", [{**o, "chat": new_chat} if key_of(o.get("chat", "")) == old_key else o
                                      for o in lst])
            changed.append("主人的聊天")
    return changed
