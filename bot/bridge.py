"""Long-running bridge between the WeChat UI and the brain service.

    python3 /opt/bot/bridge.py

* watches WeChat (receive.Watcher) and POSTs every event to $BRAIN_URL/event
* serves a small HTTP API on :8700 for the brain:
      GET  /health               -> {"ok": true, "state": "main", ...}
      POST /send                 {"chat": "...", "text": "..."}            -> send.py result
                                 {"chat": "...", "imageBase64": "...", "imageName": "a.png"}
                                 {"chat": "...", "voiceBase64": "...", "voiceName": "a.mp3"}
      GET  /media/<file name>    -> a picture / file the watcher copied out of WeChat
  Every request needs the header  X-Bot-Token: $BRIDGE_TOKEN.

All AT-SPI / X11 work (watching and sending) runs on the watcher's thread: the
HTTP handlers only queue send jobs and wait for the result.

Environment:
    BRIDGE_TOKEN     shared secret with the brain (required to listen on the network)
    BRAIN_URL        e.g. http://brain:8800   (empty: events are only logged)
    BRIDGE_PORT      default 8700
    WX_WATCH_CHATS   comma-separated chats to watch (default: all)
    WX_OPEN_DELAY    random pause before opening a chat with news, "min-max" seconds (default 0.8-2.5)
"""

from __future__ import annotations

import base64
import collections
import hmac
import json
import os
import queue
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, "/opt/bot")
import contacts  # noqa: E402
import send  # noqa: E402
import wxlinux as wx  # noqa: E402
from receive import MEDIA_DIR, Watcher, msg_key  # noqa: E402
from wxview import chat_key, norm  # noqa: E402

TOKEN = os.environ.get("BRIDGE_TOKEN", "")
BRAIN_URL = os.environ.get("BRAIN_URL", "").rstrip("/")
PORT = int(os.environ.get("BRIDGE_PORT", "8700"))
SEND_TIMEOUT = 90
FROM_BOT_WINDOW = 600  # seconds during which an "out" message may be our own echo
_NOT_YET = object()    # the brain has not told us which chats to watch yet


def log(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), "[bridge]", msg, file=sys.stderr, flush=True)


def _parse_range(s: str) -> tuple[float, float] | None:
    """"0.8-2.5" -> (0.8, 2.5); "0" or "" -> None."""
    try:
        lo, _, hi = s.partition("-")
        lo_f, hi_f = float(lo), float(hi or lo)
    except ValueError:
        return None
    return (lo_f, max(lo_f, hi_f)) if hi_f > 0 else None


class Job:
    def __init__(self, fn, *args) -> None:
        self.fn, self.args = fn, args
        self.done = threading.Event()
        self.result: dict = {}


class Bridge(Watcher):
    def __init__(self, only: list[str] | None) -> None:
        super().__init__(self._on_event, only=only, log=log)
        self.open_delay = _parse_range(os.environ.get("WX_OPEN_DELAY", "0.8-2.5"))
        self.jobs: queue.Queue[Job] = queue.Queue()
        self.outbox: queue.Queue[dict] = queue.Queue(maxsize=2000)
        self.recent_sent: collections.deque = collections.deque(maxlen=100)  # (chatKey, key, ts)
        self._wake = threading.Event()

    # ---- watcher thread

    def on_tick(self) -> None:
        while True:
            try:
                job = self.jobs.get_nowait()
            except queue.Empty:
                return
            try:
                job.result = job.fn(*job.args)
            except Exception as e:  # never let a job kill the watcher
                job.result = {"ok": False, "error": f"{type(e).__name__}: {e}"}
            job.done.set()

    def idle(self, seconds: float) -> None:
        self._wake.wait(seconds)
        self._wake.clear()

    def _on_event(self, ev: dict) -> None:
        ev.setdefault("id", uuid.uuid4().hex)
        if ev.get("event") == "message" and ev.get("direction") == "out":
            ev["fromBot"] = self._claim_sent(ev.get("chatKey", ""), ev.get("raw", ""))
        brief = {k: ev.get(k) for k in ("event", "state", "chat", "direction", "sender", "type", "fromBot", "catchup", "answered")
                 if ev.get(k) not in (None, "")}
        log(f"event {json.dumps(brief, ensure_ascii=False)}")
        try:
            self.outbox.put_nowait(ev)
        except queue.Full:
            log("outbox full; dropping event")

    def _claim_sent(self, ck: str, raw: str) -> bool:
        now = time.time()
        k = norm(msg_key(raw))
        is_voice = raw.startswith("语音")  # duration is unknown until WeChat shows it
        for item in list(self.recent_sent):
            c, key, ts = item
            if now - ts > FROM_BOT_WINDOW:
                self.recent_sent.remove(item)
            elif c == ck and (key == k or (is_voice and key == "（语音）")):
                self.recent_sent.remove(item)
                return True
        return False

    # ---- called from HTTP threads

    def run_job(self, fn, *args) -> dict:
        job = Job(fn, *args)
        self.jobs.put(job)
        self._wake.set()
        if not job.done.wait(SEND_TIMEOUT):
            return {"ok": False, "error": "timed out waiting for the UI"}
        return job.result

    def send_text(self, chat: str, text: str) -> dict:
        res = self.run_job(lambda: send.send_text(chat, text, True, log=log))
        if res.get("sent"):
            self.recent_sent.append((chat_key(chat), norm(msg_key(text)), time.time()))
        return res

    def send_voice(self, chat: str, data: bytes, name: str) -> dict:
        ext = os.path.splitext(name)[1].lower() or ".mp3"
        path = f"/tmp/bridge-voice-{uuid.uuid4().hex}{ext}"
        with open(path, "wb") as f:
            f.write(data)
        try:
            res = self.run_job(lambda: send.send_voice(chat, path, True, log=log))
        finally:
            os.unlink(path)
        if res.get("sent"):
            self.recent_sent.append((chat_key(chat), "（语音）", time.time()))
        return res

    def send_image(self, chat: str, data: bytes, name: str) -> dict:
        ext = os.path.splitext(name)[1].lower() or ".png"
        path = f"/tmp/bridge-send-{uuid.uuid4().hex}{ext}"
        with open(path, "wb") as f:
            f.write(data)
        try:
            res = self.run_job(lambda: send.send_image(chat, path, True, log=log))
        finally:
            os.unlink(path)
        if res.get("sent"):
            self.recent_sent.append((chat_key(chat), "图片", time.time()))
        return res

    def read_contacts(self) -> dict:
        def job():
            with wx.ui_lock():
                res = contacts.read_contacts(log=log)
            res["me"] = self.me.get("name", "")   # the bot's own nickname, to leave it out
            return res
        return self.run_job(job)

    # ---- watch list from the brain (editable on the phone)

    def sync_watch_forever(self, static: list[str]) -> None:
        """Every 15 s ask the brain which chats to open. "all" while an owner-binding code
        is active, so the binding message is seen in whatever chat it arrives."""
        last: object = _NOT_YET  # not None: None means "all chats", and must be applied too
        while True:
            if BRAIN_URL:
                try:
                    req = urllib.request.Request(BRAIN_URL + "/watch", headers={"X-Bot-Token": TOKEN})
                    with urllib.request.urlopen(req, timeout=10) as r:
                        data = json.loads(r.read() or b"{}")
                    if data.get("all"):
                        new = None
                    else:
                        new = {chat_key(c) for c in list(data.get("chats", [])) + static}
                    if new != last:
                        self.only = new
                        last = new
                        log(f"watching {'all chats' if new is None else sorted(new)}")
                except (urllib.error.URLError, OSError, ValueError):
                    pass  # keep the current list
            time.sleep(15)

    # ---- forwarding to the brain

    def forward_forever(self) -> None:
        delay = 1.0
        pending: dict | None = None
        while True:
            if pending is None:
                pending = self.outbox.get()
            if not BRAIN_URL:
                pending = None
                continue
            try:
                req = urllib.request.Request(
                    BRAIN_URL + "/event", data=json.dumps(pending, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Bot-Token": TOKEN}, method="POST")
                with urllib.request.urlopen(req, timeout=10) as r:
                    r.read()
                pending, delay = None, 1.0
            except (urllib.error.URLError, OSError) as e:
                log(f"brain not reachable ({e}); retrying in {delay:.0f}s")
                time.sleep(delay)
                delay = min(delay * 2, 30)


def make_handler(bridge: Bridge):
    class Handler(BaseHTTPRequestHandler):
        server_version = "wechat-bridge/1"

        def log_message(self, fmt, *args):  # quiet default access log
            pass

        def _reply(self, code: int, obj: dict | None = None, body: bytes | None = None,
                   ctype: str = "application/json") -> None:
            data = body if body is not None else json.dumps(obj or {}, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorized(self) -> bool:
            given = (self.headers.get("X-Bot-Token") or "").encode()
            if TOKEN and hmac.compare_digest(given, TOKEN.encode()):
                return True
            self._reply(401, {"ok": False, "error": "bad token"})
            return False

        def do_GET(self):
            if not self._authorized():
                return
            if self.path == "/health":
                self._reply(200, {"ok": True, "state": bridge.state, "outbox": bridge.outbox.qsize(),
                                  "jobs": bridge.jobs.qsize()})
            elif self.path == "/contacts":
                res = bridge.read_contacts()
                log(f"contacts: {res.get('error') or str(len(res.get('friends', []))) + ' friends'}")
                self._reply(200 if res.get("ok") else 500, res)
            elif self.path.startswith("/media/"):
                name = os.path.basename(urllib.parse.unquote(self.path[len("/media/"):]))
                path = os.path.join(MEDIA_DIR, name)
                if not name or not os.path.isfile(path):
                    self._reply(404, {"ok": False, "error": "no such media"})
                    return
                with open(path, "rb") as f:
                    self._reply(200, body=f.read(), ctype="application/octet-stream")
            else:
                self._reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if not self._authorized():
                return
            if self.path != "/send":
                self._reply(404, {"ok": False, "error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self._reply(400, {"ok": False, "error": "bad json"})
                return
            chat = (req.get("chat") or "").strip()
            if not chat:
                self._reply(400, {"ok": False, "error": "chat is required"})
                return
            if req.get("text"):
                res = bridge.send_text(chat, req["text"])
            elif req.get("imageBase64") or req.get("voiceBase64"):
                try:
                    data = base64.b64decode(req.get("imageBase64") or req.get("voiceBase64"))
                except ValueError:
                    self._reply(400, {"ok": False, "error": "bad base64"})
                    return
                if req.get("voiceBase64"):
                    res = bridge.send_voice(chat, data, req.get("voiceName") or "voice.mp3")
                else:
                    res = bridge.send_image(chat, data, req.get("imageName") or "image.png")
            else:
                self._reply(400, {"ok": False, "error": "text, imageBase64 or voiceBase64 is required"})
                return
            log(f"send to {chat!r}: {json.dumps(res, ensure_ascii=False)}")
            self._reply(200 if res.get("ok") else 500, res)

    return Handler


def main() -> int:
    only = [c.strip() for c in os.environ.get("WX_WATCH_CHATS", "").split(",") if c.strip()]
    bridge = Bridge(only or None)
    host = "0.0.0.0" if TOKEN else "127.0.0.1"
    if not TOKEN:
        log("BRIDGE_TOKEN is not set: HTTP API only on 127.0.0.1 and every request is refused")
    server = ThreadingHTTPServer((host, PORT), make_handler(bridge))
    threading.Thread(target=server.serve_forever, daemon=True, name="http").start()
    threading.Thread(target=bridge.forward_forever, daemon=True, name="forward").start()
    threading.Thread(target=bridge.sync_watch_forever, args=(only,), daemon=True, name="watchlist").start()
    log(f"listening on {host}:{PORT}; brain={BRAIN_URL or '(none)'}; watching={only or 'all chats'}")
    try:
        bridge.run()
    except KeyboardInterrupt:
        pass
    except wx.WxError as e:
        log(f"fatal: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
