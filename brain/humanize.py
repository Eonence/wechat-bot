"""Human-like pacing for what the bot sends, to keep the account's behaviour ordinary.

What a server can observe of a desktop client is mostly timing and volume: how fast
replies come, how regular they are, how many messages per hour, activity at 4 am.
So the bot:

* waits roughly as long as a person would need to read the message and type the
  answer (with randomness), instead of answering in a fixed few seconds;
* never sends more than BOT_MAX_PER_MIN / _PER_HOUR / _PER_DAY messages in total;
* does not answer other people during quiet hours (BOT_QUIET_HOURS, e.g. "00:30-07:30");
  their messages are answered after the quiet hours end. The owner chat and
  reminders the user set are not affected.

None of this makes automation allowed or a ban impossible; it only avoids the
patterns that look least like a person.
"""

from __future__ import annotations

import collections
import os
import random
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo(os.environ.get("TZ", "Asia/Shanghai"))
MAX_PER_MIN = int(os.environ.get("BOT_MAX_PER_MIN", "8"))
MAX_PER_HOUR = int(os.environ.get("BOT_MAX_PER_HOUR", "80"))
MAX_PER_DAY = int(os.environ.get("BOT_MAX_PER_DAY", "400"))
QUIET_HOURS = os.environ.get("BOT_QUIET_HOURS", "").strip()   # "HH:MM-HH:MM", local time; empty = off
HUMANIZE = os.environ.get("BOT_HUMANIZE", "1") != "0"

# Kept short on purpose: the time the model takes already counts, so in practice only
# very quick answers get held back a little. (Typing at real speed was too slow to use.)
READ_CHARS_PER_SEC = 30.0
TYPE_CHARS_PER_SEC = (15.0, 25.0)
MAX_READ_SEC = 3.0
MAX_TYPING_SEC = 5.0
MIN_TOTAL_SEC = 2.5


def reply_delay(incoming_chars: int, reply_chars: int, elapsed: float) -> float:
    """Seconds still to wait before sending, given `elapsed` seconds since the message arrived."""
    if not HUMANIZE:
        return 0.0
    read = min(MAX_READ_SEC, 0.5 + incoming_chars / READ_CHARS_PER_SEC)
    typing = min(MAX_TYPING_SEC, reply_chars / random.uniform(*TYPE_CHARS_PER_SEC))
    pause = random.uniform(0.3, 1.2)
    total = max(MIN_TOTAL_SEC, read + typing + pause)
    return max(0.0, total - elapsed)


class RateLimiter:
    """Sliding windows over every message the account sends (replies and reminders)."""

    def __init__(self) -> None:
        self.sent: collections.deque[float] = collections.deque()
        self.lock = threading.Lock()

    def _prune(self, now: float) -> None:
        while self.sent and now - self.sent[0] > 86400:
            self.sent.popleft()

    def wait_time(self) -> float:
        """Seconds until one more message fits in every window (0 = now)."""
        now = time.time()
        with self.lock:
            self._prune(now)
            waits = [0.0]
            for limit, window in ((MAX_PER_MIN, 60), (MAX_PER_HOUR, 3600), (MAX_PER_DAY, 86400)):
                recent = [t for t in self.sent if now - t < window]
                if len(recent) >= limit:
                    waits.append(recent[-limit] + window - now)
            return max(waits)

    def record(self) -> None:
        with self.lock:
            self.sent.append(time.time())

    def counts(self) -> dict:
        now = time.time()
        with self.lock:
            return {"minute": sum(now - t < 60 for t in self.sent),
                    "hour": sum(now - t < 3600 for t in self.sent),
                    "day": sum(now - t < 86400 for t in self.sent)}


def _parse_hm(s: str) -> tuple[int, int]:
    h, m = s.strip().split(":")
    return int(h), int(m)


def quiet_until(now: datetime | None = None) -> datetime | None:
    """End of the current quiet period, or None if we are not in one."""
    if not QUIET_HOURS or "-" not in QUIET_HOURS:
        return None
    now = now or datetime.now(TZ)
    try:
        (sh, sm), (eh, em) = (_parse_hm(p) for p in QUIET_HOURS.split("-", 1))
    except ValueError:
        return None
    start = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
    end = now.replace(hour=eh, minute=em, second=0, microsecond=0)
    if start <= end:                       # e.g. 13:00-14:00
        return end if start <= now < end else None
    if now >= start:                       # e.g. 23:30-07:30, before midnight
        return end + timedelta(days=1)
    return end if now < end else None      # after midnight


def wake_time(end: datetime) -> float:
    """When to answer messages held back by quiet hours: shortly after they end, spread out."""
    return end.timestamp() + random.uniform(60, 25 * 60)
