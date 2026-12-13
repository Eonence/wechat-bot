"""Send a text message or a picture to one chat through the real WeChat UI.

    python3 /opt/bot/send.py --chat 文件传输助手 --text "hello"              # dry run
    python3 /opt/bot/send.py --chat 文件传输助手 --text "hello" --confirm    # really send
    python3 /opt/bot/send.py --chat 文件传输助手 --image /tmp/a.png --confirm

Flow: open the chat -> click the input box -> paste via the clipboard -> verify
the draft -> Enter -> verify the message appears in the list. Any mismatch
aborts before sending. Holds the UI lock so the watcher cannot switch chats
in the middle.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, "/opt/bot")
import wxlinux as wx  # noqa: E402
from wxview import View, norm, open_chat  # noqa: E402

OBJECT_CHAR = "￼"  # what the composer's text shows for a pasted picture
IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".bmp": "image/bmp", ".webp": "image/webp"}


def _paste_image(path: str) -> None:
    mime = IMAGE_MIME.get(os.path.splitext(path)[1].lower())
    if mime is None:
        raise wx.WxError(f"unsupported picture type: {path}")
    with open(path, "rb") as f:
        res = subprocess.run(["xclip", "-selection", "clipboard", "-t", mime, "-i"],
                             stdin=f, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    if res.returncode != 0:
        raise wx.WxError(f"xclip failed with exit code {res.returncode}")
    time.sleep(0.1)
    wx.key("ctrl+v", pause=0.6)


def _send(chat: str, paste, expect_draft: str, expect_row: str, confirm: bool,
          verify_timeout: float, log) -> dict:
    result = {"ok": False, "chat": chat, "sent": False}
    try:
        with wx.ui_lock():
            v = open_chat(chat, log)
            ed = v.composer()
            if ed is None:
                raise wx.WxError("this chat has no input box")
            log(f"composer: {ed}")
            draft = ed.text()
            if draft.strip():
                raise wx.WxError(f"input box already has a draft ({len(draft)} chars); refusing to overwrite")
            before = v.messages()

            wx.click(*ed.center)
            paste()
            time.sleep(0.3)
            got = View().composer().text()
            if norm(got) != norm(expect_draft):
                if got.strip():
                    wx.key("ctrl+a")
                    wx.key("Delete")
                raise wx.WxError(f"draft mismatch after paste: {got[:60]!r}")
            result["draftVerified"] = True

            if not confirm:
                wx.key("ctrl+a")
                wx.key("Delete")
                result.update(ok=True, dryRun=True)
                return result

            wx.key("Return", pause=0.5)
            if View().composer().text().strip():
                btn = View().send_button()
                if btn is None:
                    raise wx.WxError("Enter did not send and no send button found")
                log(f"Enter did not send; clicking {btn}")
                wx.click(*btn.center, pause=0.5)
            deadline = time.time() + verify_timeout
            appeared = False
            while time.time() < deadline:
                after = View().messages()
                if after != before and any(norm(expect_row) in norm(m) for m in after[-3:]):
                    appeared = True
                    break
                time.sleep(0.3)
            result.update(ok=True, sent=True, verifiedInList=appeared)
    except wx.WxError as e:
        result["error"] = str(e)
    return result


def send_text(chat: str, text: str, confirm: bool, verify_timeout: float = 5.0,
              log=lambda m: None) -> dict:
    return _send(chat, lambda: wx.paste_text(text), text, text, confirm, verify_timeout, log)


def send_image(chat: str, path: str, confirm: bool, verify_timeout: float = 8.0,
               log=lambda m: None) -> dict:
    if not os.path.isfile(path):
        return {"ok": False, "chat": chat, "sent": False, "error": f"no such file: {path}"}
    return _send(chat, lambda: _paste_image(path), OBJECT_CHAR, "图片", confirm, verify_timeout, log)


VOICE_ROW = re.compile(r'^语音\d+"秒')


def _button(v: View, name: str):
    hits = [n for n in v.nodes if n.role == "push button" and n.name == name and n.w > 0]
    return max(hits, key=lambda n: n.y) if hits else None


def send_voice(chat: str, path: str, confirm: bool, verify_timeout: float = 10.0,
               log=lambda m: None) -> dict:
    """Send an audio file as a WeChat voice message.

    WeChat 4.1.13: clicking 发语音 starts recording at once (from the default
    PulseAudio source, our virtual mic bot_mic) and shows 取消 / 发送语音. So:
    click 发语音 -> play the file into bot_tts (= bot_mic) -> click 发送语音.
    """
    result = {"ok": False, "chat": chat, "sent": False}
    if not os.path.isfile(path):
        result["error"] = f"no such file: {path}"
        return result
    try:
        with wx.ui_lock():
            v = open_chat(chat, log)
            start = _button(v, "发语音")
            if start is None:
                raise wx.WxError("no 发语音 button in this chat")
            before = v.messages()
            wx.click(*start.center, pause=0.6)
            v = View()
            send_btn, cancel_btn = _button(v, "发送语音"), _button(v, "取消")
            if send_btn is None or cancel_btn is None:
                raise wx.WxError("recording did not start (no 发送语音 / 取消 buttons)")
            if not confirm:
                wx.click(*cancel_btn.center, pause=0.5)
                result.update(ok=True, dryRun=True)
                return result
            try:
                res = subprocess.run(["paplay", "--device=bot_tts", path],
                                     capture_output=True, timeout=75)
                if res.returncode != 0:
                    raise wx.WxError(f"paplay failed: {res.stderr.decode(errors='replace').strip()}")
            except (wx.WxError, subprocess.TimeoutExpired):
                wx.click(*cancel_btn.center, pause=0.5)  # never send a broken recording
                raise
            time.sleep(0.4)  # let the tail reach the recorder
            send_btn = _button(View(), "发送语音")
            if send_btn is None:
                raise wx.WxError("发送语音 button disappeared (recording stopped early?)")
            wx.click(*send_btn.center, pause=0.8)
            deadline = time.time() + verify_timeout
            appeared = False
            while time.time() < deadline:
                after = View().messages()
                if after != before and any(VOICE_ROW.match(m) for m in after[-2:]):
                    appeared = True
                    break
                time.sleep(0.4)
            result.update(ok=True, sent=True, verifiedInList=appeared)
    except wx.WxError as e:
        result["error"] = str(e)
    return result


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--chat", required=True)
    what = p.add_mutually_exclusive_group(required=True)
    what.add_argument("--text")
    what.add_argument("--image", help="path of a png/jpg/gif/bmp/webp file")
    what.add_argument("--voice", help="audio file (mp3/wav/ogg/flac) to send as a voice message")
    p.add_argument("--confirm", action="store_true", help="really press send (default: dry run)")
    p.add_argument("--verify-timeout", type=float, default=None)
    p.add_argument("--quiet", action="store_true")
    args = p.parse_args()
    log = (lambda *_: None) if args.quiet else (lambda m: print(f"[send] {m}", file=sys.stderr))
    kw = {"log": log}
    if args.verify_timeout is not None:
        kw["verify_timeout"] = args.verify_timeout
    if args.text is not None:
        result = send_text(args.chat, args.text, args.confirm, **kw)
    elif args.voice is not None:
        result = send_voice(args.chat, args.voice, args.confirm, **kw)
    else:
        result = send_image(args.chat, args.image, args.confirm, **kw)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
