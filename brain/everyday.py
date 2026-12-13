"""Everyday tools: a ledger, shared lists, an exact calculator, dates and the lunar calendar,
and looking back through the current chat. tools.py declares them and checks permissions;
the functions here take the tool arguments and the speaker's Context and return a dict
(raising ValueError with a message for the model when something is wrong).
"""

from __future__ import annotations

import ast
import calendar
import math
import operator
import re
import time
from datetime import date, datetime, timedelta

import db
import lunar
import store

CATEGORIES = ["餐饮", "买菜", "交通", "购物", "日用", "住房", "水电通讯", "娱乐", "医疗", "教育", "人情", "旅行",
              "宠物", "收入", "其他"]
MAX_LIST_ITEMS = 200
# Money with no currency given: the person's last one, else BOT_CURRENCY, else the bot's time zone's.
TZ_CURRENCY = {"Asia/Shanghai": "CNY", "Asia/Chongqing": "CNY", "Asia/Urumqi": "CNY", "Asia/Hong_Kong": "HKD",
               "Asia/Macau": "MOP", "Asia/Taipei": "TWD", "Asia/Singapore": "SGD", "Asia/Tokyo": "JPY",
               "Asia/Seoul": "KRW", "Asia/Kuala_Lumpur": "MYR", "Europe/London": "GBP", "Europe/Zurich": "CHF",
               "Pacific/Auckland": "NZD", "America/Toronto": "CAD", "America/Vancouver": "CAD",
               "America/Edmonton": "CAD", "America/Winnipeg": "CAD", "America/Halifax": "CAD"}
TZ_PREFIX_CURRENCY = {"Australia/": "AUD", "America/": "USD", "Europe/": "EUR"}
CURRENCY_CN = {"CNY": "元", "RMB": "元", "HKD": "港币", "MOP": "澳门元", "TWD": "新台币", "SGD": "新加坡元", "JPY": "日元",
               "KRW": "韩元", "MYR": "马币", "USD": "美元", "CAD": "加元", "GBP": "英镑", "EUR": "欧元", "CHF": "瑞士法郎",
               "AUD": "澳元", "NZD": "新西兰元"}


def money(amount: float, currency: str) -> str:
    """How to say an amount in a reply: "35 元", "4.5 澳元", "12 SEK"."""
    num = f"{amount:,.2f}".rstrip("0").rstrip(".")
    return f"{num} {CURRENCY_CN.get(currency, currency)}".strip()


def default_currency() -> str:
    import os
    if os.environ.get("BOT_CURRENCY"):
        return os.environ["BOT_CURRENCY"].strip().upper()[:8]
    key = _tz().key
    return TZ_CURRENCY.get(key) or next((c for p, c in TZ_PREFIX_CURRENCY.items() if key.startswith(p)), "")


def _tz():
    import tools  # tools imports this module
    return tools.TZ


def _day(text: str) -> date:
    today = datetime.now(_tz()).date()
    s = (text or "").strip().lower()
    if s in ("", "today", "今天"):
        return today
    if s in ("yesterday", "昨天"):
        return today - timedelta(days=1)
    if s in ("前天",):
        return today - timedelta(days=2)
    try:
        return date.fromisoformat(s.replace("/", "-"))
    except ValueError:
        raise ValueError(f"日期要写成 YYYY-MM-DD：{text!r}") from None


def _ts(d: date) -> float:
    return datetime(d.year, d.month, d.day, tzinfo=_tz()).timestamp()


# ---------------------------------------------------------------- ledger

def add_expense(a: dict, ctx) -> dict:
    try:
        amount = round(float(a.get("amount")), 2)
    except (TypeError, ValueError):
        raise ValueError("amount 要是数字") from None
    if not 0 < amount < 100_000_000:
        raise ValueError("金额要大于 0")
    category = (a.get("category") or "其他").strip()
    if category not in CATEGORIES:
        category = "其他"
    currency = (a.get("currency") or "").strip().upper()[:8] or db.last_currency(ctx.person_key) or default_currency()
    d = _day(a.get("date", ""))
    if d > datetime.now(_tz()).date() + timedelta(days=1):
        raise ValueError("不能记未来的账")
    now = datetime.now(_tz())
    spent = datetime(d.year, d.month, d.day, now.hour, now.minute, tzinfo=_tz()).timestamp() \
        if d == now.date() else _ts(d) + 12 * 3600
    note = (a.get("note") or "").strip()[:100]
    eid = db.add_expense(ctx.person_key, ctx.person_name, amount, currency, category, note, spent)
    month = _period("this_month")
    total = sum(e["amount"] for e in db.expenses_between(ctx.person_key, *month[:2])
                if e["category"] != "收入" and e["currency"] == currency)
    return {"ok": True, "id": eid, "date": d.isoformat(), "amount": amount, "currency": currency or "（未注明）",
            "shown": money(amount, currency), "category": category, "note": note,
            "thisMonthSpent": money(round(total, 2), currency),
            "howToSay": "回复里的金额照 shown 和 thisMonthSpent 的写法写，不要改成别的货币单位"}


def _period(p: str) -> tuple[float, float, str]:
    today = datetime.now(_tz()).date()
    p = (p or "this_month").strip().lower()
    if p in ("today", "今天"):
        a, b = today, today
    elif p in ("yesterday", "昨天"):
        a = b = today - timedelta(days=1)
    elif p in ("this_week", "本周", "这周"):
        a, b = today - timedelta(days=today.weekday()), today
    elif p in ("last_week", "上周"):
        a = today - timedelta(days=today.weekday() + 7)
        b = a + timedelta(days=6)
    elif p in ("this_month", "本月", "这个月"):
        a, b = today.replace(day=1), today
    elif p in ("last_month", "上个月"):
        b = today.replace(day=1) - timedelta(days=1)
        a = b.replace(day=1)
    elif p in ("this_year", "今年"):
        a, b = today.replace(month=1, day=1), today
    elif re.fullmatch(r"\d{4}-\d{1,2}", p):
        y, m = map(int, p.split("-"))
        a, b = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    elif re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}\s*[~～至]\s*\d{4}-\d{1,2}-\d{1,2}", p):
        x, y = re.split(r"\s*[~～至]\s*", p)
        a, b = _day(x), _day(y)
    else:
        raise ValueError("period 用 today / yesterday / this_week / last_week / this_month / last_month / "
                         "this_year / YYYY-MM / YYYY-MM-DD~YYYY-MM-DD")
    return _ts(a), _ts(b) + 86400, f"{a.isoformat()} 到 {b.isoformat()}"


def expense_report(a: dict, ctx) -> dict:
    start, end, label = _period(a.get("period", ""))
    rows = db.expenses_between(ctx.person_key, start, end)
    cat = (a.get("category") or "").strip()
    if cat:
        rows = [r for r in rows if r["category"] == cat]
    totals: dict[str, dict] = {}
    for r in rows:
        cur = r["currency"] or "（未注明）"
        t = totals.setdefault(cur, {"spent": 0.0, "income": 0.0, "byCategory": {}})
        if r["category"] == "收入":
            t["income"] += r["amount"]
        else:
            t["spent"] += r["amount"]
            t["byCategory"][r["category"]] = t["byCategory"].get(r["category"], 0) + r["amount"]
    for cur, t in totals.items():
        t["spent"], t["income"] = round(t["spent"], 2), round(t["income"], 2)
        t["shown"] = f"支出 {money(t['spent'], cur)}，收入 {money(t['income'], cur)}"
        t["byCategory"] = dict(sorted(((k, round(v, 2)) for k, v in t["byCategory"].items()),
                                      key=lambda kv: -kv[1]))
    return {"period": label, "count": len(rows), "totals": totals,
            "entries": [{"id": r["id"], "date": datetime.fromtimestamp(r["spent_ts"], _tz()).strftime("%m-%d"),
                         "amount": r["amount"], "currency": r["currency"], "category": r["category"],
                         "note": r["note"]} for r in rows[:20]],
            **({"more": f"还有 {len(rows) - 20} 笔没列出"} if len(rows) > 20 else {})}


def delete_expense(a: dict, ctx) -> dict:
    r = db.delete_expense(ctx.person_key, int(a.get("id") or 0))
    if not r:
        raise ValueError("没有这笔账（或者不是你的），先用 expense_report 查 id")
    return {"ok": True, "deleted": {"id": r["id"], "amount": r["amount"], "category": r["category"],
                                    "note": r["note"]}}


# ---------------------------------------------------------------- lists

def _owner(ctx) -> str:
    """Lists in a group belong to the whole group; elsewhere to the person."""
    return f"group:{ctx.chat_key}" if ctx.group else ctx.person_key


def _list_name(a: dict) -> str:
    return (a.get("list") or "").strip()[:30] or "待办"


def _items(a: dict) -> list[str]:
    raw = a.get("items") or []
    if isinstance(raw, str):
        raw = re.split(r"[,，、\n]+", raw)
    return [str(x).strip()[:80] for x in raw if str(x).strip()]


def _view(rows: list[dict]) -> list[dict]:
    return [{"id": r["id"], "item": r["item"], "done": bool(r["done"]),
             **({"by": r["added_by"]} if r["added_by"] else {})} for r in rows]


def list_add(a: dict, ctx) -> dict:
    name, items = _list_name(a), _items(a)
    if not items:
        raise ValueError("items 不能为空")
    owner = _owner(ctx)
    existing = db.list_items(owner, name)
    if len(existing) + len(items) > MAX_LIST_ITEMS:
        raise ValueError(f"一个清单最多 {MAX_LIST_ITEMS} 项，先清掉一些")
    have = {r["item"].lower() for r in existing if not r["done"]}
    new = [it for it in dict.fromkeys(items) if it.lower() not in have]
    if new:
        db.list_add(owner, name, new, ctx.person_name if ctx.group else "")
    rows = db.list_items(owner, name)
    return {"ok": True, "list": name, "added": new, "alreadyThere": [it for it in items if it not in new],
            "shared": ctx.group, "items": _view(rows)}


def _find(rows: list[dict], wanted: list[str]) -> tuple[list[dict], list[str]]:
    hit, missing = [], []
    for w in wanted:
        wl = w.lower()
        m = [r for r in rows if r["item"].lower() == wl] or \
            [r for r in rows if wl in r["item"].lower() or r["item"].lower() in wl]
        if m:
            hit.extend(x for x in m if x not in hit)
        else:
            missing.append(w)
    return hit, missing


def list_update(a: dict, ctx) -> dict:
    name, owner = _list_name(a), _owner(ctx)
    rows = db.list_items(owner, name)
    if not rows:
        raise ValueError(f"没有「{name}」这个清单")
    action = (a.get("action") or "done").strip()
    hit, missing = _find(rows, _items(a))
    if action == "remove":
        db.list_remove([r["id"] for r in hit])
    elif action == "undo":
        db.list_set_done([r["id"] for r in hit], False)
    else:
        db.list_set_done([r["id"] for r in hit], True)
    return {"ok": bool(hit), "list": name, "action": action, "matched": [r["item"] for r in hit],
            "notFound": missing, "items": _view(db.list_items(owner, name))}


def list_show(a: dict, ctx) -> dict:
    owner = _owner(ctx)
    name = (a.get("list") or "").strip()
    rows = db.list_items(owner, name or None)
    lists: dict[str, list] = {}
    for r in rows:
        lists.setdefault(r["list_name"], []).append(r)
    return {"shared": ctx.group, "lists": {k: _view(v) for k, v in lists.items()},
            **({} if rows else {"note": "还没有清单" if not name else f"「{name}」是空的"})}


def list_clear(a: dict, ctx) -> dict:
    name, owner = _list_name(a), _owner(ctx)
    rows = db.list_items(owner, name)
    gone = [r for r in rows if r["done"] or not a.get("only_done")]
    db.list_remove([r["id"] for r in gone])
    return {"ok": True, "list": name, "removed": len(gone), "left": len(rows) - len(gone)}


# ---------------------------------------------------------------- calculator

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"abs": abs, "round": round, "min": min, "max": max, "sqrt": math.sqrt, "ceil": math.ceil,
          "floor": math.floor, "log": math.log, "log10": math.log10, "exp": math.exp, "sin": math.sin,
          "cos": math.cos, "tan": math.tan, "radians": math.radians, "degrees": math.degrees}
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 100 or abs(left) > 1e6):
            raise ValueError("乘方太大了")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS \
            and not node.keywords and len(node.args) <= 10:
        return _FUNCS[node.func.id](*[_eval(x) for x in node.args])
    raise ValueError("只支持数字、+ - * / // % **、括号和 sqrt round abs min max 这类函数")


def calculate(a: dict, ctx=None) -> dict:
    expr = str(a.get("expression") or "").strip()
    expr = expr.replace("×", "*").replace("÷", "/").replace("（", "(").replace("）", ")").replace("^", "**")
    expr = re.sub(r"(?<=\d),(?=\d{3})", "", expr)              # 1,234.5 -> 1234.5
    expr = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", expr)      # 15% -> (15/100)
    if not expr or len(expr) > 300:
        raise ValueError("expression 不能为空，也不要太长")
    try:
        value = _eval(ast.parse(expr, mode="eval"))
    except (SyntaxError, ZeroDivisionError, OverflowError, TypeError) as e:
        raise ValueError(f"算不了：{e}") from None
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("结果不是一个有限的数")
        value = int(value) if value.is_integer() and abs(value) < 1e15 else float(f"{value:.12g}")
    return {"expression": expr, "result": value}


# ---------------------------------------------------------------- dates

def date_info(a: dict, ctx=None) -> dict:
    """A solar date (YYYY-MM-DD, today, tomorrow...) or a lunar one ("lunar:2026-8-15",
    "lunar:2026-闰6-1"); returns both calendars, weekday, festivals and days from today."""
    s = str(a.get("date") or "").strip().replace("农历", "lunar:").replace("：", ":")
    today = datetime.now(_tz()).date()
    m = re.fullmatch(r"lunar:\s*(\d{4})[-年]\s*(闰|leap)?\s*(\d{1,2})[-月]\s*(\d{1,2})日?", s, re.I)
    if m:
        d = lunar.to_solar(int(m.group(1)), int(m.group(3)), int(m.group(4)), bool(m.group(2)))
    else:
        rel = {"tomorrow": 1, "明天": 1, "后天": 2, "the day after tomorrow": 2}
        d = today + timedelta(days=rel[s.lower()]) if s.lower() in rel else _day(s)
    ly, lm, ld, leap = lunar.to_lunar(d)
    days = (d - today).days
    return {"date": d.isoformat(), "weekday": "星期" + "一二三四五六日"[d.weekday()],
            "lunar": f"{lunar.year_name(ly)}{lunar.month_name(lm, leap)}{lunar.day_name(ld)}",
            "festivals": lunar.festivals(d),
            "fromToday": "今天" if days == 0 else (f"{days} 天后" if days > 0 else f"{-days} 天前")}


# ---------------------------------------------------------------- chat history

def chat_history(a: dict, ctx) -> dict:
    """Messages of the current chat in the last `hours`, optionally only those with the keywords."""
    try:
        hours = max(1, min(int(a.get("hours") or 24), 24 * 14))
    except (TypeError, ValueError):
        hours = 24
    words = [w.lower() for w in re.split(r"[\s,，、]+", a.get("query") or "") if w]
    since = time.time() - hours * 3600
    out = []
    for it in store.all_items(ctx.chat_key):
        if (it.get("ts") or 0) < since or it.get("broken"):
            continue
        who = "机器人" if it.get("role") == "assistant" else (it.get("sender") or "?")
        kind = it.get("type", "text")
        text = it.get("text") or {"image": "[图片]", "sticker": "[表情]"}.get(kind, "") or \
            (f"[文件 {it.get('fileName', '')}]" if kind == "file" else "")
        if words and not all(w in f"{who} {text}".lower() for w in words):
            continue
        out.append(f"[{datetime.fromtimestamp(it['ts'], _tz()):%m-%d %H:%M} {who}] {text[:200]}")
    cut = len(out) > 150
    return {"hours": hours, "count": len(out), "messages": out[-150:],
            **({"note": "太多了，只给了最后 150 条，可以缩短时间或加关键词"} if cut else {})}
