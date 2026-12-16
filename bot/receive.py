"""Read messages from the WeChat UI and watch for new ones.

    python3 /opt/bot/receive.py sessions                    # conversation list
    python3 /opt/bot/receive.py read [--chat X] [--senders]  # messages of one chat
    python3 /opt/bot/receive.py whoami                      # own nickname / WeChat ID
    python3 /opt/bot/receive.py watch [--interval 1]        # JSON line per new message

How it works (read-only, apart from clicks that open a chat, a profile card or
a context menu):

* new activity: poll the conversation list; a row whose preview / unread
  count changed has news.
* message text: the AT-SPI message list. It only holds rendered rows, so a
  burst taller than the window is collected by scrolling up page by page.
* direction: AT-SPI has no sender metadata, so we look at the screen pixels:
  an avatar on the left = incoming, on the right = sent by this account
  (from the bot or from the phone), none = time stamp / system notice.
* group sender: click the avatar once, read the profile card, press Esc.
  Cached by an avatar pixel signature. Never double-click an avatar: in a
  group that "pats" (拍一拍) the member.
* media: picture -> right-click 复制 (PNG on the clipboard); file -> 复制
  (local path on the clipboard); voice -> right-click 语音转文字 (WeChat's own
  speech recognition, the text is appended to the row name); sticker -> crop
  it from the screen.

Row names verified on 4.1.13.29:
    text      "你好", "@机器人\\u2005你好"
    picture   "图片"                      (bubble >= 100 px tall)
    voice     '语音3"秒未播放'  -> after 语音转文字: '语音3"秒12345。'
    file      "文件\\n<file name>\\n44.4K"
    sticker   "动画表情"
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass

sys.path.insert(0, "/opt/bot")
import wxlinux as wx  # noqa: E402
from wxview import Session, View, chat_key, is_group_title, open_chat  # noqa: E402

STATE_DIR = os.environ.get("WX_STATE_DIR", os.path.expanduser("~/.bot-state"))
STATE_FILE = os.path.join(STATE_DIR, "receive.json")
MEDIA_DIR = os.path.join(STATE_DIR, "media")

# Rows that are not chats.
NOT_CHATS = {"公众号", "服务号", "订阅号消息", "折叠的群聊", "折叠置顶聊天"}

TIME_RE = re.compile(
    r"^((昨天|前天|星期[一二三四五六日天]|周[一二三四五六日天]|"
    r"\d{4}年\d{1,2}月\d{1,2}日|\d{1,2}月\d{1,2}日|\d{4}/\d{1,2}/\d{1,2})\s*)?"
    r"((上午|下午|晚上|凌晨|中午|早上)\s*)?\d{1,2}:\d{2}$")
VOICE_RE = re.compile(r'^语音(\d+)"秒(未播放)?(.*)$', re.S)
# While WeChat downloads a file the row reads "文件\n进度: 23%" (no file name yet).
DOWNLOADING_RE = re.compile(r"^文件\n\s*(进度|下载中|正在下载)")
DOWNLOAD_WAIT = 60  # seconds to wait for visible downloads before reading a chat

# Geometry of the chat pane, relative to the message list (4.1.13 at 96 dpi).
AVATAR = 36
AVATAR_MARGIN = 16      # list edge -> avatar
AVATAR_TOP = 8          # row top -> avatar top
NAME_H = 23             # sender-name line above incoming bubbles in groups
BUBBLE_INSET = AVATAR_MARGIN + AVATAR + 12 + 24  # list edge -> a point inside the bubble
INK_DIFF = 24           # per-channel difference from the background that counts as "ink"
INK_YES, INK_NO = 0.25, 0.10
WHEEL_STEP_PX = 46      # one (unaccelerated) mouse-wheel notch, upper bound
MEDIA_MIN_H = 100       # picture / sticker rows are taller than any one-line text row
MAX_EMIT_PER_CHAT = 30
UNKNOWN_Y = -10 ** 6    # row is not rendered (above the screen)


# ---------------------------------------------------------------- one chat

@dataclass
class Msg:
    kind: str            # msg | time | system
    direction: str       # in | out | ? (avatar off-screen) | "" (time/system)
    text: str            # the row name as AT-SPI gives it
    y: int = 0
    h: int = 0
    sig: str = ""        # avatar pixel signature (in-messages only)
    sender: str = ""
    sender_id: str = ""
    avatar_xy: tuple[int, int] | None = None
    acc: object = None   # the AT-SPI row; it survives scrolling while rendered

    @property
    def key(self) -> str:
        return msg_key(self.text)


def msg_key(text: str) -> str:
    """Identity of a row for diffing. Some rows change their name later:
    voice '语音3"秒未播放' -> '语音3"秒12345。' (played / transcribed), and file
    '文件\\n<name>\\n44.4K\\n未下载' -> '文件\\n<name>\\n44.4K' (downloaded). Keep only the
    parts that do not change."""
    m = VOICE_RE.match(text)
    if m:
        return f'语音{m.group(1)}"秒'
    if DOWNLOADING_RE.match(text):
        return "文件\n（下载中）"
    if text.startswith("文件\n"):
        return "\n".join(text.split("\n")[:2])
    return text


def parse_content(text: str, h: int) -> dict:
    """Message type and details from the row name and height."""
    m = VOICE_RE.match(text)
    if m:
        return {"type": "voice", "seconds": int(m.group(1)), "transcript": m.group(3).strip()}
    if DOWNLOADING_RE.match(text):
        return {"type": "file", "fileName": "", "fileSize": "", "downloaded": False}
    if text.startswith("文件\n"):
        parts = text.split("\n")
        return {"type": "file", "fileName": parts[1] if len(parts) > 1 else "",
                "fileSize": parts[2] if len(parts) > 2 else "",
                "downloaded": "未下载" not in parts[3:]}
    if text in ("动画表情", "表情") and h >= MEDIA_MIN_H:
        return {"type": "sticker"}
    if text == "图片" and h >= MEDIA_MIN_H:
        return {"type": "image"}
    if text == "视频" and h >= MEDIA_MIN_H:  # not verified yet
        return {"type": "video"}
    return {"type": "text"}


def preview_forms(text: str) -> list[str]:
    """How a message may look in the conversation-list preview."""
    m = VOICE_RE.match(text)
    if m:
        return ["[语音]"]
    if text.startswith("文件\n"):
        name = text.split("\n")[1] if "\n" in text else ""
        return [f"[文件]{name}", f"[文件] {name}", "[文件]"]
    if text in ("动画表情", "表情"):
        return ["[动画表情]", "[表情]"]
    return [text, f"[{text}]"]


def _ink(px: wx.Pixels, x0: int, x1: int, y0: int, y1: int, bg_x: int) -> float:
    ink = total = 0
    for y in range(y0, y1):
        bg = px.rgb(bg_x, y)
        for x in range(x0, x1, 2):
            c = px.rgb(x, y)
            total += 1
            if abs(c[0] - bg[0]) > INK_DIFF or abs(c[1] - bg[1]) > INK_DIFF or abs(c[2] - bg[2]) > INK_DIFF:
                ink += 1
    return ink / total if total else 0.0


def _signature(px: wx.Pixels, x0: int, y0: int) -> str:
    """6x6 grid of averaged, quantised colours of a 36x36 avatar."""
    cell = AVATAR // 6
    out = []
    for gy in range(6):
        for gx in range(6):
            r = g = b = 0
            for y in range(y0 + gy * cell, y0 + (gy + 1) * cell):
                for x in range(x0 + gx * cell, x0 + (gx + 1) * cell):
                    cr, cg, cb = px.rgb(x, y)
                    r += cr
                    g += cg
                    b += cb
            n = cell * cell
            out.append(f"{(r // n) >> 4:x}{(g // n) >> 4:x}{(b // n) >> 4:x}")
    return "".join(out)


def read_messages(v: View) -> list[Msg]:
    """Visible rows of the open chat, classified by avatar position."""
    lst = v.message_list()
    if lst is None:
        return []
    items = v.message_items()
    if not items:
        return []
    px = wx.grab(lst.x, lst.y, lst.w, lst.h)
    left, right = lst.x, lst.x + lst.w
    lx0, rx0 = left + AVATAR_MARGIN, right - AVATAR_MARGIN - AVATAR - 6
    out = []
    for it in items:
        text = it.name.strip()
        if not text and it.h <= 0:
            continue
        ay0 = it.y + AVATAR_TOP
        ay1 = ay0 + AVATAR
        visible = ay0 >= lst.y and ay1 <= lst.y + lst.h
        y0, y1 = max(ay0, lst.y), min(ay1, lst.y + lst.h)
        if y1 - y0 < 6:
            li = ri = 0.0
        else:
            li = _ink(px, lx0, lx0 + AVATAR, y0, y1, left + 4)
            ri = _ink(px, rx0, rx0 + AVATAR, y0, y1, left + 4)
        m = Msg(kind="msg", direction="?", text=text, y=it.y, h=it.h, acc=it.acc)
        if li >= INK_YES and ri < INK_NO:
            m.direction = "in"
            if visible:
                m.sig = _signature(px, lx0, ay0)
                m.avatar_xy = (lx0 + AVATAR // 2, ay0 + AVATAR // 2)
        elif ri >= INK_YES and li < INK_NO:
            m.direction = "out"
        elif TIME_RE.match(text):
            m.kind, m.direction = "time", ""
        elif visible:
            m.kind, m.direction = "system", ""
        out.append(m)
    return out


def _same_row(a, b) -> bool:
    """Same AT-SPI row object (libatspi hands out one object per row)."""
    if a is None or b is None:
        return False
    if a == b:
        return True
    try:
        return a.get_index_in_parent() == b.get_index_in_parent() and a.get_name() == b.get_name()
    except Exception:
        return False


def _keys(msgs: list[Msg]) -> list[str]:
    return [m.key for m in msgs if m.kind == "msg"]


def new_start(old: list[str], new: list[str]) -> int | None:
    """Index in `new` where unseen messages begin, or None if `old` does not overlap.

    Longest suffix of `old` found in `new` wins; for equal length the earliest
    match, so a repeated "ok" right after an old "ok" still counts as new.
    """
    for k in range(min(len(old), len(new)), 0, -1):
        tail = old[-k:]
        for end in range(k - 1, len(new)):
            if new[end - k + 1:end + 1] == tail:
                return end + 1
    return None


def find_new_start(old: list[str], new: list[str], max_drop: int = 3) -> tuple[int | None, int]:
    """new_start(), tolerating up to `max_drop` of the last seen rows having changed
    or vanished (recalled message, a name we do not normalise yet). Returns
    (start or None, how many trailing seen rows had to be ignored)."""
    for drop in range(0, max_drop + 1):
        if drop and len(old) <= drop:
            break
        start = new_start(old[:len(old) - drop] if drop else old, new)
        if start is not None:
            return start, drop
    return None, 0


def _anchor_index(preview: str, texts: list[str]) -> int | None:
    """Last message matching a conversation-list preview ("text", "sender: text", "[图片]"...)."""
    p = " ".join(preview.split())
    bodies = [p] + [p.split(sep, 1)[1] for sep in (": ", "：", ":") if sep in p]
    for i in range(len(texts) - 1, -1, -1):
        if not texts[i].strip():
            continue
        for form in preview_forms(texts[i]):
            form = " ".join(form.split())
            if form and form in bodies:
                return i
    return None


def _merge(older: list[Msg], newer: list[Msg]) -> list[Msg]:
    """Join two overlapping pages (older page scrolled further up)."""
    a, b = [m.key for m in older], [m.key for m in newer]
    for k in range(min(len(a), len(b)), 0, -1):
        if a[-k:] == b[:k]:
            # Prefer the copy whose avatar was fully on screen.
            merged = older[:-k]
            for mo, mn in zip(older[-k:], newer[:k]):
                merged.append(mn if mo.direction == "?" else mo)
            return merged + newer[k:]
    return older + newer


def _wheel(v: View, button: str, notches: int, delay_ms: int = 200) -> None:
    """Mouse wheel over the message list (4 = up / older, 5 = down / newer).

    Notches closer than ~150 ms apart get accelerated (40 ms: several hundred
    px per notch, erratic); at 200-300 ms one notch is a steady ~37-46 px.
    """
    lst = v.message_list()
    if lst is None or notches <= 0:
        return
    wx._run("xdotool", "mousemove", str(lst.x + lst.w // 2), str(lst.y + lst.h // 2))
    time.sleep(0.1)
    wx._run("xdotool", "click", "--repeat", str(notches), "--delay", str(delay_ms), button,
            timeout=10 + notches * delay_ms / 1000)
    time.sleep(0.4)


def _to_bottom(v: View, notches: int) -> None:
    _wheel(v, "5", notches + 10, delay_ms=40)  # overshooting is harmless at the bottom


def read_since(v: View, old: list[str] | None, max_pages: int = 6, log=lambda m: None) -> list[Msg]:
    """Rows of the open chat, scrolling up until they overlap `old` (or max_pages).

    old=None: just the visible rows. old=[]: the chat had no messages before,
    so collect everything up to the top of the history.
    """
    msgs = read_messages(v)
    if old is None or (old and find_new_start(old, _keys(msgs))[0] is not None):
        return msgs
    lst = v.message_list()
    page_notches = max(1, int(lst.h * 0.45) // WHEEL_STEP_PX) if lst else 4
    scrolled = 0
    prev_page = [(m.text, m.y) for m in msgs]
    try:
        for _ in range(max_pages * 2):
            _wheel(v, "4", page_notches)
            scrolled += page_notches
            page = read_messages(View())
            if [(m.text, m.y) for m in page] == prev_page:
                break  # did not move: top of the loaded history
            prev_page = [(m.text, m.y) for m in page]
            before = len(msgs)
            msgs = _merge(page, msgs)
            if len(msgs) == before + len(page):
                log("scrolled past the previous page without overlap; messages may be missing")
            if old and find_new_start(old, _keys(msgs))[0] is not None:
                break
        else:
            log(f"stopped scrolling back after {max_pages * 2} half pages")
    finally:
        _to_bottom(View(), scrolled)
    return msgs


# ---------------------------------------------------------------- media

def _bubble_point(m: Msg, lst: wx.Node, group: bool) -> tuple[int, int]:
    """A point inside the on-screen part of the message bubble, next to the avatar."""
    left, right = lst.x, lst.x + lst.w
    x = left + BUBBLE_INSET if m.direction == "in" else right - BUBBLE_INSET - 6
    top = m.y + AVATAR_TOP + (NAME_H if group and m.direction == "in" else 0)
    bottom = top + AVATAR if m.h < MEDIA_MIN_H else m.y + m.h - 8  # tall rows: picture/sticker/file
    lo, hi = max(top + 6, lst.y + 12), min(bottom - 6, lst.y + lst.h - 12)
    if lo > hi:
        raise wx.WxError("message is not on screen")
    y = min(max(top + AVATAR // 2, lo), hi)
    return x, y


def open_menu(x: int, y: int) -> list[wx.Node]:
    """Right-click at (x, y) and return the context menu's items (menu left open)."""
    wx._run("xdotool", "mousemove", str(x), str(y))
    time.sleep(0.15)
    wx._run("xdotool", "click", "3")
    items: list[wx.Node] = []
    deadline = time.time() + 1.5
    while time.time() < deadline and not items:
        time.sleep(0.2)
        items = [n for p in View().popups() for n in wx.walk(p.acc, visible_only=True)
                 if n.role == "menu item"]
    return items


def pick(items: list[wx.Node], choice: str) -> bool:
    """Click `choice` in an open menu; on a miss close the menu and return False."""
    hit = [n for n in items if n.name.strip() == choice]
    if not hit:
        wx.key("Escape", pause=0.3)
        return False
    wx.click(*hit[0].center, pause=0.4)
    return True


def context_menu(x: int, y: int, choice: str) -> None:
    """Right-click at (x, y) and pick `choice` from WeChat's context menu."""
    items = open_menu(x, y)
    if not pick(items, choice):
        raise wx.WxError(f"no {choice!r} in the context menu ({[n.name for n in items]})")


def _media_path(suffix: str) -> str:
    os.makedirs(MEDIA_DIR, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    return os.path.join(MEDIA_DIR, stamp + suffix)


def copy_image(m: Msg, lst: wx.Node, group: bool) -> str:
    """Right-click the picture -> 复制 -> save the PNG from the clipboard."""
    context_menu(*_bubble_point(m, lst, group), "复制")
    path = _media_path(".png")
    with open(path, "wb") as f:
        res = subprocess.run(["xclip", "-selection", "clipboard", "-o", "-t", "image/png"],
                             stdout=f, stderr=subprocess.PIPE, timeout=10)
    if res.returncode != 0 or os.path.getsize(path) == 0:
        os.unlink(path)
        raise wx.WxError("clipboard has no image after 复制")
    return path


def _file_size_mb(size: str) -> float:
    m = re.match(r"([\d.]+)\s*([KMG])", size or "", re.I)
    if not m:
        return 0.0
    return float(m.group(1)) * {"K": 1 / 1024, "M": 1, "G": 1024}[m.group(2).upper()]


def copy_file(m: Msg, lst: wx.Node, group: bool, file_name: str, file_size: str = "",
              max_mb: float = 100, download_timeout: float = 120) -> str:
    """Right-click the file -> 复制 -> the clipboard holds its local path; keep a copy.

    A file WeChat has not downloaded yet ("未下载", menu offers 下载 instead of 复制)
    is downloaded first; we wait until 复制 shows up.
    """
    def point() -> tuple[int, int]:
        if m.acc is not None:  # the row may move while it downloads
            node = wx.make_node(m.acc)
            m.y, m.h = node.y, node.h
        return _bubble_point(m, lst, group)

    items = open_menu(*point())
    names = [n.name.strip() for n in items]
    if "复制" not in names:
        if "下载" not in names:
            wx.key("Escape", pause=0.3)
            raise wx.WxError(f"no 复制 / 下载 in the context menu ({names})")
        if _file_size_mb(file_size) > max_mb:
            wx.key("Escape", pause=0.3)
            raise wx.WxError(f"file too big to download ({file_size} > {max_mb:.0f} MB)")
        pick(items, "下载")
        deadline = time.time() + download_timeout
        while True:
            time.sleep(1.5)
            items = open_menu(*point())
            if "复制" in [n.name.strip() for n in items]:
                break
            wx.key("Escape", pause=0.3)
            if time.time() > deadline:
                raise wx.WxError(f"download did not finish within {download_timeout:.0f}s")
    pick(items, "复制")
    res = subprocess.run(["xclip", "-selection", "clipboard", "-o", "-t", "text/uri-list"],
                         capture_output=True, timeout=10)
    uris = [u.strip() for u in res.stdout.decode(errors="replace").splitlines() if u.strip()]
    if res.returncode != 0 or not uris or not uris[0].startswith("file://"):
        raise wx.WxError("clipboard has no file after 复制")
    src = urllib.parse.unquote(uris[0][len("file://"):])
    if not os.path.isfile(src):
        raise wx.WxError(f"file not downloaded yet: {src}")
    safe = re.sub(r"[^\w.\-()一-鿿]+", "_", file_name or os.path.basename(src))[:120]
    dest = _media_path("-" + safe)
    shutil.copy2(src, dest)
    return dest


def transcribe_voice(m: Msg, lst: wx.Node, group: bool, timeout: float = 10.0) -> str:
    """Right-click -> 语音转文字, then wait for the text to be appended to the row name."""
    done = parse_content(m.text, m.h).get("transcript", "")
    if done:
        return done
    context_menu(*_bubble_point(m, lst, group), "语音转文字")
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.4)
        rows = [n for n in View().message_items() if msg_key(n.name.strip()) == m.key]
        if rows:
            row = min(rows, key=lambda n: abs((n.y + n.h) - (m.y + m.h)))  # list grows upwards
            text = parse_content(row.name.strip(), row.h).get("transcript", "")
            if text:
                return text
    raise wx.WxError("语音转文字 produced no text")


def crop_sticker(m: Msg, lst: wx.Node, group: bool) -> str:
    """Stickers have no 复制; cut the bubble out of the screen instead."""
    from PIL import Image, ImageChops

    width = min(300, lst.w // 2)
    x0 = lst.x + AVATAR_MARGIN + AVATAR + 8 if m.direction == "in" else lst.x + lst.w - AVATAR_MARGIN - AVATAR - 8 - width
    y0 = max(m.y + AVATAR_TOP + (NAME_H if group and m.direction == "in" else 0), lst.y)
    y1 = min(m.y + m.h, lst.y + lst.h)
    if y1 - y0 < 20:
        raise wx.WxError("sticker is not on screen")
    px = wx.grab(x0, y0, width, y1 - y0)
    img = Image.frombuffer("RGBX", (px.w, px.h), px._data, "raw", "BGRX", px._stride, 1).convert("RGB")
    bg = Image.new("RGB", img.size, img.getpixel((img.width - 1, 0)))
    box = ImageChops.difference(img, bg).convert("L").point(lambda v: 255 if v > INK_DIFF else 0).getbbox()
    if box:
        img = img.crop(box)
    path = _media_path(".png")
    img.save(path)
    return path


# ---------------------------------------------------------------- profile cards

_last_avatar_click = [0.0]


def read_profile_card(x: int, y: int) -> dict:
    """Click an avatar ONCE, read the profile card that pops up, close it.

    Returns {"name": ..., "id": <微信号 or "">}; nothing else from the card is kept.
    """
    wait = 0.8 - (time.time() - _last_avatar_click[0])
    if wait > 0:
        time.sleep(wait)  # never let two clicks form a double-click (拍一拍)
    wx.click(x, y, pause=0.1)
    _last_avatar_click[0] = time.time()
    card = None
    deadline = time.time() + 2.0
    while time.time() < deadline:
        pops = View().popups()
        if pops:
            card = pops[0]
            break
        time.sleep(0.15)
    if card is None:
        return {}
    texts = [(n.role, n.name.strip()) for n in wx.walk(card.acc, visible_only=True) if n.name.strip()]
    wx.key("Escape", pause=0.3)
    info = {"name": "", "id": ""}
    for role, name in texts:
        if role == "push button":
            info["name"] = name
            break
    labels = [name for role, name in texts if role == "label"]
    for i, name in enumerate(labels[:-1]):
        if name.rstrip("：:") == "微信号":
            info["id"] = labels[i + 1]
    if not info["name"] and labels:
        info["name"] = labels[0]
    return info


def whoami() -> dict:
    v = View()
    v.require_main()
    nav = v.nav_bar()
    return read_profile_card(nav.x + nav.w // 2, nav.y + 62)


# ---------------------------------------------------------------- watcher

def mark_catchup(events: list[dict]) -> None:
    """Messages read after a restart, from a chat that changed while we were stopped. Incoming
    ones before the last message this account sent were answered meanwhile (on the phone, or by
    another copy of the bot): the brain keeps them as context but does not reply to them."""
    last_out = max((i for i, e in enumerate(events) if e["direction"] == "out"), default=-1)
    for i, e in enumerate(events):
        e["catchup"] = True
        if i < last_out and e["direction"] == "in":
            e["answered"] = True


class Watcher:
    def __init__(self, emit, resolve_senders: bool = True, fetch_media: bool = True,
                 only: list[str] | None = None, log=lambda m: None) -> None:
        self.emit = emit
        # Opening a chat marks it read on the phone too, so optionally stay out of others.
        self.only = {chat_key(c) for c in only} if only else None
        self.resolve_senders = resolve_senders
        self.fetch_media = fetch_media
        self.open_delay: tuple[float, float] | None = None  # (min, max) seconds; bridge.py sets it
        self.log = log
        self.rows: dict[str, tuple] = {}      # chat key -> Session.state
        self.seen: dict[str, list[str]] = {}  # chat key -> recent message keys
        self.catchup: set[str] = set()         # chats that changed while we were stopped
        # "<chat key>|<avatar signature>" -> {"name", "id"}. Per chat: two people can have the
        # same avatar (the default one, or someone copying the owner's), and the 微信号 decides
        # who is the owner.
        self.senders: dict[str, dict] = {}
        self.me: dict = {}
        self.state = ""
        self._list_acc = None
        self._msg_acc = None
        self._msg_snap = None
        self._msg_retry_at = 0.0
        self._load()

    # ---- persistence (survives watcher restarts; lives in the wechat-home volume)

    def _load(self) -> None:
        self._saved_rows = {}
        try:
            with open(STATE_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self.seen = data.get("seen", {})
        self.senders = {k: v for k, v in data.get("senders", {}).items() if "id" in v and "|" in k}
        self.me = data.get("me", {}) if "id" in data.get("me", {}) else {}
        self._saved_rows = {k: tuple(v) for k, v in data.get("rows", {}).items()}

    def _save(self) -> None:
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"seen": self.seen, "senders": self.senders, "me": self.me,
                       "rows": self.rows}, f, ensure_ascii=False)
        os.replace(tmp, STATE_FILE)

    # ---- polling

    def _set_state(self, st: str) -> None:
        if st != self.state:
            self.state = st
            self.emit({"event": "state", "state": st, "ts": time.time()})

    @staticmethod
    def _children(acc) -> list[wx.Node] | None:
        """List-item children of a cached list object, or None if it went away."""
        try:
            if not acc.get_state_set().contains(wx.Atspi.StateType.SHOWING):
                return None
            out = []
            for i in range(acc.get_child_count()):
                c = acc.get_child_at_index(i)
                if c is not None:
                    node = wx.make_node(c)
                    if node.role == "list item" and node.h > 0:
                        out.append(node)
            return out
        except Exception:
            return None

    def poll_open_chat(self) -> bool:
        """True if the rows of the open chat's message list changed since last poll."""
        nodes = self._children(self._msg_acc) if self._msg_acc is not None else None
        if nodes is None:
            if time.time() < self._msg_retry_at:
                return False  # a full tree walk costs ~0.5 s; don't do it every poll
            try:
                lst = View().message_list()
            except wx.WxError:
                lst = None
            self._msg_acc = lst.acc if lst is not None else None
            if lst is None:
                self._msg_retry_at = time.time() + 5
                self._msg_snap = None
                return False
            nodes = self._children(self._msg_acc) or []
        snap = tuple((msg_key(n.name.strip()), n.y) for n in nodes)
        changed = self._msg_snap is not None and snap != self._msg_snap
        self._msg_snap = snap
        return changed

    def poll_rows(self):
        """Conversation-list rows; cheap when the list object is cached."""
        if self._list_acc is not None:
            nodes = self._children(self._list_acc)
            if nodes is not None:
                return [Session(n) for n in nodes]
            self._list_acc = None
        try:
            v = View()
        except wx.WxError:
            self._set_state("not-running")
            return None
        st = v.state()
        self._set_state(st)
        if st != "main":
            return None
        if v.session_list() is None:
            with wx.ui_lock():
                v.show_chats_tab()
            v = View()
        lst = v.session_list()
        if lst is None:
            return None
        self._list_acc = lst.acc
        return v.sessions()

    def on_tick(self) -> None:
        """Called once per polling round from the watcher's thread. bridge.py runs
        its queued send jobs here, so all UI work stays on one thread."""

    def idle(self, seconds: float) -> None:
        """Pause between polling rounds (bridge.py wakes up early for send jobs)."""
        time.sleep(seconds)

    def baseline(self) -> None:
        rows = None
        while rows is None:
            self.on_tick()
            rows = self.poll_rows()
            if rows is None:
                time.sleep(2)
        # Rows saved by the previous run: anything that changed while we were
        # down shows up as a difference and gets processed by run().
        self.rows = {r.key: self._saved_rows.get(r.key, r.state) for r in rows}
        self.catchup = {r.key for r in rows if self.rows[r.key] != r.state}
        pending = len(self.catchup)
        if not self.me:
            with wx.ui_lock():
                self.me = whoami()
        v = View()
        cur = v.current_chat()
        # The open chat's visible messages count as already seen -- unless its
        # row changed while we were stopped; then run() must process them.
        current_rows = {r.key: r.state for r in rows}
        ck = chat_key(cur)
        if cur and ck not in self.seen and self.rows.get(ck) == current_rows.get(ck):
            self.seen[ck] = _keys(read_messages(v))[-60:]
        self._save()
        self.log(f"baseline: {len(rows)} rows ({pending} changed while stopped), "
                 f"me={self.me.get('name')!r}, open chat={cur!r}")

    def my_names(self) -> list[str]:
        names = [self.me.get("name", "")]
        names += [s.strip() for s in os.environ.get("WX_SELF_NAMES", "").split(",")]
        return [n for n in names if n]

    def process(self, title: str, unread: int = 0, anchor: str | None = None,
                quiet_if_unknown: bool = False) -> None:
        """Open `title`, read what is new since last time, emit it.

        For a chat whose messages we have not read yet, `anchor` is the
        conversation-list preview we recorded before the change (the last
        message we already knew about): everything after it is new. "" means
        the chat had no messages; None means we know nothing.
        """
        events = []
        if self.open_delay:  # a person notices the notification first; no instant reaction
            time.sleep(random.uniform(*self.open_delay))
        with wx.ui_lock():
            v = open_chat(title, self.log)
            if self._wait_for_downloads():
                v = View()
            title = v.current_chat()
            key = chat_key(title)
            group = is_group_title(title)
            catchup = key in self.catchup
            self.catchup.discard(key)
            old = self.seen.get(key)
            history = old if old is not None else ([] if anchor == "" else None)
            msgs = read_since(v, history, log=self.log)
            keys = _keys(msgs)
            chat_msgs = [m for m in msgs if m.kind == "msg"]
            resync = False
            if old is not None:
                start, dropped = find_new_start(old, keys)
                if start is not None:
                    fresh = chat_msgs[start:]
                    if dropped:
                        self.log(f"{title}: last {dropped} seen row(s) changed; matched before them")
                else:
                    # Lost track (e.g. history cleared). Never replay the whole page:
                    # take only what the unread badge says is new.
                    resync = True
                    fresh = [] if quiet_if_unknown else chat_msgs[-max(1, unread):]
                    self.log(f"{title}: no overlap with seen messages; taking the last {len(fresh)}")
            elif anchor == "":
                fresh = chat_msgs
            elif anchor is not None and (idx := _anchor_index(anchor, [m.text for m in chat_msgs])) is not None:
                fresh = chat_msgs[idx + 1:]
            elif quiet_if_unknown:
                fresh = []
            elif unread:
                fresh = chat_msgs[-unread:]
            else:
                # Read on the phone already, or nothing new at all: only an incoming last message
                # can be news. Our own last reply is not (a chat we have not seen under this title).
                fresh = [m for m in chat_msgs[-1:] if m.direction != "out"]
            fresh = fresh[-MAX_EMIT_PER_CHAT:]
            if old is not None and not resync:
                self.seen[key] = (old + [m.key for m in fresh])[-60:]
            else:
                self.seen[key] = keys[-60:]

            self._refresh_positions(fresh)
            if self.resolve_senders:  # private chats too: the 微信号 identifies the owner
                # On-screen rows first (their avatars can be clicked and fill the
                # cache), then rows above the screen by avatar signature.
                incoming = [m for m in fresh if m.direction == "in"]
                for m in sorted(incoming, key=lambda m: m.avatar_xy is None):
                    self._resolve(m, key)
                if not group:
                    # In a private chat every incoming message is from the same person: one
                    # identified avatar names the rows scrolled above the screen as well.
                    known = next((m for m in incoming if m.sender_id), None)
                    for m in incoming:
                        if known and not m.sender_id:
                            m.sender, m.sender_id = known.sender, known.sender_id
            # Bottom-up, re-locating rows each time: a transcript makes its row
            # taller and the list grows upwards, moving everything above it.
            for m in reversed(fresh):
                events.append(self._event(m, fresh, title, key, group))
            events.reverse()
            if catchup:
                mark_catchup(events)
        self._save()
        for e in events:
            self.emit(e)

    def _wait_for_downloads(self, timeout: float = DOWNLOAD_WAIT) -> bool:
        """WeChat auto-downloads small files; until it is done the row shows progress
        instead of the file name. Wait, so the row is read once, with its real name.
        Returns True if we waited."""
        deadline = time.time() + timeout
        waited = False
        while True:
            busy = [n for n in View().message_items() if DOWNLOADING_RE.match(n.name.strip())]
            if not busy:
                return waited
            if time.time() > deadline:
                self.log(f"{len(busy)} file(s) still downloading after {timeout:.0f}s; reading anyway")
                return waited
            if not waited:
                self.log(f"waiting for {len(busy)} file download(s): {busy[0].name.strip()!r}")
            waited = True
            time.sleep(1.0)

    def _event(self, m: Msg, fresh: list[Msg], title: str, key: str, group: bool) -> dict:
        content = parse_content(m.text, m.h)
        kind = content["type"]
        ev = {
            "event": "message",
            "chat": title,
            "chatKey": key,
            "isGroup": group,
            "direction": m.direction,
            "sender": "self" if m.direction == "out" else ((m.sender or "") if group else title),
            "senderId": m.sender_id,
            "type": kind,
            "text": m.text if kind == "text" else "",
            "raw": m.text,
            "image": "",
            "file": "",
            "ts": time.time(),
        }
        if kind == "file":
            ev["fileName"], ev["fileSize"] = content["fileName"], content["fileSize"]
        if kind == "voice":
            ev["voiceSeconds"] = content["seconds"]
            ev["text"] = content["transcript"]
        if self.fetch_media and kind in ("image", "file", "voice", "sticker") \
                and not (kind == "voice" and ev["text"]):
            scrolled = 0
            try:
                idx = next(i for i, f in enumerate(fresh) if f is m)
                cur, lst, scrolled = self._bring_into_view(fresh, idx, group)
                if kind == "image":
                    ev["image"] = copy_image(cur, lst, group)
                elif kind == "sticker":
                    ev["image"] = crop_sticker(cur, lst, group)
                elif kind == "file":
                    ev["file"] = copy_file(cur, lst, group, content["fileName"], content["fileSize"])
                elif kind == "voice":
                    ev["text"] = transcribe_voice(cur, lst, group)
            except wx.WxError as e:
                ev["mediaError"] = str(e)
                self.log(f"{kind}: {e}")
            finally:
                if scrolled:
                    _to_bottom(View(), scrolled)
        names = self.my_names()
        ev["atMe"] = group and any(("@" + n) in m.text for n in names)
        ev["atAll"] = group and "@所有人" in m.text
        return ev

    def _bring_into_view(self, fresh: list[Msg], idx: int, group: bool,
                         max_steps: int = 40) -> tuple[Msg, wx.Node, int]:
        """Scroll up one notch at a time until fresh[idx]'s bubble is on screen.

        Returns the row with current coordinates, the message list and how many
        notches we scrolled (the caller scrolls back down). AT-SPI only holds
        rendered rows, but a rendered row's object survives scrolling, so we
        follow the topmost on-screen fresh row and map the rows that appear
        above it onto the fresh messages before it (keys must agree).
        """
        self._refresh_positions(fresh)
        scrolled = 0
        try:
            for _ in range(max_steps):
                v = View()
                lst = v.message_list()
                if lst is None:
                    break
                target = fresh[idx]
                if target.acc is not None:
                    node = wx.make_node(target.acc)
                    target.y, target.h = node.y, node.h
                    try:
                        _bubble_point(target, lst, group)
                        return target, lst, scrolled
                    except wx.WxError:
                        pass  # partly above the screen
                tracked = [t for t in range(idx, len(fresh)) if fresh[t].acc is not None]
                if not tracked:
                    break
                t = tracked[0]
                y_before = wx.make_node(fresh[t].acc).y
                _wheel(v, "4", 1)
                scrolled += 1
                if wx.make_node(fresh[t].acc).y == y_before:
                    break  # did not move: top of the loaded history
                vis = [x for x in read_messages(View()) if x.kind == "msg"]
                pos = next((p for p, x in enumerate(vis) if _same_row(x.acc, fresh[t].acc)), None)
                if pos is None:
                    break
                for d in range(1, t - idx + 1):
                    q = pos - d
                    if q < 0 or vis[q].key != fresh[t - d].key:
                        break
                    f, cur = fresh[t - d], vis[q]
                    f.acc, f.y, f.h, f.avatar_xy = cur.acc, cur.y, cur.h, cur.avatar_xy
                    f.text = cur.text if len(cur.text) >= len(f.text) else f.text
        except wx.WxError:
            pass
        if scrolled:
            _to_bottom(View(), scrolled)
        raise wx.WxError(f"could not bring the message into view (scrolled {scrolled} notches)")

    @staticmethod
    def _refresh_positions(fresh: list[Msg]) -> None:
        """Take current coordinates from the visible tail (new messages are at the
        bottom); rows read on scrolled-up pages or before a re-layout are stale."""
        for m in fresh:
            m.y, m.avatar_xy, m.acc = UNKNOWN_Y, None, None
        if not fresh:
            return
        visible = [m for m in read_messages(View()) if m.kind == "msg"]
        # Place `fresh` as low as it fits: its tail is the visible tail, unless
        # newer messages arrived meanwhile and pushed it up. Rows above the
        # screen simply have no counterpart.
        offset = None
        for o in range(len(visible) - len(fresh), -len(fresh), -1):
            pairs = [(i, o + i) for i in range(len(fresh)) if 0 <= o + i < len(visible)]
            if pairs and all(visible[j].key == fresh[i].key for i, j in pairs):
                offset = o
                break
        if offset is None:
            return
        for i, f in enumerate(fresh):
            j = offset + i
            if 0 <= j < len(visible):
                cur = visible[j]
                f.y, f.h, f.avatar_xy, f.acc = cur.y, cur.h, cur.avatar_xy, cur.acc
                if f.direction == "?":
                    f.direction = cur.direction
                f.sig = f.sig or cur.sig
                f.text = cur.text if len(cur.text) >= len(f.text) else f.text

    def _resolve(self, m: Msg, chat: str) -> None:
        cache = f"{chat}|{m.sig}" if m.sig else ""
        if cache and cache in self.senders:
            info = self.senders[cache]
        elif m.avatar_xy:
            info = read_profile_card(*m.avatar_xy)
            if cache and info.get("name"):
                self.senders[cache] = info
        else:
            info = {}
        m.sender = info.get("name", "")
        m.sender_id = info.get("id", "")

    def _follow_rename(self, row: Session, shown: set[str]) -> bool:
        """A new title whose row is otherwise identical to one that just vanished (same last
        message, same time) is that chat renamed: the owner changed the remark. Carry over what
        was read there, so nothing is read twice, and the avatars already identified."""
        olds = [k for k, st in self.rows.items() if k not in shown and len(st) == 4 and st[0]
                and st[0] == row.preview and st[1] == row.time]
        if len(olds) != 1:
            return False
        old = olds[0]
        self.rows[row.key] = self.rows.pop(old)
        if old in self.seen:
            self.seen[row.key] = self.seen.pop(old)
        for k in [k for k in self.senders if k.startswith(old + "|")]:
            self.senders[row.key + k[len(old):]] = self.senders.pop(k)
        self._save()
        self.log(f"{old!r} is now called {row.title!r}: carried over what was read there")
        self.rows[row.key] = row.state
        return True

    def run(self, interval: float = 1.0) -> None:
        self.baseline()
        self.poll_open_chat()
        while True:
            self.on_tick()
            rows = self.poll_rows()
            if rows is None:
                self.idle(max(interval, 2.0))
                continue
            target = None
            shown = {r.key for r in rows}
            for r in rows:
                prev = self.rows.get(r.key)
                if prev == r.state:
                    continue
                if prev is None and self._follow_rename(r, shown):
                    continue
                self.rows[r.key] = r.state  # set first: a failing chat must not loop
                if r.title in NOT_CHATS or (self.only is not None and r.key not in self.only):
                    continue
                if (prev is not None and len(prev) == 4 and prev[0] == r.preview
                        and int(prev[2] or 0) >= r.unread):
                    continue  # time label changed ("14:23" -> "昨天") or read on the phone
                target = dict(title=r.title, unread=r.unread,
                              anchor=prev[0] if prev else None)
                break  # one chat per round: opening it may re-order the list
            if target is None and self.poll_open_chat():
                # Same preview/time but the open chat changed, e.g. "ok" twice in a minute.
                try:
                    cur = View().current_chat()
                except wx.WxError:
                    cur = ""
                if cur:
                    prev = self.rows.get(chat_key(cur))
                    target = dict(title=cur, anchor=prev[0] if prev else None, quiet_if_unknown=True)
            if target is not None:
                try:
                    self.process(**target)
                except wx.WxError as e:
                    self.log(f"failed to read {target['title']!r}: {e}")
                self.poll_open_chat()  # absorb our own clicking and scrolling
            self.idle(interval)


# ---------------------------------------------------------------- CLI

def main() -> int:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sessions")
    r = sub.add_parser("read")
    r.add_argument("--chat")
    r.add_argument("--senders", action="store_true", help="click avatars in groups to name senders")
    sub.add_parser("whoami")
    w = sub.add_parser("watch")
    w.add_argument("--interval", type=float, default=1.0)
    w.add_argument("--no-senders", action="store_true", help="do not click avatars to name group senders")
    w.add_argument("--no-media", action="store_true",
                   help="do not copy pictures/files, crop stickers or transcribe voice")
    w.add_argument("--only", default=os.environ.get("WX_WATCH_CHATS", ""),
                   help="comma-separated chat names to watch (default: all; env WX_WATCH_CHATS)")
    args = p.parse_args()
    log = lambda m: print(f"[receive] {m}", file=sys.stderr, flush=True)  # noqa: E731
    out = lambda o: print(json.dumps(o, ensure_ascii=False), flush=True)  # noqa: E731

    try:
        if args.cmd == "sessions":
            v = View()
            out({"state": v.state(), "sessions": [s.as_dict() for s in v.sessions()]})
        elif args.cmd == "whoami":
            with wx.ui_lock():
                out(whoami())
        elif args.cmd == "read":
            with wx.ui_lock():
                v = open_chat(args.chat, log) if args.chat else View()
                title = v.current_chat()
                msgs = read_messages(v)
                if args.senders and is_group_title(title):
                    w_ = Watcher(lambda e: None, log=log)
                    for m in msgs:
                        if m.direction == "in":
                            w_._resolve(m, chat_key(title))
                    w_._save()
            out({"chat": title, "isGroup": is_group_title(title),
                 "messages": [{"kind": m.kind, "direction": m.direction, "text": m.text,
                               "sender": m.sender, "senderId": m.sender_id, "y": m.y, "h": m.h,
                               **(parse_content(m.text, m.h) if m.kind == "msg" else {})}
                              for m in msgs]})
        elif args.cmd == "watch":
            only = [c.strip() for c in args.only.split(",") if c.strip()]
            Watcher(out, resolve_senders=not args.no_senders, fetch_media=not args.no_media,
                    only=only or None, log=log).run(args.interval)
    except wx.WxError as e:
        out({"error": str(e)})
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
