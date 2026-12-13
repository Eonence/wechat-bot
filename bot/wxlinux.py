"""Minimal helpers to read the Linux WeChat UI via AT-SPI and drive it with xdotool/xclip.

Read side: AT-SPI (the Linux accessibility API, the counterpart of Windows UIA).
Write side: real X11 input (xdotool) and the clipboard (xclip) -- i.e. copy/paste.
Nothing is injected into WeChat and its files are never touched.
"""

from __future__ import annotations

import contextlib
import ctypes
import fcntl
import os
import subprocess
import time
from dataclasses import dataclass

import gi

gi.require_version("Atspi", "2.0")
from gi.repository import Atspi  # noqa: E402

APP_NAME_HINTS = ("wechat", "weixin", "微信")


class WxError(RuntimeError):
    pass


# ---------------------------------------------------------------- AT-SPI read

@dataclass
class Node:
    acc: Atspi.Accessible
    role: str
    name: str
    x: int
    y: int
    w: int
    h: int
    depth: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2

    def text(self) -> str:
        """Editable/static text content, if the node exposes the Text interface."""
        try:
            iface = self.acc.get_text_iface()
            if iface is None:
                return ""
            n = Atspi.Text.get_character_count(iface)
            return Atspi.Text.get_text(iface, 0, n) or ""
        except Exception:
            return ""

    def states(self) -> list[str]:
        try:
            ss = self.acc.get_state_set()
            return [s.value_nick for s in ss.get_states()]
        except Exception:
            return []

    def __str__(self) -> str:
        return f"{self.role} {self.name!r} [{self.x},{self.y} {self.w}x{self.h}]"


def _extents(acc) -> tuple[int, int, int, int]:
    try:
        comp = acc.get_component_iface()
        if comp is not None:
            r = Atspi.Component.get_extents(comp, Atspi.CoordType.SCREEN)
            return r.x, r.y, r.width, r.height
    except Exception:
        pass
    return -1, -1, 0, 0


def make_node(acc, depth: int = 0) -> Node:
    x, y, w, h = _extents(acc)
    try:
        role = acc.get_role_name() or ""
    except Exception:
        role = "?"
    try:
        name = acc.get_name() or ""
    except Exception:
        name = ""
    return Node(acc, role, name, x, y, w, h, depth)


def list_apps() -> list[Node]:
    desktop = Atspi.get_desktop(0)
    apps = []
    for i in range(desktop.get_child_count()):
        app = desktop.get_child_at_index(i)
        if app is not None:
            apps.append(make_node(app))
    return apps


def find_app() -> Atspi.Accessible:
    for app in list_apps():
        if any(h in app.name.lower() for h in APP_NAME_HINTS):
            return app.acc
    names = [a.name for a in list_apps()]
    raise WxError(f"WeChat not on the AT-SPI bus (apps seen: {names})")


def walk(acc, max_depth: int = 60, max_nodes: int = 20000, visible_only: bool = False):
    """Depth-first walk yielding Node objects."""
    stack = [(acc, 0)]
    seen = 0
    while stack and seen < max_nodes:
        cur, depth = stack.pop()
        node = make_node(cur, depth)
        if visible_only and depth > 0 and "showing" not in node.states():
            continue
        seen += 1
        yield node
        if depth >= max_depth:
            continue
        try:
            count = cur.get_child_count()
        except Exception:
            count = 0
        children = []
        for i in range(count):
            try:
                child = cur.get_child_at_index(i)
            except Exception:
                child = None
            if child is not None:
                children.append(child)
        for child in reversed(children):
            stack.append((child, depth + 1))


def find_all(root, role: str | None = None, name: str | None = None,
             name_contains: str | None = None, **kw) -> list[Node]:
    out = []
    for n in walk(root, **kw):
        if role is not None and n.role != role:
            continue
        if name is not None and n.name != name:
            continue
        if name_contains is not None and name_contains not in n.name:
            continue
        out.append(n)
    return out


# ---------------------------------------------------------------- X11 write

UI_LOCK_PATH = os.environ.get("WX_UI_LOCK", "/tmp/wx-ui.lock")


@contextlib.contextmanager
def ui_lock(timeout: float = 60.0):
    """Serialise everything that clicks/types into WeChat across processes.

    The watcher and send.py both switch chats; without this they would fight
    over the window and could paste into the wrong conversation.
    """
    fd = os.open(UI_LOCK_PATH, os.O_RDWR | os.O_CREAT, 0o666)
    deadline = time.time() + timeout
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() > deadline:
                    raise WxError(f"UI busy: could not get {UI_LOCK_PATH} within {timeout}s")
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)  # closing the descriptor releases the lock

def _run(*args: str, input_bytes: bytes | None = None, timeout: float = 10) -> str:
    try:
        res = subprocess.run(args, input=input_bytes, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise WxError(f"{args[0]} timed out after {timeout}s") from e
    if res.returncode != 0:
        raise WxError(f"{args[0]} failed: {res.stderr.decode(errors='replace').strip()}")
    return res.stdout.decode(errors="replace")


def click(x: int, y: int, pause: float = 0.25) -> None:
    # No "mousemove --sync": it waits for a motion event and hangs forever when
    # the pointer is already at (x, y). A short settle delay lets Qt see the hover.
    _run("xdotool", "mousemove", str(x), str(y))
    time.sleep(0.15)
    _run("xdotool", "click", "1")
    time.sleep(pause)


def key(*combo: str, pause: float = 0.2) -> None:
    _run("xdotool", "key", "--clearmodifiers", *combo)
    time.sleep(pause)


def set_clipboard(text: str) -> None:
    # xclip forks and keeps serving the selection until something else takes it.
    # The forked child inherits stdout/stderr, so they must not be pipes we wait on.
    res = subprocess.run(
        ["xclip", "-selection", "clipboard", "-t", "UTF8_STRING", "-i"],
        input=text.encode("utf-8"), stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=10)
    if res.returncode != 0:
        raise WxError(f"xclip failed with exit code {res.returncode}")


def get_clipboard() -> str:
    return _run("xclip", "-selection", "clipboard", "-o")


def paste_text(text: str) -> None:
    set_clipboard(text)
    time.sleep(0.1)
    key("ctrl+v")


def screenshot(path: str) -> None:
    _run("scrot", "-o", path)


# ---------------------------------------------------------------- screen pixels

class _XImage(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_int), ("height", ctypes.c_int), ("xoffset", ctypes.c_int),
        ("format", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte)),
        ("byte_order", ctypes.c_int), ("bitmap_unit", ctypes.c_int),
        ("bitmap_bit_order", ctypes.c_int), ("bitmap_pad", ctypes.c_int),
        ("depth", ctypes.c_int), ("bytes_per_line", ctypes.c_int),
        ("bits_per_pixel", ctypes.c_int),
        ("red_mask", ctypes.c_ulong), ("green_mask", ctypes.c_ulong), ("blue_mask", ctypes.c_ulong),
    ]


_xlib = None
_xdisplay = None


def _x11():
    global _xlib, _xdisplay
    if _xdisplay is None:
        _xlib = ctypes.CDLL("libX11.so.6")
        _xlib.XOpenDisplay.restype = ctypes.c_void_p
        _xlib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        _xlib.XDefaultRootWindow.restype = ctypes.c_ulong
        _xlib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        _xlib.XGetImage.restype = ctypes.POINTER(_XImage)
        _xlib.XGetImage.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_int]
        _xlib.XDestroyImage.argtypes = [ctypes.POINTER(_XImage)]
        _xdisplay = _xlib.XOpenDisplay(None)
        if not _xdisplay:
            raise WxError("cannot open X display (is DISPLAY set?)")
    return _xlib, _xdisplay


class Pixels:
    """A rectangle of screen pixels (24/32-bit TrueColor, as Xvfb gives us)."""

    def __init__(self, x: int, y: int, w: int, h: int, data: bytes, stride: int) -> None:
        self.x, self.y, self.w, self.h = x, y, w, h
        self._data, self._stride = data, stride

    def rgb(self, sx: int, sy: int) -> tuple[int, int, int]:
        """Pixel at absolute screen coordinates (sx, sy)."""
        i = (sy - self.y) * self._stride + (sx - self.x) * 4
        b, g, r = self._data[i], self._data[i + 1], self._data[i + 2]
        return r, g, b

    def contains(self, sx: int, sy: int) -> bool:
        return self.x <= sx < self.x + self.w and self.y <= sy < self.y + self.h


def grab(x: int, y: int, w: int, h: int) -> Pixels:
    """Copy a screen rectangle straight from the X server (no file, no PIL)."""
    xlib, dpy = _x11()
    zpixmap, all_planes = 2, 0xFFFFFFFF
    img = xlib.XGetImage(dpy, xlib.XDefaultRootWindow(dpy), x, y, w, h, all_planes, zpixmap)
    if not img:
        raise WxError(f"XGetImage failed for {w}x{h}+{x}+{y}")
    try:
        im = img.contents
        if im.bits_per_pixel != 32:
            raise WxError(f"unsupported pixel format: {im.bits_per_pixel} bpp")
        data = ctypes.string_at(im.data, im.bytes_per_line * im.height)
        return Pixels(x, y, im.width, im.height, data, im.bytes_per_line)
    finally:
        xlib.XDestroyImage(img)
