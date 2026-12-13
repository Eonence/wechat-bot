"""Read every friend (and saved group) from WeChat's 通讯录 tab.

    python3 /opt/bot/contacts.py          # prints JSON

Structure (4.1.13.29): list '通讯录' -> list items, in order:
    ''            通讯录管理 button (h 52)
    '联系人5'      section header with a count (h 36); also '群聊N', '公众号N', ...
    ''            letter header P / R / W ... (h 36)
    '张三'         a contact (h 54)
Only rendered rows exist (like the message list), so we scroll page by page.
Run it inside wx.ui_lock() (bridge.py runs it as a job); it returns to the chat tab.
"""

from __future__ import annotations

import json
import re
import sys
import time

sys.path.insert(0, "/opt/bot")
import wxlinux as wx  # noqa: E402
from wxview import View  # noqa: E402

SECTION_RE = re.compile(r"^(联系人|群聊|公众号|服务号|企业微信联系人|企业微信|标签|新的朋友)\s*(\d*)$")
KEEP_SECTIONS = {"联系人": "contact", "群聊": "group", "企业微信联系人": "contact"}
ROW_MIN_H = 46


def _nav(v: View, name: str) -> None:
    btn = [n for n in v.nodes if n.role == "push button" and n.name == name and n.x < 360]
    if not btn:
        raise wx.WxError(f"no {name} button in the navigation bar")
    wx.click(*btn[0].center, pause=1.2)


def _contact_list(v: View):
    for n in v.nodes:
        if n.role == "list" and n.name == "通讯录" and n.w > 0:
            return n
    return None


def _rows(lst) -> list[tuple[str, int, int, list[str]]]:
    out = []
    for i in range(lst.acc.get_child_count()):
        c = lst.acc.get_child_at_index(i)
        if c is None:
            continue
        n = wx.make_node(c)
        if n.role == "list item":
            out.append((n.name.strip(), n.y, n.h, n.states()))
    return out


def _wheel(lst, button: str, notches: int, delay_ms: int = 200) -> None:
    wx._run("xdotool", "mousemove", str(lst.x + lst.w // 2), str(lst.y + lst.h // 2))
    time.sleep(0.1)
    wx._run("xdotool", "click", "--repeat", str(notches), "--delay", str(delay_ms), button,
            timeout=10 + notches * delay_ms / 1000)
    time.sleep(0.5)


def read_contacts(log=lambda m: None, max_pages: int = 200) -> dict:
    v = View()
    v.require_main()
    _nav(v, "通讯录")
    try:
        v = View()
        lst = _contact_list(v)
        if lst is None:
            raise wx.WxError("contact list not found")
        _wheel(lst, "4", 60, delay_ms=20)          # to the top
        contacts: dict[str, str] = {}               # name -> kind
        section = "contact"
        last_page = None
        for _ in range(max_pages):
            rows = _rows(lst)
            for name, _y, h, states in rows:
                m = SECTION_RE.match(name)
                if m:
                    section = KEEP_SECTIONS.get(m.group(1), "skip")
                    if section == "group" and "expanded" not in states and "collapsed" in states:
                        # a collapsed 群聊 section: open it so its rows are rendered
                        hit = [n for n in View().nodes if n.role == "list item" and n.name.strip() == name]
                        if hit:
                            wx.click(*hit[0].center, pause=0.8)
                    continue
                if name and h >= ROW_MIN_H and section != "skip":
                    contacts.setdefault(name, section)
            page = [(r[0], r[1]) for r in rows]
            if page == last_page:
                break                                # did not move: the end of the list
            last_page = page
            _wheel(lst, "5", max(1, int(lst.h * 0.6) // 46))
        friends = sorted(n for n, k in contacts.items() if k == "contact")
        groups = sorted(n for n, k in contacts.items() if k == "group")
        log(f"contacts: {len(friends)} friends, {len(groups)} saved groups")
        return {"ok": True, "friends": friends, "groups": groups}
    finally:
        try:
            View().show_chats_tab()                  # back to the conversation list
        except wx.WxError:
            pass


if __name__ == "__main__":
    with wx.ui_lock():
        print(json.dumps(read_contacts(lambda m: print(m, file=sys.stderr)), ensure_ascii=False))
