"""What is on the WeChat 4.1.x (Linux) screen, read through AT-SPI.

Shared by send.py and receive.py. Layout facts (verified on 4.1.13.29):

* main window: frame '微信'; left nav tool bar '导航'; search box text '搜索'
* conversation list: list '会话' -> list item "<title>\\n<last preview>\\n<time>\\n<extra>"
* chat header: first label above the message list ("家人群(3)" for groups)
* composer: editable text, named after the chat (+ a voice hint the first time)
* message list: list '消息' -> list item whose name is the message text, or a
  centred time stamp ("14:23"). No sender / direction metadata: see receive.py.
* profile card (click an avatar): a top-level filler with the name as a push
  button and "微信号：" / value label pairs.
* login screens: push button '二维码' + label '扫码登录', or push button '登录'
  + label '当前登录用户…', then label '需在手机上完成登录'.
* lock: label 'Linux 微信已被锁定' + push button '解锁以继续使用'.
"""

from __future__ import annotations

import re
import time

import wxlinux as wx

EDITABLE_ROLES = {"entry", "text", "document text", "paragraph", "editbar"}
SEARCH_NAMES = {"搜索", "search", "搜一搜"}
SEND_NAMES = {"发送", "send", "发送(s)"}
FILEHELPER = {"文件传输助手", "file transfer", "filehelper"}
# Group titles carry a member count: "家人群(3)" / "家人群 (3)" / "家人群（3）".
MEMBER_COUNT = re.compile(r"\s*[(（]\d+[)）]\s*$")


def norm(s: str) -> str:
    return " ".join((s or "").split()).strip().lower()


def chat_key(s: str) -> str:
    """Normalised chat title: first line, member count stripped."""
    first = (s or "").strip().split("\n")[0]
    return norm(MEMBER_COUNT.sub("", first))


def same_chat(a: str, b: str) -> bool:
    a, b = chat_key(a), chat_key(b)
    return bool(a) and (a == b or (a in FILEHELPER and b in FILEHELPER))


def is_group_title(title: str) -> bool:
    return bool(MEMBER_COUNT.search((title or "").strip().split("\n")[0]))


UNREAD_RE = re.compile(r"^\[(\d+)条\]$")
# Markers between the unread count and the preview. Not "[图片]" etc.: those are previews.
TAG_RE = re.compile(r"^\[(有人@我|@所有人|草稿|有人提到我|[^\]]*提到了你)\]$")
ROW_TIME_RE = re.compile(
    r"^(\d{1,2}:\d{2}|昨天|前天|星期[一二三四五六日天]|周[一二三四五六日天]|"
    r"\d{1,2}月\d{1,2}日|\d{2,4}[/-]\d{1,2}([/-]\d{1,2})?|\d{4}年\d{1,2}月\d{1,2}日)$")


class Session:
    """One row of the conversation list.

    The row name is newline-separated (4.1.13.29):
        "张三\\n[2条]\\n[图片]\\n14:51"
        "家人群\\n[6条]\\n[有人@我]\\n张三: [动画表情]\\n14:51"
        "文件传输助手\\n回归测试\\n14:44\\n"
    i.e. title, optional unread "[N条]", optional tags such as "[有人@我]",
    preview (several lines when the last message has line breaks), time (last).
    """

    def __init__(self, node: wx.Node) -> None:
        self.node = node
        parts = node.name.split("\n")
        self.title = parts[0].strip()
        rest = [p.strip() for p in parts[1:]]
        while rest and not rest[-1]:
            rest.pop()
        self.unread = 0
        if rest and UNREAD_RE.match(rest[0]):
            self.unread = int(UNREAD_RE.match(rest[0]).group(1))
            rest = rest[1:]
        self.tags = []
        while rest and TAG_RE.match(rest[0]):
            self.tags.append(rest.pop(0))
        self.time = rest.pop() if rest and ROW_TIME_RE.match(rest[-1]) else ""
        self.preview = "\n".join(rest).strip()

    @property
    def key(self) -> str:
        return chat_key(self.title)

    @property
    def mentioned(self) -> bool:
        return "[有人@我]" in self.tags

    @property
    def state(self) -> tuple[str, str, str, str]:
        return self.preview, self.time, str(self.unread), "|".join(self.tags)

    def as_dict(self) -> dict:
        return {"title": self.title, "preview": self.preview, "time": self.time,
                "unread": self.unread, "tags": self.tags}


class View:
    """A snapshot of the visible WeChat UI."""

    def __init__(self) -> None:
        self.app = wx.find_app()
        self.nodes = list(wx.walk(self.app, visible_only=True))
        self.tops = [n for n in self.nodes if n.depth == 1]
        frames = [n for n in self.tops if n.role in ("frame", "window") and n.w > 300]
        self.frame = max(frames, key=lambda n: n.w * n.h) if frames else None

    # ---------------------------------------------------------- overall state

    def has(self, role: str, name: str) -> bool:
        return any(n.role == role and n.name == name for n in self.nodes)

    def state(self) -> str:
        """main | login-qr | login-confirm | login-wait-phone | locked | none."""
        names = {n.name for n in self.nodes if n.role == "label"}
        if "Linux 微信已被锁定" in names or self.has("push button", "解锁以继续使用"):
            return "locked"
        if self.has("push button", "二维码") or "扫码登录" in names:
            return "login-qr"
        if "需在手机上完成登录" in names:
            return "login-wait-phone"
        if self.has("push button", "登录") and any(s.startswith("当前登录用户") for s in names):
            return "login-confirm"
        if self.nav_bar() is not None:
            return "main"
        return "none"

    def nav_bar(self) -> wx.Node | None:
        for n in self.nodes:
            if n.role == "tool bar" and n.name == "导航":
                return n
        return None

    def show_chats_tab(self) -> None:
        """Switch the left column back to the conversation list (e.g. from 通讯录)."""
        if self.session_list() is not None:
            return
        for n in self.nodes:
            if n.role == "push button" and n.name == "微信" and self.nav_bar() and n.x < self.nav_bar().x + 70:
                wx.click(*n.center, pause=0.6)
                return
        raise wx.WxError("conversation list not visible and no 微信 nav button found")

    def require_main(self) -> None:
        st = self.state()
        if st != "main":
            raise wx.WxError(f"WeChat is not on its main window (state: {st})")

    def popups(self) -> list[wx.Node]:
        """Top-level windows other than the main frame (profile cards, menus...)."""
        return [n for n in self.tops if self.frame is None or n.acc != self.frame.acc]

    # ---------------------------------------------------------- left column

    def session_list(self) -> wx.Node | None:
        for n in self.nodes:
            if n.role == "list" and n.name == "会话" and n.w > 0:
                return n
        return None

    def sessions(self) -> list[Session]:
        lst = self.session_list()
        if lst is None:
            return []
        out = []
        for i in range(lst.acc.get_child_count()):
            c = lst.acc.get_child_at_index(i)
            if c is None:
                continue
            node = wx.make_node(c, lst.depth + 1)
            if node.role == "list item" and node.h > 0:
                out.append(Session(node))
        return out

    def session_items(self, chat: str) -> list[wx.Node]:
        return [s.node for s in self.sessions() if same_chat(s.title, chat)]

    def editables(self) -> list[wx.Node]:
        return [n for n in self.nodes if n.role in EDITABLE_ROLES and n.w > 0]

    def search_box(self) -> wx.Node | None:
        boxes = [n for n in self.editables() if norm(n.name) in SEARCH_NAMES]
        return boxes[0] if boxes else None

    # ---------------------------------------------------------- chat pane

    def composer(self) -> wx.Node | None:
        """The chat input box: an editable that is not the search box, lowest on screen."""
        eds = [n for n in self.editables() if norm(n.name) not in SEARCH_NAMES]
        return max(eds, key=lambda n: n.y) if eds else None

    def message_list(self) -> wx.Node | None:
        for n in self.nodes:
            if n.role == "list" and n.name == "消息" and n.w > 0:
                return n
        # Fallback: the biggest list right above the composer.
        ed = self.composer()
        if ed is None:
            return None
        best = None
        for n in self.nodes:
            if n.role != "list" or n.y + n.h > ed.y + 4:
                continue
            overlap = min(n.x + n.w, ed.x + ed.w) - max(n.x, ed.x)
            if overlap < min(n.w, ed.w) // 2:
                continue
            if best is None or n.w * n.h > best.w * best.h:
                best = n
        return best

    def current_chat(self) -> str:
        """Title label at the top of the chat pane (above the message list)."""
        lst = self.message_list()
        ed = self.composer()
        if lst is None and ed is None:
            return ""
        left = (lst or ed).x
        bottom = lst.y if lst is not None else ed.y
        top = self.frame.y if self.frame is not None else 0
        labels = [n for n in self.nodes
                  if n.role == "label" and n.name.strip() and n.w > 0
                  and n.x >= left and top <= n.y < bottom]
        if labels:
            return min(labels, key=lambda n: (n.y, n.x)).name.strip()
        return ed.name.strip() if ed is not None else ""

    def send_button(self) -> wx.Node | None:
        btns = [n for n in self.nodes if n.role == "push button" and norm(n.name) in SEND_NAMES]
        return max(btns, key=lambda n: n.y) if btns else None

    def message_items(self) -> list[wx.Node]:
        lst = self.message_list()
        if lst is None:
            return []
        out = []
        for i in range(lst.acc.get_child_count()):
            c = lst.acc.get_child_at_index(i)
            if c is None:
                continue
            node = wx.make_node(c, lst.depth + 1)
            if node.role == "list item":
                out.append(node)
        return out

    def messages(self) -> list[str]:
        return [n.name.strip() for n in self.message_items() if n.name.strip()]


def open_chat(chat: str, log=lambda m: None) -> View:
    """Bring `chat` into the chat pane. Caller should hold wx.ui_lock()."""
    v = View()
    v.require_main()
    if same_chat(v.current_chat(), chat):
        return v
    if v.session_list() is None:
        v.show_chats_tab()
        v = View()
    hits = v.session_items(chat)
    if hits:
        log(f"clicking conversation list item: {hits[0]}")
        wx.click(*hits[0].center, pause=0.8)
    else:
        box = v.search_box()
        if box is None:
            raise wx.WxError("chat not in the visible list and no search box found")
        log(f"searching via {box}")
        wx.click(*box.center)
        wx.key("ctrl+a")
        wx.paste_text(chat)
        time.sleep(1.5)
        v = View()
        # Search results replace the left column; ignore anything in the chat pane.
        pane = v.message_list() or v.composer()
        right_limit = pane.x if pane is not None else 10 ** 6
        results = [n for n in v.nodes if n.role == "list item" and same_chat(n.name, chat)
                   and n.x + n.w <= right_limit + 4]
        if results:
            log(f"clicking search result: {results[0]}")
            wx.click(*results[0].center, pause=0.8)
        else:
            wx.key("Escape")
            raise wx.WxError(f"no search result for {chat!r}")
    v = View()
    if not same_chat(v.current_chat(), chat):
        raise wx.WxError(f"could not open chat {chat!r}; current chat is {v.current_chat()!r}")
    return v
