"""The bot account's WeChat address book, for the phone app's pickers.

The bridge reads 通讯录 (friends and the groups saved to contacts; bot/contacts.py).
That takes the WeChat window for a few seconds, so it runs when the phone asks
("同步通讯录") and on its own once every SYNC_HOURS. Stored in brain.db under the
setting "contacts": {"friends": [...], "groups": [...], "ts": <unix time>}.

Groups that were never saved to contacts don't appear in 通讯录; those come from
the chat history instead (any group the bot has seen a message in).
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request

import db

BRIDGE_URL = os.environ.get("BRIDGE_URL", "http://wechat:8700").rstrip("/")
TOKEN = os.environ.get("BRIDGE_TOKEN", "")
SYNC_HOURS = float(os.environ.get("BOT_CONTACTS_SYNC_HOURS", "12"))
HIDDEN = {"微信团队"}          # service accounts that are listed under 联系人
_sync_lock = threading.Lock()


def cached() -> dict:
    return db.get_setting("contacts", {"friends": [], "groups": [], "ts": 0})


def syncing() -> bool:
    return _sync_lock.locked()


def sync(log=lambda m: None) -> dict:
    """Ask the bridge to read 通讯录 now. Returns the stored result (raises on failure)."""
    if not _sync_lock.acquire(blocking=False):
        raise RuntimeError("正在同步通讯录，稍等一下")
    try:
        req = urllib.request.Request(f"{BRIDGE_URL}/contacts", headers={"X-Bot-Token": TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=150) as r:
                res = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                res = json.loads(e.read() or b"{}")
            except ValueError:
                res = {"ok": False, "error": f"HTTP {e.code}"}
        except (urllib.error.URLError, OSError) as e:
            res = {"ok": False, "error": str(e)}
        if not res.get("ok"):
            raise RuntimeError(f"读取微信通讯录失败：{res.get('error') or '未知错误'}")
        me = res.get("me") or ""
        data = {"friends": [n for n in res.get("friends", []) if n and n != me and n not in HIDDEN],
                "groups": [n for n in res.get("groups", []) if n], "me": me, "ts": time.time()}
        db.set_setting("contacts", data)
        log(f"contacts synced: {len(data['friends'])} friends, {len(data['groups'])} saved groups")
        return data
    finally:
        _sync_lock.release()


def worker(log) -> None:
    """Re-read 通讯录 every SYNC_HOURS (first time a minute after start if never synced)."""
    time.sleep(60)
    while True:
        age = time.time() - cached().get("ts", 0)
        if SYNC_HOURS > 0 and age > SYNC_HOURS * 3600:
            try:
                sync(log)
            except Exception as e:  # noqa: BLE001 - try again later
                log(f"contacts sync failed: {e}")
        time.sleep(600)
