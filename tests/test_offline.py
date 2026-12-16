"""Offline tests: no model API, no WeChat, no network (except where marked).

Run in a throwaway container (tests/run-offline.ps1). BOT_LLM=mock, a fresh BRAIN_DATA.
Each test_* function is independent; failures are listed at the end.
"""
import io
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timedelta
from http.server import ThreadingHTTPServer

sys.path.insert(0, "/app")
import app, appapi, content, db, humanize, llm, memory, openai_api, settings, shopping, store, tools, voice, web  # noqa: E402

TZ = tools.TZ
SENT = []
app.bridge_send = lambda chat, text: (SENT.append(("text", chat, text)), {"ok": True})[1]
app.bridge_send_voice = lambda chat, audio: (SENT.append(("voice", chat, "")), {"ok": True})[1]
humanize.reply_delay = lambda *a, **k: 0


def local(y, mo, d, h=9, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TZ).timestamp()


def L(ts):
    return datetime.fromtimestamp(ts, TZ)


OWNER = tools.Context(chat="Alice", chat_key="alice", group=False, person_key="id:owner_wx", person_name="Alice", owner=True)
GUEST = tools.Context(chat="小李", chat_key="小李", group=False, person_key="id:guest_wx", person_name="小李", owner=False)


def run_tool(name, args, ctx):
    out, err = tools.execute(name, args, ctx)
    return json.loads(out), err


# ---------------------------------------------------------------- repeat rules

def test_normalize_repeat():
    assert tools.normalize_repeat("days:5,1,3") == "days:1,3,5"
    assert tools.normalize_repeat("days:1,2,3,4,5") == "weekdays"
    assert tools.normalize_repeat("days:7,6,5,4,3,2,1") == "daily"
    assert tools.normalize_repeat("none") == "none"
    for bad in ("days:0", "days:8", "每周", "days:", "weekly2"):
        try:
            tools.normalize_repeat(bad)
            raise AssertionError(f"{bad!r} accepted")
        except ValueError:
            pass


def test_repeat_cn():
    assert tools.repeat_cn("days:2,4") == "每周二、四"
    assert tools.repeat_cn("weekdays") == "工作日"
    assert tools.repeat_cn("none") == ""


def test_next_weekdays_skips_weekend():
    fri = local(2027, 1, 8, 8)            # Friday
    nxt = tools.next_occurrence(fri, "weekdays", fri)
    assert L(nxt).strftime("%a %H:%M") == "Mon 08:00", L(nxt)


def test_next_custom_days():
    wed = local(2027, 1, 6, 19)           # Wednesday
    nxt = tools.next_occurrence(wed, "days:2,4", wed)
    assert L(nxt).strftime("%a %d") == "Thu 07", L(nxt)
    nxt2 = tools.next_occurrence(nxt, "days:2,4", nxt)
    assert L(nxt2).strftime("%a %d") == "Tue 12", L(nxt2)


def test_align_first_moves_to_chosen_day():
    sun = local(2027, 1, 3, 8)            # Sunday
    assert L(tools.align_first(sun, "days:1,3,5")).strftime("%a %d %H:%M") == "Mon 04 08:00"
    assert L(tools.align_first(sun, "weekdays")).strftime("%a") == "Mon"
    assert tools.align_first(sun, "daily") == sun


def test_daily_keeps_clock_time_across_dst():
    # America/New_York (run-offline.ps1): DST starts 2027-03-14, ends 2027-11-07. 08:00 must stay 08:00 local.
    t = local(2027, 3, 12, 8)
    for _ in range(4):
        t = tools.next_occurrence(t, "daily", t)
        assert L(t).hour == 8, L(t)
    t = local(2027, 11, 5, 8)
    for _ in range(4):
        t = tools.next_occurrence(t, "daily", t)
        assert L(t).hour == 8, L(t)


def test_monthly_31st_does_not_drift():
    t = local(2027, 1, 31, 9)
    days = []
    for _ in range(4):
        t = tools.next_occurrence(t, "monthly", t, anchor_day=31)
        days.append(L(t).day)
    assert days == [28, 31, 30, 31], days     # Feb 28, Mar 31, Apr 30, May 31


def test_next_occurrence_is_after_now():
    old = local(2026, 1, 1, 8)
    now = time.time()
    nxt = tools.next_occurrence(old, "daily", now)
    assert now < nxt <= now + 86400 + 3600


# ---------------------------------------------------------------- reminder / memo tools

def test_create_reminder_validation():
    past = (datetime.now(TZ) - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
    res, err = run_tool("create_reminder", {"time": past, "content": "x", "repeat": "none"}, OWNER)
    assert err and "过去" in res["error"], res
    far = (datetime.now(TZ) + timedelta(days=900)).strftime("%Y-%m-%d %H:%M")
    res, err = run_tool("create_reminder", {"time": far, "content": "x", "repeat": "none"}, OWNER)
    assert err, res
    soon = (datetime.now(TZ) + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M")
    res, err = run_tool("create_reminder", {"time": soon, "content": "", "repeat": "none"}, OWNER)
    assert err, res
    res, err = run_tool("create_reminder", {"time": "明天三点", "content": "x", "repeat": "none"}, OWNER)
    assert err, res
    res, err = run_tool("create_reminder", {"time": soon, "content": "开会", "repeat": "none"}, OWNER)
    assert not err and res["ok"], res
    res2, _ = run_tool("create_reminder", {"time": soon, "content": "开会", "repeat": "none"}, OWNER)
    assert res2.get("alreadyExists"), res2


def test_guest_cannot_touch_owner_reminders():
    soon = (datetime.now(TZ) + timedelta(hours=5)).strftime("%Y-%m-%d %H:%M")
    res, _ = run_tool("create_reminder", {"time": soon, "content": "主人的秘密提醒", "repeat": "none"}, OWNER)
    rid = res["reminder"]["id"]
    lst, _ = run_tool("list_reminders", {}, GUEST)
    assert all("秘密" not in r["content"] for r in lst["reminders"]), lst
    res, err = run_tool("cancel_reminder", {"id": rid}, GUEST)
    assert err, res
    assert db.get_reminder(rid)["status"] == "pending"
    lst, _ = run_tool("list_reminders", {}, OWNER)
    assert any("秘密" in r["content"] for r in lst["reminders"])


def test_guest_cannot_read_or_delete_owner_memos():
    res, _ = run_tool("add_memo", {"content": "主人的银行卡尾号 1234"}, OWNER)
    mid = res.get("id") or res.get("memo", {}).get("id")
    found, _ = run_tool("search_memos", {"query": "银行"}, GUEST)
    assert "1234" not in json.dumps(found, ensure_ascii=False), found
    found, _ = run_tool("search_memos", {"query": ""}, GUEST)
    assert "1234" not in json.dumps(found, ensure_ascii=False), found
    if mid:
        res, err = run_tool("delete_memo", {"id": mid}, GUEST)
        assert err, res


def test_pending_cap_per_person():
    ctx = tools.Context(chat="cap", chat_key="cap", group=False, person_key="id:cap", person_name="cap", owner=False)
    base = datetime.now(TZ) + timedelta(days=1)
    errs = 0
    for i in range(tools.MAX_PENDING_PER_PERSON + 2):
        t = (base + timedelta(minutes=10 * i)).strftime("%Y-%m-%d %H:%M")
        _, err = run_tool("create_reminder", {"time": t, "content": f"r{i}", "repeat": "none"}, ctx)
        errs += err
    assert errs == 2, errs


def test_allowed_tools_follow_limits():
    lim = dict(settings.DEFAULT_LIMITS, reminders=False, memos=False, tasks=False, web=False)
    names = tools.allowed_tools(False, lim)
    assert not names & (tools.REMINDER_TOOLS | tools.MEMO_TOOLS | tools.TASK_TOOLS | tools.WEB_DATA_TOOLS), names
    assert tools.allowed_tools(True, lim) >= tools.REMINDER_TOOLS | tools.TASK_TOOLS


# ---------------------------------------------------------------- owners, binding, limits

def test_owners_add_remove():
    settings.add_owner("a_wx", "A", "A")
    assert not settings.add_owner("a_wx", "A2")          # already an owner
    assert settings.is_owner_id("a_wx")
    assert settings.remove_owner("a_wx") and not settings.is_owner_id("a_wx")
    assert not settings.is_owner_id("")


def test_bind_wrong_codes_void_the_code():
    code = settings.new_bind_code()["code"]
    wrong = f"{(int(code) + 1) % 1000000:06d}"
    for _ in range(settings.BIND_MAX_TRIES - 1):
        settings.try_bind(f"绑定 {wrong}", "attacker", "x", "x")
        assert settings.binding_active()
    msg = settings.try_bind(f"绑定 {wrong}", "attacker", "x", "x")
    assert "作废" in msg and not settings.binding_active(), msg
    msg = settings.try_bind(f"绑定 {code}", "attacker", "x", "x")    # the real code no longer works
    assert not settings.is_owner_id("attacker"), msg


def test_bind_success_and_repeat():
    code = settings.new_bind_code()["code"]
    assert settings.try_bind(f"绑定 {code}", "", "B", "B").startswith("我还没读到")   # no 微信号 yet
    assert "成功" in settings.try_bind(f"绑定{code}", "b_wx", "B", "B")
    assert settings.is_owner_id("b_wx") and not settings.binding_active()
    code = settings.new_bind_code()["code"]
    assert "本来就是" in settings.try_bind(f"绑定 {code}", "b_wx", "B", "B")
    settings.remove_owner("b_wx")
    assert settings.try_bind("随便说说", "b_wx", "B", "B") is None


def test_set_limits_types():
    cur = settings.set_limits({"dailyReplies": -5, "voice": "false", "web": 0, "nope": 1})
    assert cur["dailyReplies"] == 0 and cur["voice"] is False and cur["web"] is False and "nope" not in cur, cur
    cur = settings.set_limits({"dailyReplies": "40", "voice": "true"})
    assert cur["dailyReplies"] == 40 and cur["voice"] is True, cur
    settings.set_limits(dict(settings.DEFAULT_LIMITS))


# ---------------------------------------------------------------- storage

def test_store_path_stays_inside():
    for key in ("../../etc/passwd", "..\\..\\x", "/abs", "a" * 500, ""):
        p = os.path.realpath(store._path(key))
        assert p.startswith(os.path.realpath(store.CHAT_DIR) + os.sep), (key, p)


# ---------------------------------------------------------------- app API over HTTP

_srv = None


def api(method, path, body=None, token="test-app-token", headers=None):
    global _srv
    if _srv is None:
        _srv = ThreadingHTTPServer(("127.0.0.1", 0), appapi.Handler)
        threading.Thread(target=_srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{_srv.server_address[1]}{path}"
    data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
    h = {"Content-Type": "application/json", **(headers or {})}
    if token is not None:
        h["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def test_api_auth():
    assert api("GET", "/api/status", token=None)[0] == 401
    assert api("GET", "/api/status", token="wrong")[0] == 401
    assert api("GET", "/api/status", token="test-app-token-x")[0] == 401
    assert api("GET", "/api/status")[0] == 200



def raw_get(path):
    """GET without a token; returns (status, headers, body bytes)."""
    api("GET", "/api/status")                               # make sure the server is up
    url = f"http://127.0.0.1:{_srv.server_address[1]}{path}"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_web_app_served_safely():
    st, h, body = raw_get("/")
    assert st == 200 and b"app.js" in body and h["Content-Type"].startswith("text/html"), (st, h)
    csp = h.get("Content-Security-Policy", "")
    assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and "unsafe-inline" not in csp, csp
    assert h.get("X-Content-Type-Options") == "nosniff"
    for name in ("app.js", "app.css", "sw.js", "manifest.webmanifest", "icon-192.png", "apple-touch-icon.png"):
        assert raw_get("/" + name)[0] == 200, name
    for bad in ("/../appapi.py", "/%2e%2e/appapi.py", "/appapi.py", "/web/app.js", "/.env", "/index.html/x", "/app.js?x=../../"):
        st, _, body = raw_get(bad)
        assert st == 404 or (bad.startswith("/app.js?") and st == 200), (bad, st)
        assert b"import " not in body, bad
    assert api("POST", "/", {})[0] == 404
    st, r = api("GET", "/api/status")
    assert r.get("botName"), r


def test_web_app_never_uses_innerhtml():
    src = open("/app/web/app.js", encoding="utf-8").read()
    for bad in (".innerHTML", ".outerHTML", "insertAdjacentHTML(", "eval(", "document.write(", "new Function("):
        assert bad not in src, bad


def test_api_bad_bodies():
    assert api("POST", "/api/memos", b"{not json")[0] == 400
    assert api("POST", "/api/memos", b"[1,2]")[0] == 400
    # The server refuses an oversized body from its Content-Length alone, without reading it, so only the
    # headers are sent here (sending the whole megabyte races the server closing the connection).
    api("GET", "/api/status")  # make sure the server is up
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", _srv.server_address[1], timeout=20)
    conn.putrequest("POST", "/api/memos")
    for k, v in {"Authorization": "Bearer test-app-token", "Content-Type": "application/json",
                 "Content-Length": str(appapi.MAX_BODY + 1)}.items():
        conn.putheader(k, v)
    conn.endheaders()
    assert conn.getresponse().status == 413
    conn.close()
    assert api("POST", "/api/memos", {"content": "  "})[0] == 400
    assert api("GET", "/api/nothing")[0] == 404


def test_api_reminders_crud():
    soon = (datetime.now(TZ) + timedelta(days=1)).replace(hour=10, minute=0).strftime("%Y-%m-%d %H:%M")
    st, r = api("POST", "/api/reminders", {"chat": "", "content": "x", "time": soon})
    assert st == 400, r
    st, r = api("POST", "/api/reminders", {"chat": "群", "isGroup": True, "content": "x", "time": soon})
    assert st == 400 and "@" in r["error"], r
    st, r = api("POST", "/api/reminders", {"chat": "小李", "content": "x", "time": soon, "repeat": "每周"})
    assert st == 400, r
    st, r = api("POST", "/api/reminders", {"chat": "小李", "content": "x", "time": "2020-01-01 10:00"})
    assert st == 400, r
    st, r = api("POST", "/api/reminders", {"chat": "小李", "content": "喝水", "time": soon, "repeat": "days:3,1"})
    assert st == 200 and r["reminder"]["repeat"] == "days:1,3", r
    rid = r["reminder"]["id"]
    st, r = api("PUT", f"/api/reminders/{rid}", {"content": "多喝水", "repeat": "daily"})
    assert st == 200 and r["reminder"]["content"] == "多喝水" and r["reminder"]["repeat"] == "daily", r
    st, r = api("PUT", f"/api/reminders/{rid}", {"repeat": "bad"})
    assert st == 400, r
    assert api("DELETE", f"/api/reminders/{rid}")[0] == 200
    assert api("DELETE", f"/api/reminders/{rid}")[0] == 404
    assert api("PUT", "/api/reminders/999999", {"content": "x"})[0] == 404
    st, r = api("POST", "/api/reminders", {"chat": "小李", "time": soon, "perDay": {"1": "周一", "5": "周五", "9": "x"}})
    assert st == 200 and len(r["reminders"]) == 2, r
    for x in r["reminders"]:
        api("DELETE", f"/api/reminders/{x['id']}")


def test_api_monthly_31_via_app():
    st, r = api("POST", "/api/reminders", {"chat": "小李", "content": "房租", "time": "2027-01-31 09:00",
                                           "repeat": "monthly"})
    assert st == 200, r
    row = db.get_reminder(r["reminder"]["id"])
    assert row.get("anchor_day") == 31, row
    api("DELETE", f"/api/reminders/{row['id']}")


def test_api_chats_path_traversal():
    store.append("normal", {"role": "user", "text": "hi", "ts": time.time()})
    st, r = api("GET", "/api/chats/..%2F..%2Fetc%2Fpasswd/messages")
    assert st == 200 and r["messages"] == [], r
    st, r = api("GET", "/api/chats/normal/messages?limit=abc")
    assert st == 400, r
    st, r = api("GET", "/api/chats/normal/messages?limit=5&before=-3")
    assert st == 200, r


def test_api_settings_and_owners():
    st, r = api("PUT", "/api/settings", {"limits": {"dailyReplies": 7, "voice": True}, "replyTo": {"private": ["*"], "groups": []}})
    assert st == 200 and r["limits"]["dailyReplies"] == 7 and r["replyTo"]["groups"] == [], r
    st, r = api("PUT", "/api/settings", {"limits": {"dailyReplies": "abc"}})
    assert st == 400, r
    assert api("POST", "/api/owners", {"wxid": ""})[0] == 400
    st, r = api("POST", "/api/owners", {"wxid": "c_wx", "name": "C"})
    assert st == 200 and any(o["wxid"] == "c_wx" for o in r["owners"]), r
    assert api("DELETE", "/api/owners/c_wx")[0] == 200
    assert api("DELETE", "/api/owners/c_wx")[0] == 404
    st, b = api("POST", "/api/owners/bind")
    assert st == 200 and len(b["code"]) == 6
    assert api("DELETE", "/api/owners/bind")[0] == 200 and not settings.binding_active()
    settings.set_limits(dict(settings.DEFAULT_LIMITS))


def test_api_people_label():
    st, r = api("PUT", "/api/people/chat%3A%E5%B0%8F%E6%9D%8E", {"relation": "妈妈" * 50, "notes": "x" * 2000})
    assert st == 200
    p = db.get_person("chat:小李")
    assert len(p["relation"]) <= 30 and len(p["notes"]) <= 500, p


def test_app_uses_only_existing_routes():
    """Every endpoint the Android app calls must exist (catches app/server drift)."""
    src = ""
    root = "/src/android/app/src/main/java/com/wechatbot/app"
    for f in os.listdir(root):
        src += open(os.path.join(root, f), encoding="utf-8").read()
    calls = set(re.findall(r'api\.(get|post|put|delete)\("([a-z]+)(?:[/?"$])', src))
    assert calls, "no API calls found in the app source"
    missing = []
    for method, res in sorted(calls):
        st, r = api("GET", f"/api/{res}") if method == "get" else (None, None)
        if st == 404 and "没有这个接口" in (r or {}).get("error", ""):
            missing.append(res)
        if method != "get" and res not in ("reminders", "memos", "people", "settings", "owners", "contacts"):
            missing.append(f"{method} {res}")
    assert not missing, missing


# ---------------------------------------------------------------- message handling (mock LLM)

def ev(chat, text, *, group=False, out=False, sender=None, wxid="", at=False, eid=None):
    return {"event": "message", "id": eid or f"e{time.time_ns()}", "chat": chat, "chatKey": app.chat_key(chat),
            "isGroup": group, "direction": "out" if out else "in", "sender": sender or chat, "senderId": wxid,
            "type": "text", "text": text, "raw": text, "atMe": at, "ts": time.time()}


def deliver(brain, *events):
    SENT.clear()
    for e in events:
        brain.handle(e)
    for k in list(brain.due):
        brain.reply(k, brain.due.pop(k))
    time.sleep(0.2)
    return list(SENT)


def test_triggers():
    settings.add_owner("owner_wx", "Alice", "Alice")
    settings.set_reply_to(["小李"], ["测试群"])
    settings.set_limits(dict(settings.DEFAULT_LIMITS))
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    assert deliver(b, ev("Alice", "你好", wxid="owner_wx")), "owner private"
    assert deliver(b, ev("小李", "你好", wxid="li_wx")), "listed private"
    assert not deliver(b, ev("陌生人", "你好", wxid="x_wx")), "unlisted private must not reply"
    assert not deliver(b, ev("测试群", "大家好", group=True, sender="小王", wxid="w_wx")), "group without @"
    s = deliver(b, ev("测试群", "@机器人 在吗", group=True, sender="小王", wxid="w_wx", at=True))
    assert s and s[0][2].startswith("@小王 "), s
    assert not deliver(b, ev("别的群", "@机器人 在吗", group=True, sender="小王", wxid="w_wx", at=True)), "unlisted group"
    assert deliver(b, ev("别的群", "@机器人 在吗", group=True, sender="Alice", wxid="owner_wx", at=True)), "owner in any group"
    assert deliver(b, ev(settings.OWNER_CHAT, "帮我看看", out=True)), "owner chat"
    assert not deliver(b, ev("小李", "我自己发的", out=True)), "own message elsewhere"
    e = ev("Alice", "重复事件", wxid="owner_wx", eid="same-id")
    assert deliver(b, e) and not deliver(b, dict(e)), "duplicate event id"
    settings.set_reply_to(["*"], ["*"])


def test_echo_of_own_reply_ignored():
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    store.append("echo", {"role": "assistant", "text": "这是我刚发的", "ts": time.time()})
    assert not deliver(b, ev(settings.OWNER_CHAT, "x", out=True) | {"chat": "echo", "chatKey": "echo", "text": "这是我刚发的", "raw": "这是我刚发的"})


def test_daily_limit_notice_once():
    settings.set_limits({"dailyReplies": 1})
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    assert deliver(b, ev("限额", "一", wxid="lim_wx"))
    s = deliver(b, ev("限额", "二", wxid="lim_wx"))
    assert s and s[0][2] == app.LIMIT_NOTICE, s
    assert not deliver(b, ev("限额", "三", wxid="lim_wx"))
    assert deliver(b, ev("Alice", "主人不受限", wxid="owner_wx"))
    settings.set_limits(dict(settings.DEFAULT_LIMITS))


def test_binding_through_messages():
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    code = settings.new_bind_code()["code"]
    s = deliver(b, ev("新主人", f"绑定 {code}", wxid="new_wx"))
    assert s and "成功" in s[0][2] and settings.is_owner_id("new_wx"), s
    settings.remove_owner("new_wx")
    code = settings.new_bind_code()["code"]
    s = deliver(b, ev("群", f"绑定 {code}", group=True, sender="坏人", wxid="bad_wx", at=True))
    assert not settings.is_owner_id("bad_wx"), "binding must not work in groups"
    api("DELETE", "/api/owners/bind")


def test_trouble_notice_once():
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    real = llm.reply

    def broken(*a, **k):
        raise llm.LLMError("overloaded")
    llm.reply = broken
    try:
        s1 = deliver(b, ev("Alice", "在吗", wxid="owner_wx"))
        s2 = deliver(b, ev("Alice", "在吗？", wxid="owner_wx"))
        s3 = deliver(b, ev("测试群", "@机器人 在吗", group=True, sender="小王", wxid="w_wx", at=True))
    finally:
        llm.reply = real
    assert len(s1) == 1 and s1[0][2] == app.TROUBLE_NOTICE, s1
    assert not s2, s2                                   # not again within 10 minutes
    assert s3 and s3[0][2] == f"@小王 {app.TROUBLE_NOTICE}", s3

def test_watch_list():
    settings.set_reply_to(["小李"], ["测试群"])
    w = app.watch_list()
    assert not w["all"] and {"小李", "测试群", settings.OWNER_CHAT} <= set(w["chats"]), w
    settings.new_bind_code()
    assert app.watch_list()["all"]
    api("DELETE", "/api/owners/bind")
    settings.set_reply_to(["*"], ["*"])
    assert app.watch_list()["all"]


# ---------------------------------------------------------------- text helpers

def test_clean_reply():
    assert app.clean_reply("**粗体** 和 __下划线__\n# 标题") == "粗体 和 下划线\n标题"
    assert "〔操作记录" not in app.clean_reply("好的〔操作记录：建了提醒 #5〕")
    long = "很长的一句话。" * 600
    out = app.clean_reply(long)
    assert len(out) < app.MAX_REPLY_CHARS + 40 and out.endswith("先说到这里）"), len(out)
    assert app.clean_reply("看这里 [天气预报](https://a.example/w)") == "看这里 天气预报 https://a.example/w"
    assert app.clean_reply("[https://a.example/w](https://a.example/w)") == "https://a.example/w"
    out = app.clean_reply(long + "\nhttps://a.example/source-page\n来源：https://b.example/x")
    assert out.endswith("https://a.example/source-page\n来源：https://b.example/x") and "先说到这里" in out, out[-120:]
    assert len(out) <= app.MAX_REPLY_CHARS + 40, len(out)


def test_needs_polish():
    assert llm.needs_polish("The forecast says Partly cloudy. Slight chance of a shower in the morning.", "明天下雨吗")
    assert not llm.needs_polish("See you tomorrow, take care on the way!", "翻译成英文")
    assert not llm.needs_polish("Walmart 目录 https://a.b/c-d-e-f-g-h", "查")
    assert not llm.needs_polish("Sure, here is the answer you asked for today", "what is the weather like today")


def test_memory_filter():
    for bad in ("工作日早上 8 点吃药提醒已取消", "每周三 9 点超市半价定时任务", "车位号的备忘已删除"):
        assert memory.NOT_A_FACT.search(bad), bad
    for good in ("女儿叫小美，8 岁", "住在海边", "不吃辣"):
        assert not memory.NOT_A_FACT.search(good), good


def test_humanize_off():
    assert humanize.reply_delay(100, 300, 0) == 0 or not humanize.HUMANIZE


# ---------------------------------------------------------------- files

def test_zip_bomb_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"\0" * (content.MAX_OFFICE_UNZIPPED + 1024))
    data = buf.getvalue()
    assert len(data) < 2_000_000, len(data)
    try:
        content._check_zip(data, "bomb.docx")
        raise AssertionError("zip bomb accepted")
    except content.MediaError:
        pass


def test_xlsx_row_cap():
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for i in range(content.MAX_SHEET_ROWS + 50):
        ws.append([i, "x"])
    buf = io.BytesIO()
    wb.save(buf)
    text = content._xlsx_text(buf.getvalue())
    assert "没有读" in text and text.count("\n") <= content.MAX_SHEET_ROWS + 5


# ---------------------------------------------------------------- shopping (offline samples)

SAMPLE = '''<div class="item-landscape"> <a href="/69334/food-and-beverage/groceries/biscuits-and-snacks/pringles-134g/693341005/" class="item-image"></a>
<span class="item-details-container"><span class="item-details"><h1><a href="/69334/x" class="item-name"> Pringles Potato Chips 134g </a></h1>
<div class="price-options "> <span class="price"> $2.75 each</span> <br /> 1/2 Price, Save $2.75 <br /></div>
<a class="more-info-button" href="#">More Info</a></span></span></div>
<div class="item-landscape"> <a href="/69334/food-and-beverage/confectionery/choc-bar/693341006/" class="item-image"></a>
<span class="item-details"><h1><a href="/69334/y" class="item-name"> Choc Bar 50g </a></h1>
<span class="price"> $2.00 each</span> Range was $3.00 <a class="more-info-button" href="#">More</a></span></div>'''


def test_catalogue_parser():
    items = shopping._parse_catalogue_page(SAMPLE, "Coles")
    assert len(items) == 2, items
    a, b = items
    assert a["name"] == "Pringles Potato Chips 134g" and a["half"] and a["saving"] == 2.75 and a["store"] == "Coles", a
    assert a["category"].endswith("biscuits-and-snacks"), a
    assert a["url"] == ("https://salefinder.com.au/69334/food-and-beverage/groceries/biscuits-and-snacks/"
                        "pringles-134g/693341005/"), a
    assert not b["half"] and b["saving"] == 1.0 and b["category"].endswith("confectionery"), b
    shopping._locations["newtown 2042"] = ("438", "Newtown, 2042")
    shopping._catalogues[("coles", "438")] = {"id": ("x",), "slug": "Coles", "valid": "Wed – Tue", "items": items,
                                              "checked": time.time(), "used": time.time()}
    r = shopping.search("Newtown 2042", ["coles"], "", "snacks", True)
    assert r["matched"] == 1 and r["items"][0]["name"].startswith("Pringles") and r["region"] == "Newtown, 2042", r
    assert r["items"][0]["url"].startswith("https://salefinder.com.au/69334/") and r["catalogues"] == {"Coles": "x"}, r
    r = shopping.search("Newtown 2042", "coles", "cola", "any", False)
    assert r["matched"] == 0, r                     # "cola" must not match "Choc"/"Chocolate"
    r = shopping.search("Newtown 2042", ["Coles"], "", "any", False)
    assert r["matched"] == 1, r                     # supermarket, no filter: the half-price ones
    try:
        shopping.search("", ["coles"])
        raise AssertionError("accepted an empty location")
    except shopping.ShoppingError:
        pass
    try:
        shopping.search("Newtown 2042", ["a", "b", "c", "d", "e"])
        raise AssertionError("accepted five stores")
    except shopping.ShoppingError:
        pass
    assert shopping.resolve_store("Dan Murphy's") == "Dan-Murphys" and shopping.resolve_store("woolies") == "Woolworths"
    assert shopping.resolve_store("big w") == "Big-W" and shopping.store_name("Big-W") == "Big W"
    assert shopping.resolve_store("Cheap Shop") == "Cheap-Shop"


def test_current_catalogues():
    from datetime import date
    def entry(name, cid, start, end):
        return (f'<a href="/kmart-catalogue/{name}/{cid}/catalogue2">{name}</a> '
                f'<span>Offer valid {start} - {end}</span><div>{"x" * 50}</div>')
    page = "".join([entry("christmas-gifts", 69229, "Tue 8 Dec 2026", "Tue 22 Dec 2026"),
                    entry("toys", 69100, "Thu 26 Nov 2026", "Wed 16 Dec 2026"),
                    entry("price-list", 67067, "Thu 13 Aug 2026", "Wed 14 Aug 2030"),     # year-round: too old
                    entry("next-week", 69300, "Thu 17 Dec 2026", "Wed 30 Dec 2026"),      # not started yet
                    entry("expired", 68000, "Thu 5 Nov 2026", "Wed 11 Nov 2026")])
    cats = shopping._current_catalogues(page, "Kmart", date(2026, 12, 13))
    assert [u.split("/")[4] for u, _ in cats] == ["christmas-gifts", "toys"], cats
    assert cats[0][1] == "Tue 8 Dec – Tue 22 Dec", cats
    page = "".join([entry("coles-catalogue-nsw-metro", 2, "Wed 9 Dec 2026", "Tue 15 Dec 2026"),
                    entry("liquorland-catalogue-nsw-metro", 3, "Wed 9 Dec 2026", "Tue 15 Dec 2026"),
                    entry("crafted-to-shine", 1, "Thu 3 Dec 2026", "Wed 30 Dec 2026")]).replace("kmart", "coles")
    cats = shopping._current_catalogues(page, "Coles", date(2026, 12, 13))
    assert len(cats) == 1 and "coles-catalogue-nsw-metro" in cats[0][0], cats


def test_local_sites():
    r = shopping.local_sites("Australia")
    assert r["country"] == "澳大利亚" and "seek.com.au" in r["sites"]["招聘"], r
    assert shopping.local_sites("UK")["country"] == "英国" and shopping.local_sites("美国")["sites"]["油价"] == "gasbuddy.com"
    assert "known" in shopping.local_sites("Narnia")
    assert len(shopping.GUIDE) == len(shopping.SITES) == 13


def test_resolve_location():
    real = shopping._get
    shopping._get = lambda url, cookie="": ('({"suggestions":[{"data":"5698","value":"NEWTOWN, 3220"},'
                                            '{"data":"438","value":"NEWTOWN, 2042"}]})')
    try:
        shopping._locations.clear()
        assert shopping.resolve_location("Newtown NSW 2042") in (("438", "Newtown, 2042"), ("5698", "Newtown, 3220"))
        shopping._locations.clear()
        assert shopping.resolve_location("Newtown") == ("5698", "Newtown, 3220")
    finally:
        shopping._get = real
        shopping._locations.clear()


def test_shopping_sites_in_prompt():
    rules = shopping.prompt_rules()
    for place in ("中国大陆", "美国", "英国", "日本", "德国", "澳大利亚"):
        assert place in rules, place
    assert "smzdm.com" in llm.SYSTEM and "site:" in llm.SYSTEM
    assert {"shop_catalogues", "local_sites"} <= tools.WEB_DATA_TOOLS
    assert any(t["name"] == "shop_catalogues" and "location" in t["input_schema"]["required"]
               for t in tools.TOOL_DEFS)
    assert "local_sites" in llm.SYSTEM and "shop_catalogues" in llm.SYSTEM


# ---------------------------------------------------------------- persona, model formats, web, voice

def test_default_persona():
    assert "俏皮" in llm.PERSONA and llm.PERSONA in llm.SYSTEM
    assert llm._read_persona("personas/does-not-exist.txt") is None


def test_llm_settings_errors():
    saved = (llm.MODEL, llm.API_KEY, llm.FORMAT, llm.BASE_URL)
    try:
        llm.MODEL, llm.API_KEY, llm.FORMAT, llm.BASE_URL = "", "k", "openai", "http://x/v1"
        for bad, word in ((dict(MODEL=""), "LLM_MODEL"), (dict(MODEL="m", API_KEY=""), "LLM_API_KEY"),
                          (dict(MODEL="m", API_KEY="k", BASE_URL=""), "LLM_BASE_URL")):
            for k, v in bad.items():
                setattr(llm, k, v)
            try:
                llm._cfg()
                raise AssertionError(f"accepted {bad}")
            except llm.LLMError as e:
                assert word in str(e), e
    finally:
        llm.MODEL, llm.API_KEY, llm.FORMAT, llm.BASE_URL = saved


def test_openai_convert():
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    doc = {"type": "document", "title": "a.txt", "source": {"type": "text", "media_type": "text/plain", "data": "hello"}}
    msgs = [{"role": "user", "content": [{"type": "text", "text": "[12-01 10:00 Alice] hi", "cache_control": {}}]},
            {"role": "assistant", "content": [{"type": "text", "text": "hey"}, {"type": "text", "text": "〔操作记录：x〕"}]},
            {"role": "user", "content": [{"type": "text", "text": "看图"}, img, doc]}]
    out = openai_api.convert("SYS", msgs, "NOW")
    assert out[0] == {"role": "system", "content": "SYS"} and out[-1] == {"role": "system", "content": "NOW"}
    assert out[1]["content"] == "[12-01 10:00 Alice] hi"                 # text only: a plain string
    assert out[2]["role"] == "assistant" and "hey" in out[2]["content"]
    parts = out[3]["content"]
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,") and "hello" in parts[2]["text"]
    openai_api._system_first_only = True
    try:
        out = openai_api.convert("SYS", msgs[:1], "NOW")
        assert len(out) == 2 and "NOW" in out[-1]["content"] and out[-1]["role"] == "user"
    finally:
        openai_api._system_first_only = False


def test_openai_tool_rounds():
    replies = [
        {"choices": [{"message": {"content": "", "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "add_memo", "arguments": '{"content": "车位 B2"}'}},
            {"id": "c2", "type": "function", "function": {"name": "nope", "arguments": "{}"}}]},
            "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
        {"choices": [{"message": {"content": "<think>hmm</think>记下啦"}, "finish_reason": "stop"}],
         "usage": {"prompt_tokens": 20, "completion_tokens": 3}},
    ]
    sent, ran = [], []

    def fake_post(base, key, proxy, body, timeout=180):
        sent.append(body)
        return replies[len(sent) - 1]
    real = openai_api._post
    openai_api._post = fake_post
    try:
        cfg = {"base_url": "http://x/v1", "api_key": "k", "model": "m", "proxy": ""}
        defs = [t for t in tools.TOOL_DEFS if t["name"] == "add_memo"]
        text, info = openai_api.reply(cfg, "SYS", [{"role": "user", "content": [{"type": "text", "text": "记一下"}]}],
                                      "NOW", defs, lambda n, a: (ran.append((n, a)), ('{"ok": true}', False))[1],
                                      False, 8)
    finally:
        openai_api._post = real
    assert text == "记下啦" and ran == [("add_memo", {"content": "车位 B2"})], (text, ran)
    assert info["tools"] == ["add_memo"] and info["in"] == 30, info
    second = sent[1]["messages"]
    assert second[-3]["role"] == "assistant" and second[-2]["tool_call_id"] == "c1" and "没有 nope" in second[-1]["content"]
    assert [t["function"]["name"] for t in sent[0]["tools"]] == ["add_memo"]       # web off: no web tools


def test_openai_vision_fallback():
    calls = []

    def fake_post(base, key, proxy, body, timeout=180):
        calls.append(body)
        if any(isinstance(m["content"], list) for m in body["messages"]):
            raise openai_api.APIError("image input not supported", 400)
        return {"choices": [{"message": {"content": "看不了图"}, "finish_reason": "stop"}]}
    real = openai_api._post
    openai_api._post = fake_post
    try:
        img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
        text, _ = openai_api.reply({"base_url": "u", "api_key": "k", "model": "m", "proxy": ""}, "SYS",
                                   [{"role": "user", "content": [{"type": "text", "text": "看"}, img]}], "NOW",
                                   [], None, False, 8)
    finally:
        openai_api._post = real
        openai_api._no_vision = False
    assert text == "看不了图" and len(calls) == 2 and "看不了图片" in calls[1]["messages"][1]["content"]


def test_web_fetch_refuses_private_addresses():
    for url in ("http://127.0.0.1/", "http://localhost:8810/api/status", "http://10.0.0.1/", "http://192.168.1.1/",
                "http://169.254.169.254/latest/meta-data", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/"):
        try:
            web.fetch(url)
            raise AssertionError(f"fetched {url}")
        except web.WebError:
            pass
    title, text = web.html_text("<html><head><title>T</title><script>x=1</script></head>"
                                "<body><p>Hello</p><style>p{}</style><div>World</div></body></html>")
    assert title == "T" and "Hello" in text and "World" in text and "x=1" not in text and "p{}" not in text
    names = [t["name"] for t in web.tool_defs()]
    assert names == (["web_search", "web_fetch"] if web.SEARCH_URL else ["web_fetch"])


def test_voice_request_formats():
    captured = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b"\xff" * 2000

    class Opener:
        def open(self, req, timeout=0):
            captured.append(req)
            return Resp()
    saved = (voice.API_URL, voice.API_KEY, voice.VOICE, voice.FORMAT, voice.MODEL, voice.DAILY_CHARS)
    real = voice.urllib.request.build_opener
    voice.urllib.request.build_opener = lambda *h: Opener()
    try:
        voice.API_URL, voice.API_KEY, voice.VOICE, voice.MODEL, voice.DAILY_CHARS = "https://tts.example/v1", "key", "v1", "", 10_000
        voice.FORMAT = "speech"
        assert voice.synthesize("明天要带伞哦") == b"\xff" * 2000
        r = captured[-1]
        body = json.loads(r.data)
        assert r.full_url == "https://tts.example/v1/audio/speech" and r.headers["Authorization"] == "Bearer key"
        assert body["input"] == "明天要带伞哦" and body["voice"] == "v1" and "model" not in body
        voice.FORMAT, voice.MODEL = "text-to-speech", "m2"
        voice.synthesize("See you tomorrow")
        r = captured[-1]
        body = json.loads(r.data)
        assert r.full_url == "https://tts.example/v1/text-to-speech/v1?output_format=mp3"
        assert r.headers["Xi-api-key"] == "key" and body["language_code"] == "en" and body["model_id"] == "m2"
        voice.DAILY_CHARS = voice.used_today() + 3
        try:
            voice.synthesize("这句话太长了超过额度")
            raise AssertionError("over budget accepted")
        except voice.VoiceError:
            pass
    finally:
        voice.urllib.request.build_opener = real
        voice.API_URL, voice.API_KEY, voice.VOICE, voice.FORMAT, voice.MODEL, voice.DAILY_CHARS = saved


# ---------------------------------------------------------------- lunar calendar, yearly and lunar repeats

def test_lunar_calendar():
    from datetime import date
    import lunar
    for solar, want in [("2026-02-17", "春节"), ("2025-10-06", "中秋节"), ("2024-06-10", "端午节"),
                        ("2027-02-05", "除夕"), ("2030-02-03", "春节"), ("2001-01-24", "春节")]:
        assert want in lunar.festivals(date.fromisoformat(solar)), (solar, lunar.describe(date.fromisoformat(solar)))
    assert lunar.to_lunar(date(2025, 7, 25)) == (2025, 6, 1, True)              # 2025 has a leap 6th month
    assert lunar.to_solar(2025, 6, 1, True) == date(2025, 7, 25)
    assert lunar.to_solar(2026, 12, 30) == lunar.to_solar(2026, 12, 29)         # no 30th that month: the 29th
    assert lunar.describe(date(2026, 12, 13)) == "农历冬月初五" and lunar.year_name(2026) == "丙午年（马年）"


def test_yearly_and_lunar_repeats():
    assert tools.normalize_repeat("yearly") == "yearly" and tools.normalize_repeat("Lunar: 8-15") == "lunar:8-15"
    for bad in ("lunar:13-1", "lunar:8-31", "every year"):
        try:
            tools.normalize_repeat(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert tools.repeat_cn("lunar:8-15") == "每年农历八月十五" and tools.repeat_cn("yearly") == "每年"
    t = local(2028, 2, 29, 9)                                                    # leap day: Feb 28, then back to 29
    n1 = tools.next_occurrence(t, "yearly", t, 29)
    n2 = tools.next_occurrence(n1, "yearly", n1, 29)
    assert (L(n1).month, L(n1).day, L(n2).year) == (2, 28, 2030), (L(n1), L(n2))
    t4 = tools.next_occurrence(tools.next_occurrence(n2, "yearly", n2, 29), "yearly", n2 + 400 * 86400, 29)
    assert (L(t4).year, L(t4).day) == (2032, 29), L(t4)
    first = tools.align_first(local(2026, 12, 13, 8), "lunar:1-1")
    assert L(first).date().isoformat() == "2027-02-06" and L(first).hour == 8, L(first)
    nxt = tools.next_occurrence(first, "lunar:1-1", first)
    assert L(nxt).date().isoformat() == "2028-01-26" and L(nxt).hour == 8, L(nxt)
    same_day = tools.align_first(local(2026, 9, 25, 7), "lunar:8-15")           # already the right day: keep it
    assert L(same_day).date().isoformat() == "2026-09-25", L(same_day)
    soon = (datetime.now(TZ) + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M")
    res, err = run_tool("create_reminder", {"time": soon, "content": "妈妈农历生日", "repeat": "lunar:3-5"}, OWNER)
    assert not err and res["reminder"]["repeat"] == "每年农历三月初五", res
    db.set_reminder(res["reminder"]["id"], status="cancelled")


# ---------------------------------------------------------------- ledger, lists, calculator, dates, chat history

LEDGER = tools.Context(chat="小周", chat_key="小周", group=False, person_key="id:zhou_wx", person_name="小周", owner=False)


def test_ledger():
    r, err = run_tool("add_expense", {"amount": 35, "currency": "cny", "category": "餐饮", "note": "午饭", "date": ""}, LEDGER)
    assert not err and r["currency"] == "CNY" and r["thisMonthSpent"] == "35 元" and r["shown"] == "35 元", r
    r, _ = run_tool("add_expense", {"amount": 12.5, "currency": "", "category": "交通", "note": "地铁", "date": ""}, LEDGER)
    assert r["currency"] == "CNY", r                                            # follows the last currency
    run_tool("add_expense", {"amount": 8000, "currency": "", "category": "收入", "note": "工资", "date": ""}, LEDGER)
    old, _ = run_tool("add_expense", {"amount": 99, "currency": "", "category": "购物", "note": "旧账",
                                      "date": (datetime.now(TZ) - timedelta(days=40)).strftime("%Y-%m-%d")}, LEDGER)
    rep, _ = run_tool("expense_report", {"period": "this_month", "category": ""}, LEDGER)
    t = rep["totals"]["CNY"]
    assert t["spent"] == 47.5 and t["income"] == 8000 and t["byCategory"]["餐饮"] == 35 and rep["count"] == 3, rep
    assert run_tool("expense_report", {"period": "2026-13", "category": ""}, LEDGER)[1]       # bad period: error
    d, err = run_tool("delete_expense", {"id": old["id"]}, GUEST)
    assert err, d                                                               # not someone else's
    d, err = run_tool("delete_expense", {"id": old["id"]}, LEDGER)
    assert not err and d["deleted"]["note"] == "旧账", d
    assert run_tool("add_expense", {"amount": -5, "currency": "", "category": "其他", "note": "", "date": ""}, LEDGER)[1]
    import everyday
    other = tools.Context(chat="小吴", chat_key="小吴", group=False, person_key="id:wu_wx", person_name="小吴", owner=False)
    r, _ = run_tool("add_expense", {"amount": 3, "currency": "", "category": "其他", "note": "", "date": ""}, other)
    assert r["currency"] == everyday.default_currency() == "USD" and r["shown"] == "3 美元", r   # America/New_York in tests
    assert everyday.money(1234.5, "AUD") == "1,234.5 澳元" and everyday.money(12, "SEK") == "12 SEK"
    assert "add_expense" in tools.allowed_tools(False, {"memos": True}) and \
        "add_expense" not in tools.allowed_tools(False, {"memos": False})


def test_lists_shared_in_groups():
    g1 = tools.Context(chat="家人群", chat_key="家人群", group=True, person_key="id:a", person_name="阿明", owner=False)
    g2 = tools.Context(chat="家人群", chat_key="家人群", group=True, person_key="id:b", person_name="阿红", owner=False)
    r, _ = run_tool("list_add", {"list": "购物清单", "items": ["牛奶", "鸡蛋", "牛奶"]}, g1)
    assert r["added"] == ["牛奶", "鸡蛋"] and r["shared"], r
    r, _ = run_tool("list_add", {"list": "购物清单", "items": ["鸡蛋", "面包"]}, g2)
    assert r["added"] == ["面包"] and r["alreadyThere"] == ["鸡蛋"], r
    r, _ = run_tool("list_update", {"list": "购物清单", "items": ["鸡蛋们", "香蕉"], "action": "done"}, g2)
    assert r["matched"] == ["鸡蛋"] and r["notFound"] == ["香蕉"], r
    shown, _ = run_tool("list_show", {"list": ""}, g1)
    items = {i["item"]: i for i in shown["lists"]["购物清单"]}
    assert items["鸡蛋"]["done"] and items["牛奶"]["by"] == "阿明", shown
    mine, _ = run_tool("list_show", {"list": ""}, LEDGER)
    assert "购物清单" not in mine["lists"], mine                               # private lists are separate
    c, _ = run_tool("list_clear", {"list": "购物清单", "only_done": True}, g1)
    assert c["removed"] == 1 and c["left"] == 2, c
    r, _ = run_tool("list_update", {"list": "购物清单", "items": ["面包"], "action": "remove"}, g1)
    assert [i["item"] for i in r["items"]] == ["牛奶"], r


def test_calculate():
    import everyday
    ok = {"1,234.5*2": 2469, "15%*200": 30, "2**10": 1024, "(100-20)/3": 26.6666666667, "sqrt(16)+round(2.5)": 6,
          "3×4÷2": 6, "0.1+0.2": 0.3}
    for expr, want in ok.items():
        got = everyday.calculate({"expression": expr})["result"]
        assert abs(got - want) < 1e-9, (expr, got)
    for bad in ("__import__('os')", "a+1", "9**99999", "open('x')", "1/0", "[1,2]", "", "lambda: 1"):
        try:
            everyday.calculate({"expression": bad})
            raise AssertionError(bad)
        except ValueError:
            pass


def test_date_info():
    import everyday
    r = everyday.date_info({"date": "lunar:2026-8-15"})
    assert r["date"] == "2026-09-25" and "中秋节" in r["festivals"] and r["weekday"] == "星期五", r
    r = everyday.date_info({"date": "农历2025-闰6-1"})
    assert r["date"] == "2025-07-25" and "闰六月" in r["lunar"], r
    assert everyday.date_info({"date": "today"})["fromToday"] == "今天"
    assert "天后" in everyday.date_info({"date": "tomorrow"})["fromToday"]


def test_chat_history():
    key = "历史测试群"
    now = time.time()
    store.append(key, {"role": "user", "sender": "阿明", "text": "周六晚上 7 点老地方聚餐", "ts": now - 3600, "chat": key, "group": True})
    store.append(key, {"role": "user", "sender": "阿红", "text": "好的我带水果", "ts": now - 1800, "chat": key, "group": True})
    store.append(key, {"role": "user", "sender": "阿明", "text": "很早以前的话", "ts": now - 30 * 86400, "chat": key, "group": True})
    ctx = tools.Context(chat=key, chat_key=key, group=True, person_key="id:c", person_name="阿强", owner=False)
    r, _ = run_tool("chat_history", {"query": "", "hours": 24}, ctx)
    assert r["count"] == 2 and "聚餐" in r["messages"][0], r
    r, _ = run_tool("chat_history", {"query": "聚餐", "hours": 24}, ctx)
    assert r["count"] == 1, r
    other, _ = run_tool("chat_history", {"query": "聚餐", "hours": 24}, GUEST)
    assert other["count"] == 0, other                                           # only the current chat


def test_same_time_different_reminders():
    t = (datetime.now(TZ) + timedelta(days=3)).strftime("%Y-%m-%d 07:00")
    a, _ = run_tool("create_scheduled_task", {"time": t, "instruction": "查上海天气发给我", "repeat": "daily", "only_if": ""}, OWNER)
    b, _ = run_tool("create_scheduled_task", {"time": t, "instruction": "看看会不会下雨，要下雨才提醒带伞", "repeat": "daily",
                                              "only_if": "今天会下雨"}, OWNER)
    c, _ = run_tool("create_scheduled_task", {"time": t, "instruction": "查上海天气发给我！", "repeat": "daily", "only_if": ""}, OWNER)
    assert not b.get("alreadyExists") and b["reminder"]["id"] != a["reminder"]["id"], b
    assert c.get("alreadyExists"), c                                             # the same one again: not stacked
    for r in (a, b):
        db.set_reminder(r["reminder"]["id"], status="cancelled")


def test_conditional_task():
    soon = (datetime.now(TZ) + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M")
    r, err = run_tool("create_scheduled_task", {"time": soon, "instruction": "查一下京东 iPhone 16 的价格", "repeat": "daily",
                                                "only_if": "低于 5000 元"}, OWNER)
    assert not err, r
    task = db.get_reminder(r["reminder"]["id"])
    assert tools.ONLY_IF in task["content"] and "低于 5000 元" in task["content"], task
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    real = llm.reply
    try:
        llm.reply = lambda *a, **k: (app.SKIP_MARK, {"x": 1})
        SENT.clear()
        b.run_task(task, None)
        assert not SENT, SENT                                                   # condition not met: silence
        llm.reply = lambda *a, **k: ("降到 4899 元了，满足条件", {"x": 1})
        b.run_task(task, None)
        assert SENT and "4899" in SENT[-1][2], SENT
    finally:
        llm.reply = real
        db.set_reminder(task["id"], status="cancelled")


def test_lunar_in_reply_context():
    assert app.lunar_today(datetime(2026, 9, 25, 9, tzinfo=TZ)) == "，农历八月十五，中秋节"


def test_new_tools_declared():
    names = {t["name"] for t in tools.TOOL_DEFS}
    for n in tools.LEDGER_LIST_TOOLS | tools.HELPER_TOOLS:
        assert n in names and n in tools.EVERYDAY, n
    assert tools.HELPER_TOOLS <= tools.allowed_tools(False, {})
    for t in tools.TOOL_DEFS:                                                   # strict schemas: everything required
        assert set(t["input_schema"]["required"]) == set(t["input_schema"]["properties"]), t["name"]
    assert sum(1 for t in tools.TOOL_DEFS if t.get("strict")) <= 20             # the anthropic format's limit


def test_api_keeps_lunar_repeat():
    st, r = api("POST", "/api/reminders", {"chat": "Alice", "isGroup": False, "content": "农历生日",
                                           "time": (datetime.now(TZ) + timedelta(days=1)).strftime("%Y-%m-%d 09:00"),
                                           "repeat": "lunar:3-5", "kind": "remind"})
    assert st == 200 and r["reminder"]["repeatText"] == "每年农历三月初五", r
    rid = r["reminder"]["id"]
    st, r = api("PUT", f"/api/reminders/{rid}", {"content": "妈妈农历生日", "repeat": "lunar:3-5"})
    assert st == 200 and r["reminder"]["repeat"] == "lunar:3-5", r
    st, r = api("POST", "/api/reminders", {"chat": "Alice", "isGroup": False, "content": "结婚纪念日",
                                           "time": (datetime.now(TZ) + timedelta(days=3)).strftime("%Y-%m-%d 09:00"),
                                           "repeat": "yearly", "kind": "remind"})
    assert st == 200 and r["reminder"]["repeatText"] == "每年", r
    api("DELETE", f"/api/reminders/{rid}")
    api("DELETE", f"/api/reminders/{r['reminder']['id']}")


# ---------------------------------------------------------------- runner


def test_voice_reply_sends_links_as_text():
    """A link can't be heard: after a voice reply, the source links follow as a text message."""
    settings.add_owner("owner_wx", "Alice", "Alice")
    real = (llm.reply, voice.enabled, voice.synthesize)
    try:
        voice.enabled = lambda: True
        voice.synthesize = lambda text: b"\xff" * 2000
        llm.reply = lambda *a, **k: ("明天会下雨，记得带伞哦。\nhttps://weather.example/forecast/today", {})
        b = app.Brain()
        b.limiter.wait_time = lambda: 0
        s = deliver(b, ev("Alice", "用语音告诉我明天要不要带伞", wxid="owner_wx"))
        assert [k for k, _, _ in s] == ["voice", "text"] and s[1][2] == "https://weather.example/forecast/today", s
        llm.reply = lambda *a, **k: ("明天不下雨，放心出门吧。", {})
        s = deliver(b, ev("Alice", "发个语音说说明天天气", wxid="owner_wx"))
        assert [k for k, _, _ in s] == ["voice"], s                                   # no link: voice only
    finally:
        llm.reply, voice.enabled, voice.synthesize = real


def test_prompt_asks_for_source_links():
    assert "附上来源网址" in llm.SYSTEM and "不要自己拼网址" in llm.SYSTEM
    assert "另外用文字发过去" in app.VOICE_NOTE

def test_api_memo_knows_its_chat():
    """The app turns a memo into a reminder sent back to the chat it was written in."""
    key = app.chat_key("家庭群(5)")
    store.append(key, {"role": "user", "chat": "家庭群(5)", "group": True, "sender": "小红", "text": "记一下", "ts": time.time()})
    in_group = db.add_memo("id:hong", "小红", key, "周六带孩子打疫苗")
    in_app = db.add_memo("owner", "机主", "app", "车停在 B2")
    st, r = api("GET", "/api/memos")
    by_id = {m["id"]: m for m in r["memos"]}
    assert st == 200 and by_id[in_group]["chat"] == "家庭群" and by_id[in_group]["isGroup"] is True, by_id[in_group]
    assert by_id[in_group]["person"] == "小红" and by_id[in_app]["chat"] == "" and by_id[in_app]["isGroup"] is False, r
    db.delete_memo_any(in_group), db.delete_memo_any(in_app)


def test_web_app_memo_to_reminder():
    js = io.open(os.path.join(os.path.dirname(app.__file__), "web", "app.js"), encoding="utf-8").read()
    assert "设成提醒" in js and "reminderEditor(null," in js
    kt = io.open("/src/android/app/src/main/java/com/wechatbot/app/MemosScreen.kt", encoding="utf-8").read()
    assert "ReminderPreset(m.content, m.chat, m.isGroup, m.person)" in kt

def test_voice_request_phrases():
    for t in ("语音给我说一句话", "发语音跟我说话", "来段语音", "用语音告诉我明天要不要带伞", "说给我听听",
              "语音回我一下", "发条语音", "唱给我听"):
        assert app.VOICE_REQUEST.search(t), t
    for t in ("明天天气怎么样", "我刚才那条语音你听清了吗", "微信语音通话怎么开"):
        assert not app.VOICE_REQUEST.search(t), t

def test_version_everywhere():
    import version
    v = io.open(os.path.join(os.path.dirname(app.__file__), "VERSION"), encoding="utf-8").read().strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", v) and version.VERSION == v, v
    st, r = api("GET", "/api/status")
    assert st == 200 and r["version"] == v, r
    assert v in llm.SYSTEM
    gradle = io.open("/src/android/app/build.gradle.kts", encoding="utf-8").read()
    assert 'findProperty("appVersion")' in gradle and "versionCode = maxOf(1, major * 10000" in gradle



# ---------------------------------------------------------------- bursts, binding forms, renames

def test_reply_order_puts_unanswered_last():
    def u(t, ts):
        return {"role": "user", "text": t, "ts": ts, "sender": "小李"}
    items = [u("在吗", 1), u("问个事", 4), u("今天星期几", 5), {"role": "assistant", "text": "在呀", "ts": 6, "upto": 1}]
    assert [it["text"] for it in app.in_reply_order(items)] == ["在吗", "在呀", "问个事", "今天星期几"]
    items = [u("a", 1), {"role": "assistant", "text": "r", "ts": 2, "upto": 1}, u("b", 3),
             {"role": "assistant", "text": "【提醒】", "ts": 4, "upto": 0}]
    assert [it["text"] for it in app.in_reply_order(items)] == ["a", "r", "【提醒】", "b"]
    old = [u("a", 1), u("b", 3), {"role": "assistant", "text": "legacy", "ts": 4}]
    assert app.in_reply_order(old) == old
    assert app.answered([{"role": "assistant", "to": "k", "upto": 5}], "k", 5)
    assert not app.answered([{"role": "assistant", "to": "k", "upto": 4}], "k", 5)
    assert not app.answered([{"role": "assistant", "to": "other", "upto": 9}], "k", 5)


def drain(brain):
    while brain.due:
        k = next(iter(brain.due))
        brain.reply(k, brain.due.pop(k))
    time.sleep(0.2)


def test_messages_during_reply_get_answered():
    settings.set_reply_to(["*"], ["*"])
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    real = llm.reply
    state = {"first": True}

    def slow(messages, *a, **k):
        if state["first"]:   # while the first reply is being written, two more messages come in
            state["first"] = False
            b.handle(ev("连发", "问你个事", wxid="lf_wx"))
            b.handle(ev("连发", "今天星期几", wxid="lf_wx"))
        return real(messages, *a, **k)
    llm.reply = slow
    SENT.clear()
    try:
        b.handle(ev("连发", "在吗", wxid="lf_wx"))
        drain(b)
    finally:
        llm.reply = real
    assert len(SENT) == 2, SENT
    assert "在吗" in SENT[0][2] and "星期几" not in SENT[0][2], SENT
    assert "问你个事" in SENT[1][2] and "今天星期几" in SENT[1][2], SENT
    # A turn queued while its messages were already being answered sends nothing more.
    SENT.clear()
    b.handle(ev("连发2", "第一句", wxid="lf2_wx"))
    b.handle(ev("连发2", "第二句", wxid="lf2_wx"))
    d = b.due.pop("连发2")
    b.reply("连发2", d)
    b.reply("连发2", dict(d))
    assert len(SENT) == 1, SENT


def test_group_two_people_at_once():
    settings.set_reply_to(["*"], ["*"])
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    s = deliver(b, ev("双人群", "@机器人 一年几个月", group=True, sender="小明", wxid="m_wx", at=True),
                ev("双人群", "@机器人 一周几天", group=True, sender="小红", wxid="h_wx", at=True))
    texts = [x[2] for x in s]
    assert len(texts) == 2 and any(t.startswith("@小明 ") for t in texts) and any(t.startswith("@小红 ") for t in texts), texts


def test_bind_forms():
    full = str.maketrans("0123456789", "０１２３４５６７８９")
    for form in ("绑定：{c}", "绑定 {a} {b}", "绑定{c}。", "绑定 {f}", "{c}", "绑定码 {c}", " 绑定  {c} ！"):
        code = settings.new_bind_code()["code"]
        text = form.format(c=code, a=code[:3], b=code[3:], f=code.translate(full))
        msg = settings.try_bind(text, "form_wx", "F", "F")
        assert msg and "成功" in msg, (text, msg)
        settings.remove_owner("form_wx")
    settings.new_bind_code()
    for text in ("绑定 12345", "绑定 1234567", "我的号码是 123456", "绑定 abcdef", "你好"):
        assert settings.try_bind(text, "form_wx", "F", "F") is None, text
    assert settings.says_bind("绑定：１２３４５６") and not settings.says_bind("123456")
    code = settings.new_bind_code()["code"]
    msg = settings.try_bind(f"绑定 {(int(code) + 1) % 1000000:06d}", "x", "x", "x")
    assert "还能试 4 次" in msg and "过期" not in msg, msg
    api("DELETE", "/api/owners/bind")


def test_bind_messages_end_to_end():
    settings.set_reply_to(["*"], ["*"])
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    api("DELETE", "/api/owners/bind")
    s = deliver(b, ev("晚到的人", "绑定 123456", wxid="late_wx"))
    assert s and s[0][2] == settings.NO_BINDING, s                # not "I have no such feature" from the model
    s = deliver(b, ev("晚到的人", "123456", wxid="late_wx"))
    assert s and s[0][2] != settings.NO_BINDING, s                # a bare number is just a message
    code = settings.new_bind_code()["code"]
    s = deliver(b, ev("全角", "绑定 " + code.translate(str.maketrans("0123456789", "０１２３４５６７８９")), wxid="fw_wx"))
    assert s and "成功" in s[0][2] and settings.is_owner_id("fw_wx"), s   # used to raise TypeError
    settings.remove_owner("fw_wx")
    code = settings.new_bind_code()["code"]
    s = deliver(b, ev("手滑", "绑定 2222223", wxid="typo_wx"))                    # 7 digits: a typo
    assert s and s[0][2] == settings.BIND_FORMAT, s
    assert "tries" not in settings.db.get_setting("bind", {})                     # doesn't use up a try
    assert "没有绑定功能" in llm.SYSTEM or "不要说你没有绑定功能" in llm.SYSTEM
    api("DELETE", "/api/owners/bind")


def test_reminder_failure_tells_owner():
    settings.add_owner("owner_wx", "Alice", "Alice")
    b = app.Brain()
    rid = db.add_reminder("已删好友", app.chat_key("已删好友"), False, "app", "已删好友", "交水费", time.time() - 1, "")
    real = app.bridge_send
    app.bridge_send = lambda chat, text: {"ok": False, "error": "no search result"} if chat == "已删好友" else real(chat, text)
    SENT.clear()
    try:
        for _ in range(5):
            db.set_reminder(rid, due_ts=time.time() - 1)
            b.fire_reminder(db.get_reminder(rid))
    finally:
        app.bridge_send = real
    assert db.get_reminder(rid)["status"] == "failed"
    notes = [x for x in SENT if "交水费" in x[2]]
    assert notes and all(x[1] != "已删好友" for x in notes) and any(x[1] == "Alice" for x in notes), SENT


def test_renamed_friend_keeps_history():
    settings.set_reply_to(["老王"], ["*"])
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    deliver(b, ev("老王", "我对花生过敏", wxid="wang_wx"))
    rid = db.add_reminder("老王", "老王", False, "id:wang_wx", "老王", "吃药", time.time() + 3600, "")
    s = deliver(b, ev("王叔叔", "我对什么过敏来着", wxid="wang_wx"))      # the owner changed his remark
    assert s and s[0][1] == "王叔叔", s                                # still in the reply list
    texts = [it.get("text") for it in store.recent("王叔叔", 20)]
    assert "我对花生过敏" in texts and "我对什么过敏来着" in texts, texts
    old = next(it for it in store.recent("王叔叔", 20) if it.get("text") == "我对花生过敏")
    assert old["sender"] == "王叔叔" and old["chat"] == "王叔叔", old      # same person, current name
    assert all(it.get("to") in (None, "", "王叔叔") for it in store.recent("王叔叔", 20) if it["role"] == "assistant")
    assert not store.recent("老王", 5)
    r = db.get_reminder(rid)
    assert (r["chat"], r["chat_key"], r["person_name"]) == ("王叔叔", "王叔叔", "王叔叔"), r
    rt = settings.reply_to()["private"]
    assert "王叔叔" in rt and "老王" not in rt, rt
    deliver(b, ev("老王", "我是另一个老王", wxid="other_wx"))            # someone new under the old name
    assert "我对花生过敏" not in [it.get("text") for it in store.recent("老王", 20)]
    assert "我是另一个老王" not in [it.get("text") for it in store.recent("王叔叔", 20)]
    settings.set_reply_to(["*"], ["*"])



def test_notices_go_to_the_admin_only():
    settings.add_owner("owner_wx", "Alice", "Alice")
    settings.add_owner("bob_wx", "Bob", "Bob")
    b = app.Brain()

    def failed_reminder(chat):
        rid = db.add_reminder(chat, app.chat_key(chat), False, "app", chat, "交电费", time.time() - 1, "")
        real = app.bridge_send
        app.bridge_send = lambda c, text: {"ok": False, "error": "no search result"} if c == chat else real(c, text)
        SENT.clear()
        try:
            for _ in range(5):
                db.set_reminder(rid, due_ts=time.time() - 1)
                b.fire_reminder(db.get_reminder(rid))
        finally:
            app.bridge_send = real
        return [x[1] for x in SENT if "交电费" in x[2]]

    try:
        assert settings.admin()["wxid"] == "owner_wx"                      # nobody picked: the first owner
        assert failed_reminder("删了我的人") == ["Alice"]                   # one notice, not one per owner
        st, r = api("POST", "/api/owners/admin", {"wxid": "bob_wx"})
        assert st == 200 and [o["wxid"] for o in r["owners"] if o["admin"]] == ["bob_wx"], r
        assert api("POST", "/api/owners/admin", {"wxid": "nobody_wx"})[0] == 404
        assert failed_reminder("删了我的人") == ["Bob"]
        assert failed_reminder("Bob") == [settings.OWNER_CHAT]             # the admin's own chat failed
        settings.add_owner("carol_wx", "Carol")                           # added by hand: no chat yet
        settings.set_admin("carol_wx")
        assert failed_reminder("删了我的人") == [settings.OWNER_CHAT]
        st, s = api("GET", "/api/settings")
        assert [o["admin"] for o in s["owners"] if o["wxid"] == "carol_wx"] == [True], s
        settings.remove_owner("carol_wx")                                  # admin removed: back to the first
        assert settings.admin()["wxid"] == "owner_wx" and not settings.db.get_setting("admin", "")
    finally:
        settings.remove_owner("bob_wx")
        settings.remove_owner("carol_wx")
        settings.db.set_setting("admin", "")


def test_owner_chat_filled_in_when_they_write():
    settings.set_reply_to(["*"], ["*"])
    settings.add_owner("hand_wx", "小周")                                  # added by hand in the app
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    try:
        assert not next(o for o in settings.owners() if o["wxid"] == "hand_wx")["chat"]
        deliver(b, ev("周周", "在吗", wxid="hand_wx"))
        assert next(o for o in settings.owners() if o["wxid"] == "hand_wx")["chat"] == "周周"
        deliver(b, ev("测试群", "@机器人 在吗", group=True, sender="周周", wxid="hand_wx", at=True))
        assert next(o for o in settings.owners() if o["wxid"] == "hand_wx")["chat"] == "周周"   # not a group
    finally:
        settings.remove_owner("hand_wx")


def test_no_binding_hint_once():
    settings.set_reply_to(["*"], ["*"])
    api("DELETE", "/api/owners/bind")
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    s = deliver(b, ev("旧消息", "绑定 111111", wxid="old_wx"), ev("旧消息", "绑定 222222", wxid="old_wx"),
                ev("旧消息", "绑定 333333", wxid="old_wx"))
    assert [x[2] for x in s].count(settings.NO_BINDING) == 1, s
    s = deliver(b, ev("另一个人", "绑定 111111", wxid="other_wx"))
    assert s and s[0][2] == settings.NO_BINDING, s                     # per chat


def test_catchup_answered_elsewhere_is_context_only():
    settings.add_owner("owner_wx", "Alice", "Alice")
    settings.set_reply_to(["*"], ["*"])
    api("DELETE", "/api/owners/bind")
    b = app.Brain()
    b.limiter.wait_time = lambda: 0
    old = ev("补读", "明天几点开会", wxid="cu_wx")
    old.update(catchup=True, answered=True)
    s = deliver(b, old, {**ev("补读", "九点", out=True), "catchup": True})
    assert not s, s                                                   # someone answered it meanwhile
    assert "明天几点开会" in [it.get("text") for it in store.recent("补读", 10)]   # still kept as context
    new = ev("补读", "那后天呢", wxid="cu_wx")
    new["catchup"] = True
    s = deliver(b, new)
    assert s and s[0][1] == "补读", s                                   # nobody answered this one
    unknown = ev("Alice", "绑定 123456")                                # off-screen avatar: no 微信号
    unknown["catchup"] = True
    s = deliver(b, unknown, {**ev("Alice", "你帮我看看天气"), "catchup": True})
    assert not s, s                                                   # could be the owner: don't guess
    s = deliver(b, ev("Alice", "今天天气怎么样", wxid="owner_wx"))
    assert s and s[0][1] == "Alice", s

if __name__ == "__main__":
    names = [n for n in sorted(globals()) if n.startswith("test_")]
    only = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else None
    failed = []
    for n in names:
        if only and n not in only:
            continue
        try:
            globals()[n]()
            print(f"PASS {n}", flush=True)
        except Exception:
            failed.append(n)
            print(f"FAIL {n}\n" + "".join("     " + l for l in traceback.format_exc().splitlines(True)[-6:]), flush=True)
    total = len(names) if not only else len(only)
    print(f"\n=== {total - len(failed)}/{total} passed" + (f"; failed: {', '.join(failed)}" if failed else ""))
    sys.exit(1 if failed else 0)

