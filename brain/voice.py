"""Text-to-speech for WeChat voice messages, through whatever speech API you configure.

Two common request formats (TTS_FORMAT):

  speech           POST <TTS_API_URL>/audio/speech      Authorization: Bearer <TTS_API_KEY>
                   {"model", "voice", "input", "instructions", "response_format": "mp3"}
  text-to-speech   POST <TTS_API_URL>/text-to-speech/<TTS_VOICE>?output_format=mp3
                   header xi-api-key: <TTS_API_KEY>;  {"text", "model_id", "language_code", "instructions"}

Both return the audio bytes. Usage is counted locally in characters and capped by
BOT_VOICE_DAILY_CHARS; above it the bot answers in text instead.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

API_URL = os.environ.get("TTS_API_URL", "").strip().rstrip("/")
API_KEY = os.environ.get("TTS_API_KEY", "").strip()
VOICE = (os.environ.get("TTS_VOICE") or os.environ.get("BOT_VOICE_ID") or "").strip()
MODEL = os.environ.get("TTS_MODEL", "").strip()
FORMAT = (os.environ.get("TTS_FORMAT") or "speech").strip().lower()
PROXY = os.environ.get("TTS_PROXY", "").strip()
# Older installs counted "credits" (about 5 Chinese characters each).
DAILY_CHARS = float(os.environ.get("BOT_VOICE_DAILY_CHARS")
                    or float(os.environ.get("BOT_VOICE_DAILY_CREDITS") or 400) * 5)
INSTRUCTIONS = os.environ.get("BOT_VOICE_INSTRUCTIONS") or "语气俏皮轻快，带着笑意，亲切自然，像在和熟悉的朋友聊天"
MAX_CHARS = 300   # longer replies go out as text
DATA_DIR = os.environ.get("BRAIN_DATA", "/data")
USAGE_FILE = os.path.join(DATA_DIR, "voice_usage.json")
TZ = ZoneInfo(os.environ.get("TZ", "Asia/Shanghai"))
_lock = threading.Lock()

CJK = re.compile(r"[぀-ヿ㐀-䶿一-鿿가-힯豈-﫿]")


class VoiceError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(API_URL and API_KEY and VOICE)


def _today() -> str:
    return datetime.now(TZ).strftime("%Y-%m-%d")


def used_today() -> float:
    try:
        with open(USAGE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return float(data.get(_today(), 0))
    except (OSError, ValueError):
        return 0.0


def _add_usage(chars: float) -> None:
    with _lock:
        try:
            with open(USAGE_FILE, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        today = _today()
        data = {k: v for k, v in data.items() if k >= today[:8]}  # keep this month
        data[today] = float(data.get(today, 0)) + chars
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(USAGE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)


def speakable(text: str) -> str:
    """Strip what should not be read aloud: links, emoji, list markers."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", text)
    text = re.sub(r"(?m)^\s*(\d+[.、)]|[-•])\s*", "", text)
    return re.sub(r"\s+", " ", text).strip()


def synthesize(text: str) -> bytes:
    """MP3 bytes for `text`, or VoiceError (not configured, over budget, API error)."""
    if not enabled():
        raise VoiceError("voice is not configured (TTS_API_URL / TTS_API_KEY / TTS_VOICE)")
    text = speakable(text)
    if not text:
        raise VoiceError("nothing to say")
    if len(text) > MAX_CHARS:
        raise VoiceError(f"too long for a voice message ({len(text)} > {MAX_CHARS} chars)")
    if used_today() + len(text) > DAILY_CHARS:
        raise VoiceError(f"daily voice budget reached ({used_today():.0f}/{DAILY_CHARS:.0f} characters)")
    lang = "zh" if len(CJK.findall(text)) * 3 >= len(text) else "en"
    if FORMAT == "text-to-speech":
        body = {"text": text, "language_code": lang, "instructions": INSTRUCTIONS,
                **({"model_id": MODEL} if MODEL else {})}
        url = f"{API_URL}/text-to-speech/{VOICE}?output_format=mp3"
        headers = {"xi-api-key": API_KEY}
    else:
        body = {"input": text, "voice": VOICE, "response_format": "mp3", "instructions": INSTRUCTIONS,
                **({"model": MODEL} if MODEL else {})}
        url = f"{API_URL}/audio/speech"
        headers = {"Authorization": f"Bearer {API_KEY}"}
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={**headers, "Content-Type": "application/json"})
    opener = urllib.request.build_opener(*([urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})]
                                           if PROXY else []))
    for attempt in range(3):
        try:
            with opener.open(req, timeout=90) as r:
                audio = r.read()
            break
        except urllib.error.HTTPError as e:
            detail = e.read()[:200].decode("utf-8", "replace")
            if e.code in (429, 503) and attempt < 2:  # concurrency / capacity: back off and retry
                time.sleep(float(e.headers.get("Retry-After") or 2 * (attempt + 1)))
                continue
            raise VoiceError(f"speech API HTTP {e.code}: {detail}") from e
        except (urllib.error.URLError, OSError) as e:
            raise VoiceError(f"speech API not reachable: {e}") from e
    if len(audio) < 1000:
        raise VoiceError("speech API returned no audio")
    _add_usage(len(text))
    return audio
