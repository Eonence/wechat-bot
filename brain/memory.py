"""Long-term memory: a fact card per person and a rolling summary per chat.

The reply path only reads them (brain/app.py puts the speaker's card and the
chat summary into the per-request system note). Writing happens here, in the
background: once a chat has been quiet for BOT_MEMORY_IDLE seconds (or has
piled up BATCH new items), the model reads the new part of the history and
returns, as structured JSON, the updated summary plus facts to add / remove
for each person who spoke.

Explicit requests ("记住我不吃辣", "忘掉我住哪") go through the
remember_about_me / forget_about_me tools in brain/tools.py instead.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime


import db
import llm
import store
import tools

IDLE = float(os.environ.get("BOT_MEMORY_IDLE", "600"))   # seconds of silence before consolidating
BATCH = 30            # ...or this many new items
MAX_ITEMS = 200       # newest items read in one consolidation
MAX_FACTS = 40        # per person; oldest dropped first
MAX_FACT_CHARS = 60
MAX_SUMMARY_CHARS = 1200

SYSTEM = """你在帮一个微信聊天机器人整理长期记忆。会给你：这段聊天以前的摘要、相关的人已有的记忆、新的聊天记录。请输出 JSON：

chat_summary：把以前的摘要和新记录合并成新的摘要，300 字以内。按时间顺序写聊过的主要话题、做过的约定、还没办完的事；不逐句复述，不写寒暄。

people：新记录里说过话的人。"机主"是这个微信号的主人；"助手"是机器人自己，不要给它建记忆。每个人：
- person：和记录里显示的名字完全一样。
- add：从新记录里看得出来、以后聊天用得上的长期信息：称呼、所在城市、工作或学业、家人和宠物、饮食和口味、兴趣爱好、重要日期、正在做的事、对机器人的要求（比如希望回复短一点）。每条一句话，不超过 40 字，开头不写人名，比如"住在上海""不吃辣"。"这周六""明天"这类相对时间，按记录里的日期换成具体日期，比如"12 月 19 日去朗塞斯顿看妹妹"。
- remove：已有记忆里、被新记录证明已经不对或过时的条目，一字不差地抄过来。
- 只记关于这个人本身的事（他是谁、在哪、喜欢什么、正在做什么、对机器人有什么要求）。不要记他问过什么问题、查过什么（比如"问过可乐价格"），不记一次性的闲聊、天气价格这类临时信息、机器人自己说的话，也不记密码、验证码、证件号、银行卡号、详细门牌地址这类敏感信息。住在哪个国家、城市、城区或邮编要记（查本地信息要用），门牌号不记。
- 不记机器人帮他建的提醒、定时任务、备忘录、记的账和清单（比如“每周二游泳提醒”“车位号”“午饭花了 35 元”“购物清单里有牛奶”），这些另有保存，删掉后也不该留在记忆里。
- 对方让删掉、忘掉、取消的信息：已有记忆里相关的条目放进 remove，也不要换个说法再记一遍。
- 已有记忆里有的不要重复加。没有值得记的就给空列表。"""

# Bookkeeping the model sometimes files as "facts" even when told not to: reminders,
# tasks and memos live in brain.db already, and a deleted one must not survive here.
NOT_A_FACT = re.compile(r"提醒|定时任务|定时查询|备忘|已取消|已删除|已删掉|记账|记了一笔|清单")

SCHEMA = {
    "type": "object",
    "properties": {
        "chat_summary": {"type": "string"},
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "person": {"type": "string"},
                    "add": {"type": "array", "items": {"type": "string"}},
                    "remove": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["person", "add", "remove"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["chat_summary", "people"],
    "additionalProperties": False,
}


def _norm(s: str) -> str:
    return "".join((s or "").split()).lower()


def person_of(it: dict, chat_key: str) -> tuple[str, str] | None:
    """(person key, display name) of a stored user item, matching tools.person_key_for."""
    if it.get("role") != "user" or it.get("broken"):
        return None
    sender = it.get("sender") or ""
    owner = sender == "机主"
    group = it.get("group", bool(it.get("senderId")))
    return tools.person_key_for(owner, group, chat_key, sender, it.get("senderId", "")), sender


def _render(items: list[dict]) -> str:
    lines = []
    for it in items:
        ts = datetime.fromtimestamp(it.get("ts") or 0, tools.TZ).strftime("%m-%d %H:%M")
        if it.get("role") == "assistant":
            lines.append(f"[{ts} 助手] {it.get('text', '')}")
            continue
        kind, text = it.get("type", "text"), it.get("text", "")
        body = {"voice": f"[语音] {text}", "image": "[图片]", "sticker": "[表情]",
                "file": f"[文件 {it.get('fileName', '')}]"}.get(kind, text)
        lines.append(f"[{ts} {it.get('sender') or '?'}] {body}")
    return "\n".join(lines)


# ---------------------------------------------------------------- facts

def facts_for(person_key: str, scope: str | None = None) -> list[str]:
    """Facts about a person. scope="group": only what was learned in group chats
    (so a group reply never repeats what someone said in private)."""
    return [f["text"] for f in db.get_facts(person_key)
            if scope is None or f.get("scope", "private") == scope]


def add_facts(person_key: str, name: str, new: list[str], scope: str = "private") -> list[str]:
    facts = db.get_facts(person_key)
    have = {_norm(f["text"]) for f in facts}
    added = []
    for text in new:
        text = (text or "").strip()[:MAX_FACT_CHARS]
        if text and _norm(text) not in have:
            facts.append({"text": text, "ts": time.time(), "scope": scope})
            have.add(_norm(text))
            added.append(text)
    db.set_facts(person_key, name, facts[-MAX_FACTS:])
    return added


def remove_facts(person_key: str, name: str, match, exact: bool = True) -> list[str]:
    """Drop facts equal to (exact) or containing (not exact) any of `match`; all if match is None."""
    facts = db.get_facts(person_key)
    keep, removed = [], []
    targets = [_norm(m) for m in (match or []) if m]
    for f in facts:
        n = _norm(f["text"])
        hit = match is None or (n in targets if exact else any(t in n for t in targets))
        (removed if hit else keep).append(f)
    if removed:
        db.set_facts(person_key, name, keep)
    return [f["text"] for f in removed]


# ---------------------------------------------------------------- consolidation

def consolidate(chat_key: str, new_items: list[dict], summary: str, log) -> dict:
    people: dict[str, str] = {}
    for it in new_items:
        p = person_of(it, chat_key)
        if p and p[1]:
            people[p[1]] = p[0]
    group = any(it.get("group") for it in new_items)
    notes = db.all_people()

    def who(name: str, key: str) -> str:
        rel = (notes.get(key) or {}).get("relation")
        return f"{name}（主人说这是{rel}）" if rel else name

    known = "\n".join(f"{who(name, key)}：" + ("；".join(facts_for(key)) or "（还没有）")
                      for name, key in people.items())
    today = datetime.now(tools.TZ)
    prompt = (f"今天是 {today:%Y-%m-%d}（星期{'一二三四五六日'[today.weekday()]}）。\n\n"
              f"这段聊天以前的摘要：\n{summary or '（无）'}\n\n"
              f"相关的人已有的记忆：\n{known or '（无）'}\n\n"
              f"新的聊天记录：\n{_render(new_items)}")
    try:
        text = llm.complete(SYSTEM, prompt, SCHEMA, max_tokens=4000)
    except llm.LLMError as e:
        raise llm.LLMError(f"memory consolidation failed: {e}") from e
    data = json.loads(text)

    changes = {}
    for upd in data.get("people", []):
        name = upd.get("person", "")
        key = people.get(name) or next((k for n, k in people.items() if _norm(n) == _norm(name)), None)
        if key is None or name == "助手":
            continue
        removed = remove_facts(key, name, upd.get("remove") or [])
        new = [f for f in upd.get("add") or [] if not NOT_A_FACT.search(f or "")]
        added = add_facts(key, name, new, scope="group" if group else "private")
        if added or removed:
            changes[name] = {"add": added, "remove": removed}
    return {"summary": (data.get("chat_summary") or summary)[:MAX_SUMMARY_CHARS], "changes": changes}


def run_once(log, force: bool = False) -> None:
    """Consolidate every chat whose unconsolidated tail is old or long enough."""
    for chat_key in store.chat_keys():
        mem = db.get_chat_memory(chat_key)
        items = store.all_items(chat_key)
        done = int(mem["upto_ts"])  # stores a line count: history files are append-only
        if done > len(items):
            done = 0  # file was rewritten by hand; start over (facts are de-duplicated)
        new = items[done:]
        if not new:
            continue
        last_ts = max((it.get("ts") or 0) for it in new)
        if not force and time.time() - last_ts < IDLE and len(new) < BATCH:
            continue
        if not any(it.get("role") == "user" and not it.get("broken") for it in new):
            db.set_chat_memory(chat_key, mem["summary"], len(items))
            continue
        try:
            res = consolidate(chat_key, new[-MAX_ITEMS:], mem["summary"], log)
        except (llm.LLMError, ValueError) as e:
            log(f"memory: {chat_key}: {e}")
            continue
        db.set_chat_memory(chat_key, res["summary"], len(items))
        log(f"memory: {chat_key}: {len(new)} new items; {json.dumps(res['changes'], ensure_ascii=False)}")


def worker(log) -> None:
    while True:
        try:
            run_once(log)
        except Exception as e:  # noqa: BLE001 - never kill the thread
            log(f"memory worker error: {type(e).__name__}: {e}")
        time.sleep(60)
