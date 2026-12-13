"""Virtual microphone helpers (PulseAudio inside the container).

Audio played into the `bot_tts` sink comes out of the `bot_mic` source, which is
WeChat's default microphone. To send a voice message the bot holds WeChat's
record key, plays the TTS file with play_into_mic(), then releases the key.

    python3 /opt/bot/audio.py status          # devices + whether WeChat is connected
    python3 /opt/bot/audio.py test            # play a tone, record it from bot_mic, compare
    python3 /opt/bot/audio.py play file.wav   # play a file into the microphone
"""

from __future__ import annotations

import array
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import wave

TTS_SINK = "bot_tts"
MIC_SOURCE = "bot_mic"


class AudioError(RuntimeError):
    pass


def _pactl(*args: str) -> str:
    res = subprocess.run(["pactl", *args], capture_output=True, text=True, timeout=10)
    if res.returncode != 0:
        raise AudioError(f"pactl {' '.join(args)}: {res.stderr.strip() or 'failed'}")
    return res.stdout


def status() -> dict:
    try:
        _pactl("info")
    except (AudioError, FileNotFoundError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": f"PulseAudio not reachable: {e}"}
    sinks = [line.split("\t")[1] for line in _pactl("list", "short", "sinks").splitlines() if "\t" in line]
    sources = [line.split("\t")[1] for line in _pactl("list", "short", "sources").splitlines() if "\t" in line]
    clients = []
    for block in _pactl("list", "clients").split("\n\n"):
        name = binary = ""
        for line in block.splitlines():
            line = line.strip()
            if line.startswith("application.name = "):
                name = line.split("=", 1)[1].strip().strip('"')
            elif line.startswith("application.process.binary = "):
                binary = line.split("=", 1)[1].strip().strip('"')
        if name or binary:
            clients.append(binary or name)
    return {
        "ok": TTS_SINK in sinks and MIC_SOURCE in sources,
        "defaultSink": _pactl("get-default-sink").strip(),
        "defaultSource": _pactl("get-default-source").strip(),
        "sinks": sinks,
        "sources": sources,
        "clients": clients,
        "wechatConnected": any("wechat" in c.lower() for c in clients),
    }


def wav_seconds(path: str) -> float:
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def play_into_mic(path: str, timeout: float | None = None) -> float:
    """Play a wav file into the virtual microphone; blocks until playback ends."""
    seconds = wav_seconds(path)
    limit = timeout if timeout is not None else seconds + 10
    res = subprocess.run(["paplay", f"--device={TTS_SINK}", path],
                         capture_output=True, text=True, timeout=limit)
    if res.returncode != 0:
        raise AudioError(f"paplay failed: {res.stderr.strip()}")
    return seconds


def make_tone(path: str, seconds: float = 1.0, freq: float = 440.0, rate: int = 48000) -> None:
    samples = array.array("h", (
        int(12000 * math.sin(2 * math.pi * freq * i / rate)) for i in range(int(seconds * rate))
    ))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())


def loopback_test(freq: float = 440.0) -> dict:
    """Play a tone into bot_tts while recording bot_mic; check level and pitch."""
    rate = 16000
    with tempfile.TemporaryDirectory() as tmp:
        tone = os.path.join(tmp, "tone.wav")
        raw = os.path.join(tmp, "rec.raw")
        make_tone(tone, 1.0, freq)
        with open(raw, "wb") as out:
            rec = subprocess.Popen(
                ["parecord", "--raw", f"--device={MIC_SOURCE}", "--format=s16le",
                 f"--rate={rate}", "--channels=1", "--latency-msec=50"],
                stdout=out, stderr=subprocess.PIPE)
            time.sleep(0.5)
            play_into_mic(tone)
            time.sleep(0.5)
            rec.terminate()
            rec.wait(timeout=5)
        data = array.array("h")
        with open(raw, "rb") as f:
            data.frombytes(f.read())
    if not data:
        return {"ok": False, "error": "recorded nothing from bot_mic"}
    # Analyse 20 ms windows; keep the loud ones (the tone).
    win = rate // 50
    loud = []
    for i in range(0, len(data) - win, win):
        chunk = data[i:i + win]
        rms = math.sqrt(sum(s * s for s in chunk) / win)
        if rms > 500:
            loud.append(chunk)
    tone_seconds = len(loud) * win / rate
    crossings = sum(
        1 for chunk in loud for a, b in zip(chunk, chunk[1:]) if (a < 0) != (b < 0)
    )
    measured = crossings / 2 / tone_seconds if tone_seconds else 0.0
    return {
        "ok": 0.8 <= tone_seconds <= 1.2 and abs(measured - freq) < 15,
        "recordedSeconds": round(len(data) / rate, 2),
        "toneSeconds": round(tone_seconds, 2),
        "expectedHz": freq,
        "measuredHz": round(measured, 1),
    }


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    try:
        if cmd == "status":
            result = status()
        elif cmd == "test":
            result = loopback_test()
        elif cmd == "play" and len(argv) > 2:
            result = {"ok": True, "seconds": play_into_mic(argv[2])}
        else:
            print(__doc__)
            return 2
    except (AudioError, subprocess.TimeoutExpired, FileNotFoundError, wave.Error) as e:
        result = {"ok": False, "error": str(e)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
