"""Tools the model can call: reminders, memos, memory, shop catalogues and local sites.

Every call runs with a Context describing who is talking and where, filled in by
the brain from the WeChat event, never by the model. So a person can only see
and change their own reminders and memos (the owner, in the owner chat, sees
every reminder).
"""

from __future__ import annotations

import calendar
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import db
import everyday
import lunar
import shopping

TZ = ZoneInfo(os.environ.get("TZ", "Asia/Shanghai"))
# plus "days:1,3,5" (1 = Monday ... 7 = Sunday) and "lunar:8-15" (every year on lunar month 8, day 15)
REPEATS = ("none", "daily", "weekdays", "weekly", "monthly", "yearly")
REPEAT_CN = {"none": "", "daily": "每天", "weekdays": "工作日", "weekly": "每周", "monthly": "每月", "yearly": "每年"}
LUNAR_RE = re.compile(r"^lunar:(\d{1,2})-(\d{1,2})$")
DAYS_RE = re.compile(r"^days:([1-7](?:,[1-7])*)$")
MAX_PENDING_PER_PERSON = 50
MAX_AHEAD_DAYS = 2 * 366
WEEKDAYS = "一二三四五六日"


@dataclass
class Context:
    chat: str          # chat title, where replies and reminders go
    chat_key: str
    group: bool
    person_key: str    # stable-ish id of the speaker: "owner", "id:<微信号>", or chat/name based
    person_name: str   # how to address / @ them
    owner: bool        # the owner (owner chat, or the owner's 微信号): sees and manages everything

    @property
    def is_owner(self) -> bool:
        return self.owner


REMINDER_TOOLS = {"create_reminder", "list_reminders", "cancel_reminder"}
MEMO_TOOLS = {"add_memo", "search_memos", "delete_memo"}
TASK_TOOLS = {"create_scheduled_task"}
MEMORY_TOOLS = {"remember_about_me", "forget_about_me"}
# Ledger and lists go with the memo permission; the helpers below are for everyone.
LEDGER_LIST_TOOLS = {"add_expense", "expense_report", "delete_expense", "list_add", "list_update", "list_show",
                     "list_clear"}
HELPER_TOOLS = {"calculate", "date_info", "chat_history"}
# Read-only web data: whoever may use web search may use these too.
WEB_DATA_TOOLS = {"shop_catalogues", "local_sites"}


def allowed_tools(is_owner: bool, limits: dict) -> set[str]:
    """Tool names this speaker may use (limits are set on the phone)."""
    if is_owner:
        return REMINDER_TOOLS | MEMO_TOOLS | TASK_TOOLS | MEMORY_TOOLS | WEB_DATA_TOOLS | LEDGER_LIST_TOOLS | HELPER_TOOLS
    names = MEMORY_TOOLS | HELPER_TOOLS
    if limits.get("web"):
        names |= WEB_DATA_TOOLS
    if limits.get("reminders"):
        names |= REMINDER_TOOLS
    if limits.get("memos"):
        names |= MEMO_TOOLS | LEDGER_LIST_TOOLS
    if limits.get("tasks"):
        names |= TASK_TOOLS | {"list_reminders", "cancel_reminder"}
    return names


def person_key_for(owner: bool, group: bool, chat_key: str, sender: str, sender_id: str) -> str:
    if owner:
        return "owner"
    if sender_id:
        return f"id:{sender_id}"
    if not group:
        return f"chat:{chat_key}"      # a private chat is one person
    return f"group:{chat_key}:{sender}"


def fmt(ts: float) -> str:
    d = datetime.fromtimestamp(ts, TZ)
    return f"{d.year}-{d.month:02d}-{d.day:02d}（周{WEEKDAYS[d.weekday()]}）{d:%H:%M}"


def repeat_days(repeat: str) -> list[int]:
    """ISO weekdays (1 = Monday) of a "days:..." repeat, else []."""
    m = DAYS_RE.match(repeat or "")
    return sorted({int(x) for x in m.group(1).split(",")}) if m else []


def normalize_repeat(repeat: str) -> str:
    """Validate a repeat; "days:" lists are sorted, and the common ones get their short name."""
    repeat = (repeat or "none").strip().replace(" ", "").replace("，", ",").replace("：", ":").lower()
    if repeat in REPEATS:
        return repeat
    m = LUNAR_RE.match(repeat)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
        if not (1 <= month <= 12 and 1 <= day <= 30):
            raise ValueError("农历是 lunar:月-日，月 1-12，日 1-30")
        return f"lunar:{month}-{day}"
    days = repeat_days(repeat)
    if not days:
        raise ValueError(f"repeat 只能是 {', '.join(REPEATS)}，days:1,3,5 这样的星期列表（1=周一 … 7=周日），"
                         "或 lunar:8-15 这样的农历日期")
    if days == [1, 2, 3, 4, 5]:
        return "weekdays"
    if len(days) == 7:
        return "daily"
    return "days:" + ",".join(map(str, days))


def lunar_repeat(repeat: str) -> tuple[int, int] | None:
    m = LUNAR_RE.match(repeat or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def repeat_cn(repeat: str) -> str:
    days = repeat_days(repeat)
    if days:
        return "每周" + "、".join(WEEKDAYS[d - 1] for d in days)
    lr = lunar_repeat(repeat)
    if lr:
        return f"每年农历{lunar.month_name(lr[0])}{lunar.day_name(lr[1])}"
    return REPEAT_CN.get(repeat, "")


def _next_lunar(month: int, day: int, hour: int, minute: int, after: float) -> float | None:
    """First time at hour:minute on lunar month/day (day 30 -> 29 when missing) after `after`."""
    start = datetime.fromtimestamp(after, TZ).date()
    ly = lunar.to_lunar(start)[0] - 1 if start >= lunar.BASE else lunar.FIRST_YEAR
    for y in range(max(ly, lunar.FIRST_YEAR), min(ly + 4, lunar.LAST_YEAR + 1)):
        d = lunar.to_solar(y, month, day)
        t = datetime(d.year, d.month, d.day, hour, minute, tzinfo=TZ).timestamp()
        if t > after:
            return t
    return None


def align_first(due_ts: float, repeat: str) -> float:
    """For a "days:" repeat, move the first time onto the first chosen weekday (same clock time);
    for a lunar one, onto the first matching lunar date from that day on."""
    lr = lunar_repeat(repeat)
    if lr:
        d = datetime.fromtimestamp(due_ts, TZ)
        day_start = datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp()
        return _next_lunar(lr[0], lr[1], d.hour, d.minute, day_start - 1) or due_ts
    days = repeat_days(repeat) or ([1, 2, 3, 4, 5] if repeat == "weekdays" else [])
    if not days:
        return due_ts
    d = datetime.fromtimestamp(due_ts, TZ)
    for _ in range(7):
        if d.isoweekday() in days:
            break
        d = d + timedelta(days=1)
    return datetime(d.year, d.month, d.day, d.hour, d.minute, tzinfo=TZ).timestamp()


def next_occurrence(due_ts: float, repeat: str, after: float, anchor_day: int | None = None) -> float | None:
    """Next fire time strictly after `after`, keeping the local wall-clock time.
    anchor_day: monthly repeats go back to this day after a short month (31 -> 28 -> 31)."""
    if repeat == "none":
        return None
    d = datetime.fromtimestamp(due_ts, TZ)
    lr = lunar_repeat(repeat)
    if lr:
        return _next_lunar(lr[0], lr[1], d.hour, d.minute, max(after, due_ts))
    for _ in range(4000):
        if repeat == "daily":
            d = d + timedelta(days=1)
        elif repeat == "weekdays":
            d = d + timedelta(days=1)
            while d.weekday() >= 5:
                d = d + timedelta(days=1)
        elif repeat == "weekly":
            d = d + timedelta(days=7)
        elif repeat_days(repeat):
            days = repeat_days(repeat)
            d = d + timedelta(days=1)
            while d.isoweekday() not in days:
                d = d + timedelta(days=1)
        elif repeat == "monthly":
            y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
            day = min(anchor_day or d.day, calendar.monthrange(y, m)[1])
            d = d.replace(year=y, month=m, day=day)
        elif repeat == "yearly":
            day = min(anchor_day or d.day, calendar.monthrange(d.year + 1, d.month)[1])
            d = d.replace(year=d.year + 1, day=day)
        else:
            return None
        # Re-anchor in the zone so a DST change keeps the same wall-clock time.
        d = datetime(d.year, d.month, d.day, d.hour, d.minute, tzinfo=TZ)
        if d.timestamp() > after:
            return d.timestamp()
    return None


def _parse_time(text: str) -> float:
    s = (text or "").strip().replace("T", " ").replace("/", "-")
    for f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, f).replace(tzinfo=TZ).timestamp()
        except ValueError:
            continue
    raise ValueError(f"时间格式不对：{text!r}，要用 YYYY-MM-DD HH:MM")


def _same_text(a: str, b: str) -> bool:
    """The same reminder asked twice (a retry), not a different one at the same time."""
    a, b = (re.sub(r"[\s\W_]+", "", x).lower() for x in (a, b))
    return a == b or (min(len(a), len(b)) >= 2 and (a in b or b in a))


def _reminder_view(r: dict) -> dict:
    out = {"id": r["id"], "time": fmt(r["due_ts"]), "content": r["content"]}
    if r.get("kind") == "task":
        out["type"] = "定时任务"
    if r["repeat"] != "none":
        out["repeat"] = repeat_cn(r["repeat"])
    return out


# ---------------------------------------------------------------- tool definitions

# Tools that change data get strict input checking on the provider's side (the anthropic format
# allows at most 20 strict tools); read-only ones are validated here anyway.
STRICT = {"create_reminder", "create_scheduled_task", "cancel_reminder", "add_memo", "delete_memo",
          "add_expense", "delete_expense", "list_add", "list_update", "list_clear", "remember_about_me",
          "forget_about_me"}


def _tool(name: str, description: str, properties: dict) -> dict:
    return {
        "name": name,
        "description": description,
        **({"strict": True} if name in STRICT else {}),
        "input_schema": {"type": "object", "properties": properties,
                         "required": list(properties), "additionalProperties": False},
    }


TOOL_DEFS = [
    _tool("create_reminder",
          "给当前说话的人建一个提醒。到时间后，机器人会在这个聊天里提醒他，群里会 @ 他。"
          "time 是当前时区的本地时间，格式 YYYY-MM-DD HH:MM；"
          "相对说法（“20 分钟后”“明天下午三点”）先按系统说明里的当前时间换算；"
          "换算出的秒数不足一分钟时进到下一分钟（宁晚勿早）。"
          "content 写要提醒的事，简短直接，比如“交报告”。"
          "repeat：none 一次性，daily 每天，weekdays 工作日（周一到周五），weekly 每周，monthly 每月，"
          "yearly 每年（生日、纪念日），days:1,3,5 这样自选星期几（1=周一 … 7=周日，比如“每周二四”是 days:2,4），"
          "lunar:月-日 每年农历的这一天（农历生日、传统节日，比如“每年农历八月十五”是 lunar:8-15，time 写今天的日期加时间，"
          "程序会自动排到下一个农历八月十五）。"
          "几天提醒的内容一样时只建一个（“每周二四去游泳”是一个 days:2,4）；"
          "只有每天要提醒的内容不一样时（比如周一倒垃圾、周三交作业），才按天分别建，每个用 days:<那一天>。",
          {"time": {"type": "string", "description": "YYYY-MM-DD HH:MM，本地时间"},
           "content": {"type": "string"},
           "repeat": {"type": "string", "description": "none / daily / weekdays / weekly / monthly / yearly / days:1,3,5 / lunar:8-15"}}),
    _tool("create_scheduled_task",
          "建一个定时任务：到时间后由你（机器人）去完成一件事，再把结果发到这个聊天里，"
          "比如“每天早上 9 点整理今天的重要新闻发给我”“每周一 8 点汇总本周天气”。"
          "和 create_reminder 的区别：提醒只是到点发一句话；定时任务到点要先干活（比如联网查资料）再发结果。"
          "time 是第一次执行的本地时间 YYYY-MM-DD HH:MM；instruction 写清楚到时候要做什么、结果要什么样，"
          "要能单独看懂（到时候看不到现在的聊天）；repeat 同 create_reminder。"
          "only_if：只在某种情况下才发结果时填条件（比如“京东上价格低于 5000 元”“明天会下雨”），每次执行先检查，"
          "不满足就不发；不需要条件就给空字符串。",
          {"time": {"type": "string", "description": "YYYY-MM-DD HH:MM，本地时间"},
           "instruction": {"type": "string"},
           "only_if": {"type": "string"},
           "repeat": {"type": "string", "description": "none / daily / weekdays / weekly / monthly / yearly / days:1,3,5 / lunar:8-15"}}),
    _tool("list_reminders",
          "列出当前说话的人还没触发的提醒和定时任务，含 id。主人能看到所有人的。",
          {}),
    _tool("cancel_reminder",
          "取消一个提醒。id 来自 list_reminders 或 create_reminder 的结果；"
          "不确定是哪一个时先调用 list_reminders。改时间就是取消旧的再建新的。",
          {"id": {"type": "integer"}}),
    _tool("add_memo",
          "帮当前说话的人记一条备忘，比如地址、车位号、尺码、待办清单。"
          "content 写成单独拿出来也能看懂的完整一句话。",
          {"content": {"type": "string"}}),
    _tool("search_memos",
          "在当前说话的人的备忘里查找。query 用一两个关键词（会同时匹配所有关键词）；"
          "query 为空字符串时返回最近的备忘。没找到可以换个更短的关键词再试一次。",
          {"query": {"type": "string"}}),
    _tool("delete_memo",
          "删除当前说话的人的一条备忘，id 来自 search_memos 或 add_memo 的结果。",
          {"id": {"type": "integer"}}),
    _tool("remember_about_me",
          "对方明确要你记住关于他自己的长期信息时用（“记住我不吃辣”“以后叫我小王”）。"
          "fact 写成一句不带人名的话，比如“不吃辣”“希望被叫作小王”。"
          "要查的资料（车位号、地址、清单）用 add_memo，不用这个。",
          {"fact": {"type": "string"}}),
    _tool("forget_about_me",
          "对方要你忘掉关于他的某些记忆时用。keyword 是要忘掉的内容里的关键词；"
          "要全部忘掉时 keyword 用空字符串。",
          {"keyword": {"type": "string"}}),
    _tool("add_expense",
          "记一笔账。对方说花了多少钱、买了什么多少钱、收到多少钱时用。amount 是正数；"
          f"category 从这些里选：{'、'.join(everyday.CATEGORIES)}（收到的钱选“收入”）；"
          "currency 是币种代码（CNY、USD、HKD、EUR……）：对方说了或者明显知道时填，不确定就给空字符串（程序会沿用他上次的币种或默认币种），"
          "不用为了币种追问；"
          "note 写买了什么，简短；date 是 YYYY-MM-DD，没说就给空字符串（今天）。",
          {"amount": {"type": "number"}, "currency": {"type": "string"},
           "category": {"type": "string", "enum": everyday.CATEGORIES}, "note": {"type": "string"},
           "date": {"type": "string"}}),
    _tool("expense_report",
          "查当前说话的人记过的账：总共花了多少、收入多少、按类别分别多少、最近的几笔（含 id）。"
          "period：today / yesterday / this_week / last_week / this_month / last_month / this_year / "
          "YYYY-MM / YYYY-MM-DD~YYYY-MM-DD；category 只看某一类时填，否则给空字符串。",
          {"period": {"type": "string"}, "category": {"type": "string"}}),
    _tool("delete_expense",
          "删掉一笔记错的账，id 来自 add_expense 或 expense_report 的结果。",
          {"id": {"type": "integer"}}),
    _tool("list_add",
          "往清单里加东西（购物清单、待办、要带的东西……）。群里的清单是全群共用的，私聊里的是对方自己的。"
          "list 是清单名（比如“购物清单”“待办”）；items 是要加的项目，每项一个短语。",
          {"list": {"type": "string"}, "items": {"type": "array", "items": {"type": "string"}}}),
    _tool("list_update",
          "改清单里的项目：action 为 done 表示买好了或做完了（打勾），undo 取消打勾，remove 直接删掉。"
          "items 写项目名，不用和原文一字不差。",
          {"list": {"type": "string"}, "items": {"type": "array", "items": {"type": "string"}},
           "action": {"type": "string", "enum": ["done", "undo", "remove"]}}),
    _tool("list_show",
          "看清单。list 给空字符串就列出所有清单。",
          {"list": {"type": "string"}}),
    _tool("list_clear",
          "清空一个清单。only_done 为 true 时只清掉已经打勾的。一次清掉很多项前先跟对方确认。",
          {"list": {"type": "string"}, "only_done": {"type": "boolean"}}),
    _tool("calculate",
          "精确计算（钱、比例、分账、利息、单位换算的算术部分）。expression 是算式，支持 + - * / // % ** 括号、"
          "15%（百分之十五）和 sqrt round abs min max 等函数。涉及数字的计算都用它，不要心算。",
          {"expression": {"type": "string"}}),
    _tool("date_info",
          "查某一天：星期几、农历、节日、离今天几天。date 可以是 YYYY-MM-DD、today、tomorrow，"
          "或农历 lunar:YYYY-M-D（闰月写 lunar:YYYY-闰M-D）。问“今年中秋是几号”“离春节还有几天”"
          "“我农历生日今年是哪天”时用；需要的话先用 date_info 查今天的农历年份。",
          {"date": {"type": "string"}}),
    _tool("chat_history",
          "看当前这个聊天（群或私聊）在最近 hours 小时里的聊天记录，用来回答“刚才大家聊了什么”“帮我总结一下今天的群聊”"
          "“谁说过周末聚餐的时间”这类问题。query 是关键词（都要包含），不需要就给空字符串；hours 默认 24，最多 336。",
          {"query": {"type": "string"}, "hours": {"type": "integer"}}),
    _tool("shop_catalogues",
          "查商家的特价目录（每周或每期换新），带价格和优惠（半价、省多少、几件多少钱）。目前能查澳大利亚的超市和连锁店："
          "Coles、Woolworths、IGA、Kmart、Big W、Target、Bunnings、Officeworks、Dan Murphy's、BWS、Priceline、Amcal、"
          "Myer、David Jones、Spotlight、Supercheap Auto、The Reject Shop、Best & Less、Amart 等。"
          "问这些店打折、特价、半价、某样东西这期便不便宜时先用它，比联网搜索准；目录里没有的再联网搜。"
          "location：对方住的郊区英文名或邮编（比如 Newtown 2042），从长期记忆里找；不知道就先问对方，不要猜。"
          "stores：店名列表（英文，比如 [\"Coles\", \"Woolworths\"]），最多 4 家；空列表 = Coles 和 Woolworths。"
          "category：只对超市有用，any 或 fruit-veg 水果蔬菜、meat-seafood 肉和海鲜、dairy 奶制品、deli 熟食冷藏、"
          "bakery 面包糕点、pantry 米面罐头调料早餐、snacks 零食巧克力饼干、drinks 饮料、frozen 冷冻食品和甜品、"
          "health-beauty 个护保健、household 日用清洁、baby 婴儿用品、pet 宠物、liquor 酒。"
          "keyword：英文关键词，同义词用空格隔开（比如 \"cola coke pepsi\"），任一匹配即可；不按关键词找就给空字符串。"
          "half_price_only：只要半价的。结果按半价优先、省得多的在前，最多 30 件。"
          "回复时：价格写成 $4.50 或 4.50 澳元，不要写“元”“块”；品牌名保留英文原名，商品可以用中文简单说明；挑重点说，不用全列。",
          {"location": {"type": "string"},
           "stores": {"type": "array", "items": {"type": "string"}},
           "category": {"type": "string", "enum": ["any", *shopping.CATEGORIES]},
           "keyword": {"type": "string"},
           "half_price_only": {"type": "boolean"}}),
    _tool("local_sites",
          "某个国家或地区查当地生活信息的常用网站：购物比价、油价、天气、公共交通、政府服务、租房、二手、招聘、当地中文资讯等。"
          "回答这类和当地有关的问题前先用它，再用 site:域名 去搜。country：国家或地区名（中文或英文）。",
          {"country": {"type": "string"}}),
]


# ---------------------------------------------------------------- execution

class ToolError(Exception):
    pass


def describe(name: str, args: dict, result_json: str, is_error: bool) -> str:
    """One-line Chinese summary of a tool call, kept in the chat history so the model can
    see later what it actually did (the history otherwise only holds reply texts)."""
    try:
        res = json.loads(result_json)
    except ValueError:
        res = {}
    if is_error:
        return f"{name} 失败（{res.get('error', '')}）"
    if name in ("create_reminder", "create_scheduled_task"):
        r = res.get("reminder", {})
        rep = f"，{r['repeat']}" if r.get("repeat") else ""
        noun = "定时任务" if name == "create_scheduled_task" else "提醒"
        verb = f"已有同一时间的{noun}" if res.get("alreadyExists") else f"建了{noun}"
        return f"{verb} #{r.get('id')}：{r.get('time')}「{r.get('content')}」{rep}"
    if name == "list_reminders":
        return f"查了提醒（{res.get('count', 0)} 条）"
    if name == "shop_catalogues":
        what = " ".join(x for x in (*(args.get("stores") or []), args.get("category"), args.get("keyword")) if x and x != "any")
        return f"查了特价目录（{what or 'Coles Woolworths'}，{res.get('matched', 0)} 件）"
    if name == "local_sites":
        return f"查了{res.get('country', args.get('country', ''))}的常用网站"
    if name == "add_expense":
        return f"记了一笔账 #{res.get('id')}：{res.get('category')} {res.get('amount')} {res.get('currency', '')}「{res.get('note', '')}」"
    if name == "expense_report":
        return f"查了账（{res.get('period', '')}，{res.get('count', 0)} 笔）"
    if name == "delete_expense":
        return f"删了一笔账 #{args.get('id')}"
    if name in ("list_add", "list_update", "list_show", "list_clear"):
        verb = {"list_add": "往清单加了", "list_update": "改了清单", "list_show": "看了清单", "list_clear": "清了清单"}[name]
        what = "、".join(res.get("added") or res.get("matched") or [])
        return f"{verb}「{res.get('list') or args.get('list') or '全部'}」{('：' + what) if what else ''}"
    if name == "calculate":
        return f"算了 {res.get('expression')} = {res.get('result')}"
    if name == "date_info":
        return f"查了日期 {res.get('date')}（{res.get('lunar', '')}）"
    if name == "chat_history":
        return f"看了最近 {res.get('hours')} 小时的聊天记录（{res.get('count', 0)} 条）"
    if name == "cancel_reminder":
        r = res.get("cancelled", {})
        return f"取消了提醒 #{r.get('id')}「{r.get('content')}」"
    if name == "add_memo":
        return f"记了备忘 #{res.get('id')}「{res.get('content')}」"
    if name == "search_memos":
        return f"查了备忘（关键词「{args.get('query', '')}」，{res.get('count', 0)} 条）"
    if name == "delete_memo":
        return f"删了备忘 #{args.get('id')}"
    if name == "remember_about_me":
        return f"记住了关于对方的「{args.get('fact', '')}」"
    if name == "forget_about_me":
        return f"忘掉了 {res.get('count', 0)} 条关于对方的记忆"
    return name


def execute(name: str, args: dict, ctx: Context) -> tuple[str, bool]:
    """Run one tool call. Returns (JSON text for the tool_result, is_error)."""
    try:
        result = _dispatch(name, args or {}, ctx)
        return json.dumps(result, ensure_ascii=False), False
    except (ToolError, ValueError) as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False), True


EVERYDAY = {"add_expense": everyday.add_expense, "expense_report": everyday.expense_report,
            "delete_expense": everyday.delete_expense, "list_add": everyday.list_add,
            "list_update": everyday.list_update, "list_show": everyday.list_show, "list_clear": everyday.list_clear,
            "calculate": everyday.calculate, "date_info": everyday.date_info, "chat_history": everyday.chat_history}
ONLY_IF = "【只在这种情况下才发结果："


def _dispatch(name: str, a: dict, ctx: Context) -> dict:
    now = time.time()
    if name == "local_sites":
        return shopping.local_sites(str(a.get("country") or ""))
    if name in EVERYDAY:
        return EVERYDAY[name](a, ctx)
    if name == "shop_catalogues":
        try:
            return shopping.search(a.get("location") or "", a.get("stores") or [], a.get("keyword") or "",
                                   a.get("category") or "any", bool(a.get("half_price_only")))
        except shopping.ShoppingError as e:
            raise ToolError(str(e))
    kind = "remind"
    if name == "create_scheduled_task":
        name, kind = "create_reminder", "task"
        cond = (a.get("only_if") or "").strip()
        a = {**a, "content": (a.get("instruction") or "").strip() + (f"\n{ONLY_IF}{cond}】" if cond else "")}
    if name == "create_reminder":
        content = (a.get("content") or "").strip()
        if not content:
            raise ToolError("content 不能为空")
        try:
            repeat = normalize_repeat(a.get("repeat") or "none")
        except ValueError as e:
            raise ToolError(str(e))
        due = align_first(_parse_time(a.get("time", "")), repeat)
        if due < now - 60:
            raise ToolError(f"{fmt(due)} 已经过去了（现在是 {fmt(now)}）")
        if due > now + MAX_AHEAD_DAYS * 86400:
            raise ToolError("提醒最多只能设到两年以内")
        due = max(due, now + 5)
        mine = db.pending_reminders(person_key=ctx.person_key)
        same = [r for r in mine if abs(r["due_ts"] - due) < 90 and r["repeat"] == repeat
                and r.get("kind", "remind") == kind and _same_text(r["content"], content)]
        if same:  # don't stack a second reminder for the same moment
            return {"ok": True, "alreadyExists": True, "reminder": _reminder_view(same[0]),
                    "note": "这个时间已经有一个提醒了，没有重复创建", "now": fmt(now)}
        if len(mine) >= MAX_PENDING_PER_PERSON:
            raise ToolError(f"每人最多 {MAX_PENDING_PER_PERSON} 个未触发的提醒，先取消一些")
        rid = db.add_reminder(ctx.chat, ctx.chat_key, ctx.group, ctx.person_key, ctx.person_name,
                              content, due, repeat, kind=kind)
        return {"ok": True, "reminder": _reminder_view(db.get_reminder(rid)), "now": fmt(now)}

    if name == "list_reminders":
        rows = db.pending_reminders() if ctx.owner else db.pending_reminders(person_key=ctx.person_key)
        items = []
        for r in rows:
            v = _reminder_view(r)
            if ctx.owner:
                v["for"] = r["person_name"]
                v["chat"] = r["chat"]
            items.append(v)
        out = {"count": len(items), "reminders": items, "now": fmt(now)}
        if ctx.owner:
            out["note"] = ("对方是主人，可以看所有人的提醒（for 是提醒谁，chat 是发到哪个聊天）。"
                           "问全部提醒时就全部列出，不用因为是别人的而隐藏。")
        return out

    if name == "cancel_reminder":
        r = db.get_reminder(int(a.get("id", 0)))
        if not r or r["status"] != "pending" or (not ctx.owner and r["person_key"] != ctx.person_key):
            raise ToolError("没有这个提醒（或者不是你的）")
        db.set_reminder(r["id"], status="cancelled")
        return {"ok": True, "cancelled": _reminder_view(r)}

    if name == "add_memo":
        content = (a.get("content") or "").strip()
        if not content:
            raise ToolError("content 不能为空")
        mid = db.add_memo(ctx.person_key, ctx.person_name, ctx.chat_key, content)
        return {"ok": True, "id": mid, "content": content}

    if name == "search_memos":
        words = [w for w in re.split(r"[\s,，、;；]+", a.get("query") or "") if w]
        rows = db.search_memos(ctx.person_key, words)
        return {"count": len(rows), "memos": [
            {"id": r["id"], "content": r["content"], "saved": fmt(r["created_ts"])} for r in rows]}

    if name == "delete_memo":
        if not db.delete_memo(ctx.person_key, int(a.get("id", 0))):
            raise ToolError("没有这条备忘（或者不是你的）")
        return {"ok": True}

    if name in ("remember_about_me", "forget_about_me"):
        import memory  # memory imports this module

        if name == "remember_about_me":
            fact = (a.get("fact") or "").strip()
            if not fact:
                raise ToolError("fact 不能为空")
            added = memory.add_facts(ctx.person_key, ctx.person_name, [fact],
                                     scope="group" if ctx.group else "private")
            return {"ok": True, "remembered": added or [fact], "alreadyKnown": not added}
        keyword = (a.get("keyword") or "").strip()
        removed = memory.remove_facts(ctx.person_key, ctx.person_name,
                                      None if not keyword else [keyword], exact=False)
        return {"ok": True, "forgotten": removed, "count": len(removed)}

    raise ToolError(f"unknown tool {name}")
