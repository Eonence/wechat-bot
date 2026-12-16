"""Brain: decides when to reply, keeps per-chat history, asks the model, sends via the bridge.

    POST /event   (from the bridge, header X-Bot-Token)  -> queued
    GET  /watch   (from the bridge) which chats to open
    GET  /health

When does it reply?
    owner          the owner's WeChat account (by 微信号, see settings.py), in private or when @-ing
                   in a group; and the bot account itself in BOT_OWNER_CHAT (文件传输助手)
    private chat   the chat is in settings replyTo.private ("*" = every private chat)
    group          someone @-mentions this account and the group is in replyTo.groups ("*" = all)
Other people are limited by settings limits (daily replies, voice, web, tools), editable
in the phone app. Everything the watcher sees is stored as context, replied to or not.
"""

from __future__ import annotations

import base64
import collections
import hmac
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import appapi
import version
import contacts
import content
import db
import humanize
import llm
import memory
import settings
import lunar
import shopping
import store
import tools
import voice

TOKEN = os.environ.get("BRIDGE_TOKEN", "")
BRIDGE_URL = os.environ.get("BRIDGE_URL", "http://wechat:8700").rstrip("/")
PORT = int(os.environ.get("BRAIN_PORT", "8800"))
TZ = ZoneInfo(os.environ.get("TZ", "Asia/Shanghai"))

OWNER_CHAT = settings.OWNER_CHAT
LIMIT_NOTICE = "今天能陪你聊的次数用完啦，明天再来找我吧~"
# When the model cannot answer (API down / overloaded after retries): better than silence.
TROUBLE_NOTICE = "抱歉，我这会儿有点卡，没能回上你，过几分钟再问我一次吧~"
TROUBLE_EVERY = 600       # at most once per chat in this many seconds
BIND_HINT_EVERY = 600     # "no binding is waiting": at most once per chat in this many seconds

DEBOUNCE = float(os.environ.get("BOT_DEBOUNCE", "2.0"))  # wait for a burst of messages to finish
# After a picture / file / sticker people usually type the question next: wait longer.
MEDIA_DEBOUNCE = float(os.environ.get("BOT_MEDIA_DEBOUNCE", "8.0"))
HISTORY = int(os.environ.get("BOT_HISTORY", "40"))       # stored items sent as context
MEDIA_WINDOW = 4          # only the newest few pictures / files are attached
MAX_REPLIES_PER_MIN = 6   # per chat; a safety net against reply loops
MAX_REPLY_CHARS = 1800
WEEKDAYS = "一二三四五六日"
SKIP_MARK = "[不发送]"   # a conditional scheduled task whose condition isn't met answers just this


def lunar_today(now: datetime) -> str:
    try:
        return "，" + lunar.describe(now.date())
    except ValueError:
        return ""
# Messages that probably need the reminder / memo tools.
TOOL_INTENT = re.compile(r"提醒我|提醒他|提醒她|提醒一下|设.{0,4}提醒|闹钟|叫我|记一下|记下|记住|帮我记|备忘|"
                         r"取消|删掉|删除|忘掉|忘了我|别记|有哪些提醒|定时|每天.{0,12}(帮我|给我|发)|"
                         r"每周.{0,12}(帮我|给我|发)|工作日.{0,12}(帮我|给我|发)|"
                         r"记账|记一笔|花了|收入|账单|开销|清单|买好了|加到|划掉|生日|纪念日|农历|"
                         r"总结一下|聊了什么|说了什么|谁说过|算一下|多少钱一个|平摊|AA")
VOICE_REQUEST = re.compile(r"(发|来)(个|条|段|一个|一条|一段)?语音|语音(回|说|讲|告诉|聊|给我|跟我|和我|对我)|用语音|"
                           r"(说|念|读|唱)给我听|听听你的声音|听你说")
VOICE_MIRROR = os.environ.get("BOT_VOICE_MIRROR", "0") == "1"   # answer voice messages with voice
VOICE_NOTE = ("\n这条回复会用语音发出（对方听到的是声音，不是文字）：写成适合念出来的口语，一两句话、80 字以内，"
              "不要列表、表情符号和括号说明，不提网站名，不夹英文单词。用到了联网查到的内容时，照样在最后另起一行写上来源网址："
              "网址不会被念出来，会在语音后面另外用文字发过去。")
URL = re.compile(r"https?://[^\s<>\"'，。；、！？）】]+")
# A reply that says it did something (set / saved / cancelled) — only then is a missing tool call a problem.
CLAIMS_DONE = re.compile(r"设好|设置好|记下|记好|记住了|存好|已取消|取消了|取消啦|删掉了|删好|删除了|删啦|"
                         r"建好|安排好|改好|添加了|加上了|会提醒你|到时候提醒|到点提醒")
# ...unless it is declining or only offering ("做不到…要的话我帮你设一个").
OFFERS = re.compile(r"要的话|要不要|需要的话|如果你想|可以帮你|可以给你|做不到|没法|不能|无法|暂时没有")
# Repeated in every request's final note: small models follow it there, not only in the system prompt.
LANG_NOTE = ("\n用对方说话的语言回复（通常是中文；对方要翻译成别的语言时照做）：网页上的外文内容翻成这种语言转述，"
             "不要原样贴外文句子。")


def is_latin(text: str) -> bool:
    """Mostly written in Latin letters (English, French...), not Chinese."""
    letters = sum(ch.isascii() and ch.isalpha() for ch in text)
    cjk = sum("\u3400" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" or "\uac00" <= ch <= "\ud7af" for ch in text)
    return letters >= 8 and letters > cjk * 3


NO_TOOL_NUDGE = ("\n注意：你上一次回答这条消息时没有调用任何工具。如果对方是要建、查、取消提醒，或者记、查、删备忘，"
                 "必须先调用对应的工具，拿到结果后再回复；如果确实不需要工具，就照常回复，但不要声称已经设好或记下了什么。")


def log(msg: str) -> None:
    print(datetime.now(TZ).strftime("%H:%M:%S"), "[brain]", msg, flush=True)


def norm(s: str) -> str:
    return " ".join((s or "").split()).strip().lower()


def chat_key(title: str) -> str:
    first = (title or "").strip().split("\n")[0]
    return norm(re.sub(r"\s*[(（]\d+[)）]\s*$", "", first))


def _allowed(names: list[str], key: str) -> bool:
    keys = {chat_key(n) for n in names if n.strip()}
    return "*" in keys or key in keys


# ---------------------------------------------------------------- history -> model messages

def _ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime("%m-%d %H:%M")


def _label(it: dict, chat_key_: str, people: dict) -> str:
    """[12-12 15:00 小明（爸爸）] — relation set on the phone; （主人） for the owner."""
    name = it.get("sender") or "?"
    extra = ""
    if it.get("owner"):
        extra = "（主人）"
    else:
        p = memory.person_of(it, chat_key_)
        rel = (people.get(p[0]) or {}).get("relation") if p else ""
        if rel:
            extra = f"（{rel}）"
    return f"[{_ts(it['ts'])} {name}{extra}]"


def in_reply_order(items: list[dict]) -> list[dict]:
    """History is stored in the order things were sent. A reply that took a while to write lands
    after messages that came in meanwhile, and a reminder can land between a message and its
    answer. For the model, each bot message goes right after the newest message it had seen
    ("upto"; 0 for reminders and task results), so whatever is still unanswered comes last.
    Older items without "upto" stay where they are."""
    out: list[dict] = []
    for it in items:
        if it.get("role") == "assistant" and "upto" in it:
            i = len(out)
            while i and out[i - 1].get("role") == "user" and out[i - 1].get("ts", 0) > (it["upto"] or 0):
                i -= 1
            out.insert(i, it)
        else:
            out.append(it)
    return out


def answered(items: list[dict], to: str, since: float) -> bool:
    """Has a reply to `to` (a due key) already answered everything up to `since`?"""
    return any(it.get("role") == "assistant" and it.get("to") == to and (it.get("upto") or 0) >= since
               for it in items)


def build_messages(items: list[dict], chat_key_: str = "", people: dict | None = None) -> list[dict]:
    people = people if people is not None else db.all_people()
    media_idx = [i for i, it in enumerate(items) if it.get("image") or it.get("file")]
    attach = set(media_idx[-MEDIA_WINDOW:])
    msgs: list[dict] = []
    for i, it in enumerate(items):
        role = it["role"]
        if role == "assistant":
            blocks = [{"type": "text", "text": it["text"] or "（空）"}]
            if it.get("actions"):
                blocks.append({"type": "text", "text": "〔操作记录：" + "；".join(it["actions"]) + "〕"})
        else:
            label = _label(it, chat_key_, people)
            kind, text = it.get("type", "text"), it.get("text", "")
            blocks = []
            if kind == "voice":
                blocks.append({"type": "text", "text": f"{label} [语音] {text or '（没转出文字）'}"})
            elif kind in ("image", "sticker"):
                blocks.append({"type": "text", "text": f"{label} [{'图片' if kind == 'image' else '表情'}]"})
                if i in attach and it.get("image"):
                    try:
                        blocks.append(content.image_block(it["image"]))
                    except Exception as e:  # noqa: BLE001 - keep the conversation going
                        blocks.append({"type": "text", "text": f"（图片读取失败：{e}）"})
            elif kind == "file":
                name = it.get("fileName") or "文件"
                blocks.append({"type": "text", "text": f"{label} [文件 {name}]"})
                if i in attach and it.get("file"):
                    try:
                        blocks.extend(content.file_blocks(it["file"], name))
                    except Exception as e:  # noqa: BLE001
                        blocks.append({"type": "text", "text": f"（文件读取失败：{e}）"})
                elif not it.get("file"):
                    blocks.append({"type": "text", "text": "（文件没有下载下来）"})
            else:
                blocks.append({"type": "text", "text": f"{label} {text or '（空）'}"})
        if msgs and msgs[-1]["role"] == role:
            msgs[-1]["content"].extend(blocks)
        else:
            msgs.append({"role": role, "content": blocks})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    if msgs:
        # Cache breakpoint at the end of the stored history; the per-request
        # system note comes after it, so the next turn can reuse this prefix.
        msgs[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return msgs


def clean_reply(text: str) -> str:
    """WeChat shows plain text: drop Markdown leftovers, keep it to one message."""
    text = re.sub(r"〔操作记录[:：][^〕]*〕", "", text)  # history annotation, never for the chat
    text = re.sub(r"```[a-zA-Z]*\n?", "", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"(?m)^#{1,6}\s+", "", text)
    text = re.sub(r"\[([^\]\n]*)\]\((https?://[^)\s]+)\)", lambda m: f"{m[1]} {m[2]}" if m[1] and m[1] != m[2]
                  else m[2], text)                                     # [title](url) -> title url
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) > MAX_REPLY_CHARS:
        # Keep the source links at the end even when the text has to be cut.
        tail = re.search(r"(?:\n\s*(?:\S{0,12}\s*)?https?://\S+\s*)+$", text)
        links = tail.group(0).strip() if tail and len(tail.group(0)) < 600 else ""
        body = text[:tail.start()] if links else text
        room = MAX_REPLY_CHARS - len(links)
        cut = body[:room]
        stop = max(cut.rfind("。"), cut.rfind("\n"), cut.rfind("！"), cut.rfind("？"))
        text = (cut[:stop + 1] if stop > room // 2 else cut) + "\n……（太长了，先说到这里）" + ("\n" + links if links else "")
    return text


def memory_note(ctx: tools.Context, chat_key: str, items: list[dict]) -> str:
    """Long-term memory for this request: who is who (set on the phone), the speaker's
    fact card (group chats only see facts learned in groups) and the chat summary."""
    note = ""
    people = db.all_people()
    me = people.get(ctx.person_key) or {}
    if ctx.is_owner:
        note += f"\n\n{ctx.person_name} 是你的主人。"
    if me.get("relation") or me.get("notes"):
        note += f"\n\n主人告诉你：{ctx.person_name}" + (f" 是{me['relation']}" if me.get("relation") else "") \
            + (f"。{me['notes']}" if me.get("notes") else "")
    if ctx.group:  # who else is in this group, as the owner described them
        seen = {}
        for it in items:
            p = memory.person_of(it, chat_key)
            if p and p[0] != ctx.person_key and (people.get(p[0]) or {}).get("relation"):
                seen[p[1]] = people[p[0]]["relation"]
        if seen:
            note += "\n群里其他人：" + "，".join(f"{n}（{r}）" for n, r in seen.items())
    facts = memory.facts_for(ctx.person_key, scope="group" if ctx.group else None)
    if facts:
        note += (f"\n\n关于 {ctx.person_name} 你记得的事（从以往聊天里整理的，可能过时）：\n"
                 + "\n".join(f"- {f}" for f in facts[-25:]))
    summary = db.get_chat_memory(chat_key)["summary"]
    if summary:
        note += f"\n\n这个会话更早的内容摘要：{summary}"
    return note


# ---------------------------------------------------------------- bridge

def bridge_send(chat: str, text: str) -> dict:
    return bridge_post({"chat": chat, "text": text})


def bridge_send_voice(chat: str, audio: bytes) -> dict:
    return bridge_post({"chat": chat, "voiceBase64": base64.b64encode(audio).decode("ascii"),
                        "voiceName": "voice.mp3"})


def bridge_post(payload: dict) -> dict:
    req = urllib.request.Request(
        f"{BRIDGE_URL}/send", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Bot-Token": TOKEN}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read() or b"{}")
        except ValueError:
            return {"ok": False, "error": f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError) as e:
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------- brain

class Brain:
    def __init__(self) -> None:
        self.events: queue.Queue[dict] = queue.Queue()
        self.seen_ids: collections.deque = collections.deque(maxlen=2000)
        self.due: dict[str, dict] = {}          # chat key -> pending reply
        self.running: set[str] = set()
        self.sent_times: dict[str, collections.deque] = collections.defaultdict(
            lambda: collections.deque(maxlen=MAX_REPLIES_PER_MIN))
        self.lock = threading.Lock()
        # Replies sleep while "typing", so allow a few chats to be handled at once.
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="reply")
        self.limiter = humanize.RateLimiter()
        self.people_seen: set[tuple] = set()
        self.trouble_sent: dict[str, float] = {}
        self.bind_hint_sent: dict[str, float] = {}
        self.private_chats: dict | None = None

    # ---- events

    def handle(self, ev: dict) -> None:
        if ev.get("id") in self.seen_ids:
            return
        self.seen_ids.append(ev.get("id"))
        if ev.get("event") == "state":
            log(f"WeChat state: {ev.get('state')}")
            return
        if ev.get("event") != "message":
            return
        key, chat, group = ev.get("chatKey") or chat_key(ev.get("chat", "")), ev.get("chat", ""), ev.get("isGroup", False)
        out = ev.get("direction") == "out"
        if out and ev.get("fromBot"):
            return  # our own reply coming back from the watcher; already stored
        if out and self._echo_of_own_reply(key, ev.get("raw") or ev.get("text", "")):
            log(f"ignoring an echo of our own reply in {chat!r}")
            return  # same, but the bridge could not tell (e.g. it restarted)
        sender_id = "" if out else ev.get("senderId", "")
        owner_chat = out and key == chat_key(OWNER_CHAT)
        is_owner = owner_chat or (not out and settings.is_owner_id(sender_id))
        item = {
            "role": "user",
            "sender": "机主" if out else (ev.get("sender") or ("群成员" if group else chat)),
            "senderId": sender_id,
            "type": ev.get("type", "text"),
            "text": ev.get("text", ""),
            "image": os.path.basename(ev.get("image") or ""),
            "file": os.path.basename(ev.get("file") or ""),
            "fileName": ev.get("fileName", ""),
            "ts": ev.get("ts") or time.time(),
            "id": ev.get("id", ""),
            "group": bool(group),
            "chat": chat,
        }
        if is_owner and not out:
            item["owner"] = True
        if not out and not group and sender_id:
            self._follow_rename(sender_id, key, chat)
            if is_owner and settings.set_owner_chat(sender_id, chat):
                log(f"主人（微信号 {sender_id}）的聊天是「{chat}」，记下了")
        store.append(key, item)
        self._remember_person(item, key)
        rt = settings.reply_to()

        # Catching up after the bridge was down: what was answered meanwhile (by the phone, or
        # another copy of the bot) is context only. So is a private message whose sender could
        # not be identified: an owner would be taken for a stranger.
        if not out and (ev.get("answered") or (ev.get("catchup") and not group and not sender_id)):
            log(f"→ {chat} | {item['sender']} | {item['text'][:40]!r} | "
                f"{'answered while I was away' if ev.get('answered') else 'sender unknown'}: not replying")
            return

        # Owner binding: "绑定 123456" with the code shown in the phone app, in a private chat.
        if not out and not group:
            answer = None
            if settings.binding_active():
                answer = settings.try_bind(item["text"], sender_id, item["sender"], chat)
                if answer is None and settings.says_bind(item["text"]):
                    answer = settings.BIND_FORMAT    # "绑定 1234567": a typo, not a wrong code
            elif settings.says_bind(item["text"]) and (is_owner or _allowed(rt["private"], key)):
                # Not for the model: it would say it has no such feature. Once is enough
                # (several old "绑定" messages read at once after a restart).
                if time.time() - self.bind_hint_sent.get(key, 0) < BIND_HINT_EVERY:
                    log(f"binding attempt in {chat!r} again: already told there is no code waiting")
                    return
                self.bind_hint_sent[key] = time.time()
                answer = settings.NO_BINDING
            if answer:
                log(f"binding attempt in {chat!r} (微信号 {sender_id or '?'}): {answer}")
                self.pool.submit(self._send_and_store, key, chat, answer, key, item["ts"])
                return

        if out:
            trigger = owner_chat
        elif group:
            trigger = bool(ev.get("atMe")) and (is_owner or _allowed(rt["groups"], key))
        else:
            trigger = is_owner or _allowed(rt["private"], key)
        log(f"{'↩' if out else '→'} {chat} | {item['sender']}{'（主人）' if is_owner and not out else ''} | "
            f"{item['type']} | {item['text'][:40]!r}{' | reply' if trigger else ''}")
        if trigger:
            wait = MEDIA_DEBOUNCE if item["type"] in ("image", "sticker", "file") else DEBOUNCE
            # One pending reply per person: in a group, two people @-ing the bot at once both get one.
            due_key = f"{key}\n{sender_id or item['sender']}" if group else key
            with self.lock:
                self.due[due_key] = {"at": time.time() + wait, "key": key, "chat": chat, "group": group,
                                     "sender": item["sender"], "senderId": sender_id, "ts": item["ts"],
                                     "owner": owner_chat, "isOwner": is_owner}

    # ---- a contact's remark changed: same 微信号, new chat title

    def _private_chats(self) -> dict:
        """微信号 -> {"key", "chat"} of their private chat. Built from the history once."""
        if self.private_chats is None:
            known = db.get_setting("privateChats", None)
            if known is None:
                known = {}
                for k in store.chat_keys():
                    for it in reversed(store.recent(k, 200)):
                        if it.get("role") == "user" and not it.get("group") and it.get("senderId") \
                                and it.get("sender") != "机主" and it["senderId"] not in known:
                            title = it.get("chat") or it.get("sender") or k
                            known[it["senderId"]] = {"key": chat_key(title), "chat": title}
                db.set_setting("privateChats", known)
            self.private_chats = known
        return self.private_chats

    def _follow_rename(self, wxid: str, key: str, chat: str) -> None:
        """The 微信号 comes from this chat's own profile card (the bridge never reuses it across
        chats), so a known 微信号 under a new title is the same person, renamed: move their
        history, reminders, memos and settings to the new title."""
        known = self._private_chats()
        old = known.get(wxid)
        if old and old["key"] != key:
            other = next((w for w, c in known.items() if c["key"] == key and w != wxid), None)
            moved = 0 if other else store.merge_into(old["key"], key, old["chat"], chat)
            reminders = db.move_private_chat(old["key"], key, old["chat"], chat)
            changed = settings.rename_chat(old["key"], chat, chat_key)
            log(f"「{old['chat']}」改名成了「{chat}」（微信号 {wxid}）：搬过来 {moved} 条聊天记录、"
                f"{reminders} 个提醒" + (f"，更新了{'、'.join(changed)}" if changed else ""))
        if old != {"key": key, "chat": chat}:
            known[wxid] = {"key": key, "chat": chat}
            db.set_setting("privateChats", known)

    def _remember_person(self, item: dict, key: str) -> None:
        """Keep the people table (name, 微信号) current so the phone can label them."""
        p = memory.person_of(item, key)
        if not p:
            return
        sig = (p[0], item.get("sender", ""), item.get("senderId", ""))
        if sig in self.people_seen:
            return
        self.people_seen.add(sig)
        db.upsert_person(p[0], name=item.get("sender", ""), wxid=item.get("senderId") or None)
        if p[0].startswith("id:") and not item.get("group"):
            # Labelled on the phone before they ever wrote ("chat:<key>"): move the label to the 微信号.
            old = db.get_person(f"chat:{key}") or {}
            new = db.get_person(p[0]) or {}
            if (old.get("relation") or old.get("notes")) and not (new.get("relation") or new.get("notes")):
                db.upsert_person(p[0], relation=old.get("relation", ""), notes=old.get("notes", ""))

    def _send_and_store(self, key: str, chat: str, text: str, to: str = "", upto: float = 0) -> bool:
        """Send a fixed text. `to` / `upto`: the reply target and the newest message it answers."""
        res = bridge_send(chat, text)
        if res.get("ok"):
            self.limiter.record()
            store.append(key, {"role": "assistant", "text": text, "ts": time.time(), "type": "text",
                               "to": to, "upto": upto})
            return True
        log(f"send failed in {chat!r}: {res.get('error')}")
        return False

    def notify_admin(self, text: str, skip_key: str = "") -> None:
        """Tell the admin owner (picked in the phone app) something went wrong, in their private
        chat; 文件传输助手 if there is none, or if that chat is the one that failed."""
        for c in (settings.admin().get("chat", ""), OWNER_CHAT):
            if c and chat_key(c) != skip_key:
                self._send_and_store(chat_key(c), c, text)
                return
        log(f"no chat to tell the admin: {text[:60]!r}")

    def _echo_of_own_reply(self, key: str, text: str) -> bool:
        """Safety net if the bridge failed to mark our reply as fromBot. Group replies
        were sent as "@name text" but stored as "text", so compare both ways."""
        t = norm(text)
        if not t:
            return False
        for it in store.recent(key, 30):
            if it["role"] == "assistant":
                mine = norm(it["text"])
                if t == mine or (t.startswith("@") and len(mine) >= 4 and t.endswith(mine)):
                    return True
        return False

    # ---- scheduling

    def schedule_forever(self) -> None:
        while True:
            now = time.time()
            quiet_end = humanize.quiet_until()
            with self.lock:
                ready = [k for k, d in self.due.items() if d["at"] <= now and k not in self.running]
                if quiet_end is not None:  # nobody answers at 4 am; the owner chat is exempt
                    for k in [k for k in ready if not self.due[k]["owner"]]:
                        self.due[k]["at"] = humanize.wake_time(quiet_end)
                        log(f"quiet hours: replying in {self.due[k]['chat']!r} at "
                            f"{datetime.fromtimestamp(self.due[k]['at'], TZ):%H:%M}")
                        ready.remove(k)
                jobs = [(k, self.due.pop(k)) for k in ready]
                for k, _ in jobs:
                    self.running.add(k)
            for k, d in jobs:
                self.pool.submit(self._reply_safely, k, d)
            time.sleep(0.2)

    # ---- reminders

    def reminders_forever(self) -> None:
        while True:
            try:
                for r in db.due_reminders(time.time()):
                    self.fire_reminder(r)
            except Exception as e:  # noqa: BLE001 - keep the clock running
                log(f"reminder loop error: {type(e).__name__}: {e}")
            time.sleep(5)

    def fire_reminder(self, r: dict) -> None:
        if r.get("kind") == "task":
            # Move the schedule on first so a slow task can't fire twice, then work in the pool.
            now = time.time()
            nxt = tools.next_occurrence(r["due_ts"], r["repeat"], now, r.get("anchor_day"))
            if nxt is None:
                db.set_reminder(r["id"], status="done", sent_ts=now, attempts=0)
            else:
                db.set_reminder(r["id"], due_ts=nxt, sent_ts=now, attempts=0)
            self.pool.submit(self._run_task_safely, r, nxt)
            return
        now = time.time()
        late = now - r["due_ts"]
        text = f"【提醒】{r['content']}"
        if late > 300 and r["attempts"] == 0:
            text += f"\n（本该在 {tools.fmt(r['due_ts'])} 提醒，晚了一些）"
        outgoing = f"@{r['person_name']} {text}" if r["is_group"] else text
        res = bridge_send(r["chat"], outgoing)
        if not res.get("ok"):
            attempts = r["attempts"] + 1
            if attempts >= 5:
                db.set_reminder(r["id"], status="failed", attempts=attempts)
                log(f"reminder #{r['id']} failed for good: {res.get('error')}")
                self.notify_admin(f"有个提醒没发出去：给「{r['chat']}」的「{r['content'][:40]}」"
                                  f"（{tools.fmt(r['due_ts'])}），试了 5 次都没发成功。"
                                  "可能对方删了我，或者改了备注名、群名。", skip_key=r["chat_key"])
            else:  # try again in a minute
                db.set_reminder(r["id"], attempts=attempts, due_ts=now + 60)
                log(f"reminder #{r['id']} not sent ({res.get('error')}); retry {attempts}/4 in 60s")
            return
        self.limiter.record()
        store.append(r["chat_key"], {"role": "assistant", "text": text, "ts": now, "type": "text", "upto": 0})
        nxt = tools.next_occurrence(r["due_ts"], r["repeat"], now, r.get("anchor_day"))
        if nxt is None:
            db.set_reminder(r["id"], status="done", sent_ts=now, attempts=0)
        else:
            db.set_reminder(r["id"], due_ts=nxt, sent_ts=now, attempts=0)
        log(f"⏰ reminder #{r['id']} → {r['chat']} | {outgoing[:50]!r}"
            + (f" | next {tools.fmt(nxt)}" if nxt else ""))

    def _run_task_safely(self, r: dict, nxt: float | None) -> None:
        try:
            self.run_task(r, nxt)
        except Exception as e:  # noqa: BLE001
            log(f"task #{r['id']} failed: {type(e).__name__}: {e}")

    def run_task(self, r: dict, nxt: float | None) -> None:
        """A scheduled task: the model carries out the instruction now (web search allowed)
        and the result goes to the chat the task belongs to."""
        now = datetime.now(TZ)
        situation = (f"现在是 {now:%Y-%m-%d %H:%M}（星期{WEEKDAYS[now.weekday()]}，{TZ.key} 时间）。"
                     f"这是一个定时任务，完成后结果会直接发给 {r['person_name']}"
                     f"{'（在群「' + r['chat'] + '」里）' if r['is_group'] else ''}。"
                     f"今天是 {now.month} 月 {now.day} 日（星期{WEEKDAYS[now.weekday()]}{lunar_today(now)}），结果里的“今天”就是这一天，"
                     "日期和星期照这个写；搜到的页面如果是别的日期的数据，要么不用，要么注明是哪天的。"
                     "按任务要求做，需要最新信息就先联网搜索；直接给出结果，简洁实用，可以分点；"
                     "不要提问，不要说“好的我来帮你”这类开场白。"
                     f"任务里有{tools.ONLY_IF}…】的，先检查条件：这次不满足就只回复 {SKIP_MARK}，别的什么都不要写；"
                     "满足了就直接给出结果，就像普通的定时任务一样：不要提检查条件的过程，"
                     "不要说“条件满足”“所以发送”之类的话。" + LANG_NOTE)
        msgs = [{"role": "user", "content": [{"type": "text", "text": f"定时任务：{r['content']}"}]}]
        ctx = tools.Context(chat=r["chat"], chat_key=r["chat_key"], group=bool(r["is_group"]),
                            person_key=r["person_key"], person_name=r["person_name"], owner=True)
        usable = tools.WEB_DATA_TOOLS | tools.HELPER_TOOLS | {"expense_report", "list_show"}
        task_tools = [t for t in tools.TOOL_DEFS if t["name"] in usable]
        try:
            text, info = llm.reply(msgs, situation, task_tools, lambda n, a: tools.execute(n, a, ctx),
                                   effort=llm.TOOL_EFFORT)
        except llm.LLMError as e:
            log(f"task #{r['id']}: model error: {e}")
            text, info = f"【定时任务】{r['content']}\n（这次没能完成：{e}）", {}
        if info and llm.needs_polish(text, r["content"]):
            text = llm.polish(text)
        if SKIP_MARK in text and tools.ONLY_IF in r["content"]:
            log(f"task #{r['id']}: condition not met, nothing sent")
            return
        text = clean_reply(text)
        if not text:
            return
        outgoing = f"@{r['person_name']} {text}" if r["is_group"] else text
        res = bridge_send(r["chat"], outgoing)
        if not res.get("ok"):
            log(f"task #{r['id']}: send failed: {res.get('error')}")
            self.notify_admin(f"定时任务「{r['content'][:40]}」的结果没发到「{r['chat']}」"
                              f"（{res.get('error') or '发送失败'}）。可能对方删了我，或者改了备注名、群名。",
                              skip_key=r["chat_key"])
            return
        self.limiter.record()
        actions = [f"定时任务 #{r['id']}「{r['content'][:30]}」"]
        if info.get("webSearches"):
            actions.append(f"联网搜索 {info['webSearches']} 次")
        store.append(r["chat_key"], {"role": "assistant", "text": text, "ts": time.time(), "type": "text",
                                     "actions": actions, "upto": 0})
        log(f"🗓 task #{r['id']} → {r['chat']} | {outgoing[:50]!r} | {json.dumps(info, ensure_ascii=False)}"
            + (f" | next {tools.fmt(nxt)}" if nxt else ""))

    def _reply_safely(self, key: str, d: dict) -> None:
        try:
            self.reply(key, d)
        except Exception as e:  # noqa: BLE001 - a bad turn must not stop the brain
            log(f"reply to {d['chat']!r} failed: {type(e).__name__}: {e}")
        finally:
            with self.lock:
                self.running.discard(key)

    def reply(self, due_key: str, d: dict) -> None:
        key = d.get("key", due_key)
        times = self.sent_times[key]
        if len(times) == MAX_REPLIES_PER_MIN and time.time() - times[0] < 60:
            log(f"rate limit: not replying in {d['chat']!r} (>{MAX_REPLIES_PER_MIN}/min)")
            return
        is_owner = d.get("isOwner", d["owner"])
        person_key = tools.person_key_for(d["owner"], d["group"], key, d["sender"], d.get("senderId", ""))
        day = datetime.now(TZ).strftime("%Y-%m-%d")
        lim = settings.limits()
        if not is_owner and lim["dailyReplies"]:
            used = db.usage_today(day, person_key)
            if used["replies"] >= lim["dailyReplies"]:
                if not used["notified"]:
                    db.add_usage(day, person_key, notified=True)
                    out = f"@{d['sender']} {LIMIT_NOTICE}" if d["group"] else LIMIT_NOTICE
                    self._send_and_store(key, d["chat"], out, due_key, d.get("ts", 0))
                log(f"daily limit: {d['sender']} used {used['replies']}/{lim['dailyReplies']} replies today")
                return
        items = store.recent(key, HISTORY)
        if answered(items, due_key, d.get("ts", 0)):
            return   # a reply written while this came in already covered it
        # The newest message of this person that this reply answers.
        upto = max((it.get("ts", 0) for it in items if it.get("role") == "user" and (
            not d["group"] or it.get("sender") == d["sender"]
            or (d.get("senderId") and it.get("senderId") == d["senderId"]))), default=0)
        messages = build_messages(in_reply_order(items), key)
        if not messages or messages[-1]["role"] != "user":
            return
        now = datetime.now(TZ)
        when = f"现在是 {now:%Y-%m-%d %H:%M:%S}（星期{WEEKDAYS[now.weekday()]}{lunar_today(now)}，{TZ.key} 时间）。"
        ctx = tools.Context(chat=d["chat"], chat_key=key, group=d["group"], person_key=person_key,
                            person_name=d["sender"], owner=is_owner)
        if d["owner"]:
            where = "这是机主自己的「文件传输助手」，机主在跟你说话，请回复机主最新的消息。"
        elif d["group"]:
            where = (f"这是微信群「{d['chat']}」。请只回复 {d['sender']} 最新的、@你的消息"
                     f"（{d['sender']} 连着发了几条的话，一起回）。")
        else:
            where = f"这是和「{d['chat']}」的微信私聊，请回复对方最新的消息（对方连着发了几条的话，一起回）。"
        where += memory_note(ctx, key, items)
        # What this person may use: everything for the owner, the phone-set limits otherwise.
        allowed = tools.allowed_tools(is_owner, lim)
        tool_defs = [t for t in tools.TOOL_DEFS if t["name"] in allowed]
        web = is_owner or lim["web"]
        if not is_owner:
            where += ("\n对方不是主人。" + ("" if web else "这次不能联网搜索，需要最新信息时就直说查不了。")
                      + "主人允许的功能之外的请求（比如定时任务），礼貌说明做不了。")
        last_item = next((it for it in reversed(items) if it["role"] == "user"), {})
        last_user = last_item.get("text", "")
        wants_tool = bool(TOOL_INTENT.search(last_user)) and bool(tool_defs)
        wants_voice = voice.enabled() and (is_owner or lim["voice"]) and (
            bool(VOICE_REQUEST.search(last_user)) or (VOICE_MIRROR and last_item.get("type") == "voice"))
        where += LANG_NOTE
        if is_latin(last_user):
            where += "\n对方这条消息是用英文（或其他字母文字）写的：用对方的语言回复，不要用中文。"
        if wants_voice:
            where += VOICE_NOTE
        actions: list[str] = []

        def run(name: str, args: dict) -> tuple[str, bool]:
            out, is_error = tools.execute(name, args, ctx)
            actions.append(tools.describe(name, args, out, is_error))
            return out, is_error

        try:
            effort = llm.TOOL_EFFORT if wants_tool else None
            text, info = llm.reply(messages, when + where, tool_defs, run, effort=effort, web=web)
            if wants_tool and not info.get("tools") and CLAIMS_DONE.search(text) and not OFFERS.search(text):
                # Claimed to have set / saved something without calling the tool? Ask again.
                log(f"reminder/memo request answered without a tool call; retrying: {text[:40]!r}")
                text, info = llm.reply(messages, when + where + NO_TOOL_NUDGE, tool_defs, run,
                                       effort=effort, web=web)
        except llm.LLMError as e:
            log(f"model error for {d['chat']!r}: {e}")
            if time.time() - self.trouble_sent.get(key, 0) > TROUBLE_EVERY:
                self.trouble_sent[key] = time.time()
                self._send_and_store(key, d["chat"], f"@{d['sender']} {TROUBLE_NOTICE}" if d["group"] else TROUBLE_NOTICE,
                                     due_key, upto)
            return
        if llm.needs_polish(text, last_user):
            text = llm.polish(text)
            log("reply had pasted English sentences; rewrote them in Chinese")
        text = clean_reply(text)
        if d["group"] and d["sender"]:
            # "@小明" is added below; drop a leading "小明，" the model wrote itself.
            text = re.sub(rf"^@?{re.escape(d['sender'])}\s*[，,:：！!~～]\s*", "", text)
        log(f"model {json.dumps(info, ensure_ascii=False)}")
        if not text:
            log("empty reply; nothing sent")
            return
        outgoing = f"@{d['sender']} {text}" if d["group"] and d["sender"] else text
        # Answer about as fast as a person could read the message and type this.
        last_ts = next((it["ts"] for it in reversed(items) if it["role"] == "user"), time.time())
        wait = humanize.reply_delay(len(last_user), len(text), time.time() - last_ts)
        limit_wait = self.limiter.wait_time()
        if limit_wait > 300:
            log(f"rate limit {self.limiter.counts()}: dropping the reply in {d['chat']!r}")
            return
        if max(wait, limit_wait) > 0:
            time.sleep(max(wait, limit_wait))
        res = None
        if wants_voice:
            try:
                audio = voice.synthesize(text)
                res = bridge_send_voice(d["chat"], audio)
                if res.get("ok"):
                    actions.append("用语音发送")
                    outgoing = f"（语音）{text}"
                    links = list(dict.fromkeys(u.rstrip(".,)") for u in URL.findall(text)))[:3]
                    if links:   # links can't be heard: send them as text right after the voice message
                        time.sleep(1.5)
                        at = f"@{d['sender']} " if d["group"] and d["sender"] else ""
                        if bridge_send(d["chat"], at + "\n".join(links)).get("ok"):
                            self.limiter.record()
                            actions.append("另外用文字发了来源网址")
                else:
                    log(f"voice send failed ({res.get('error')}); sending text instead")
                    res = None
            except voice.VoiceError as e:
                log(f"voice: {e}; sending text instead")
        if res is None:
            res = bridge_send(d["chat"], outgoing)
        if not res.get("ok"):
            log(f"send failed in {d['chat']!r}: {res.get('error')}")
            return
        self.limiter.record()
        db.add_usage(day, person_key, replies=1)
        times.append(time.time())
        if info.get("webSearches"):
            actions.append(f"联网搜索 {info['webSearches']} 次")
        if info.get("webFetches"):
            actions.append(f"读网页 {info['webFetches']} 次")
        item = {"role": "assistant", "text": text, "ts": time.time(), "type": "text", "to": due_key, "upto": upto}
        if actions:
            item["actions"] = actions
        store.append(key, item)
        log(f"← {d['chat']} | {outgoing[:60]!r}")


def watch_list() -> dict:
    """Chats the bridge should open: the owner chat, the owners' private chats, the
    reply lists from the phone; every chat while a binding code is waiting."""
    rt = settings.reply_to()
    if settings.binding_active() or "*" in rt["private"] or "*" in rt["groups"]:
        return {"all": True}
    chats = [OWNER_CHAT] + rt["private"] + rt["groups"] + settings.owner_chats()
    return {"all": False, "chats": chats}


def _token_ok(given: str | None) -> bool:
    return bool(TOKEN) and hmac.compare_digest((given or "").encode(), TOKEN.encode())


def make_handler(brain: Brain):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _reply(self, code: int, obj: dict) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/health":
                self._reply(200, {"ok": True, "queue": brain.events.qsize(), "pending": len(brain.due),
                                  "model": llm.MODEL, "mock": llm.MOCK})
            elif self.path == "/watch":
                if not _token_ok(self.headers.get("X-Bot-Token")):
                    self._reply(401, {"ok": False, "error": "bad token"})
                    return
                self._reply(200, watch_list())
            else:
                self._reply(404, {"ok": False})

        def do_POST(self):
            if not _token_ok(self.headers.get("X-Bot-Token")):
                self._reply(401, {"ok": False, "error": "bad token"})
                return
            if self.path != "/event":
                self._reply(404, {"ok": False})
                return
            try:
                length = int(self.headers.get("Content-Length") or "0")
                if not 0 <= length <= 5_000_000:
                    raise ValueError("bad length")
                ev = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(ev, dict):
                    raise ValueError("not an object")
            except (ValueError, json.JSONDecodeError):
                self._reply(400, {"ok": False, "error": "bad json"})
                return
            brain.events.put(ev)
            self._reply(200, {"ok": True})

    return Handler


def main() -> int:
    if not TOKEN:
        log("BRIDGE_TOKEN is not set; refusing to start")
        return 1
    if not llm.MOCK:
        try:
            llm._cfg()
        except llm.LLMError as e:
            log(f"warning: {e}; replies will fail until it is set")
    brain = Brain()
    threading.Thread(target=brain.schedule_forever, daemon=True, name="schedule").start()
    threading.Thread(target=brain.reminders_forever, daemon=True, name="reminders").start()
    if not llm.MOCK:
        threading.Thread(target=memory.worker, args=(log,), daemon=True, name="memory").start()
    threading.Thread(target=contacts.worker, args=(log,), daemon=True, name="contacts").start()
    threading.Thread(target=shopping.worker, args=(log,), daemon=True, name="shopping").start()
    appapi.serve(log)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(brain))
    threading.Thread(target=server.serve_forever, daemon=True, name="http").start()
    rt = settings.reply_to()
    owners = ", ".join(f"{o.get('name') or '-'}({o['wxid']})" for o in settings.owners()) or "not bound"
    log(f"WeChat Bot {version.VERSION} listening on :{PORT}; model={llm.MODEL} ({llm.FORMAT}) effort={llm.EFFORT} mock={llm.MOCK}; "
        f"owners={owners} private={rt['private']} "
        f"groups={rt['groups']} ownerChat={OWNER_CHAT}")
    while True:
        ev = brain.events.get()
        try:
            brain.handle(ev)
        except Exception as e:  # noqa: BLE001
            log(f"bad event: {type(e).__name__}: {e}")


if __name__ == "__main__":
    sys.exit(main())
