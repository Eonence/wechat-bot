"""Requests in the "openai" API format (POST <LLM_BASE_URL>/chat/completions), which most model
providers and local servers offer. llm.py builds everything in its own block format; this module
converts it, runs the tool rounds and returns the same (text, info) as the other format.
"""

from __future__ import annotations

import base64
import io
import json
import re
import time
import urllib.error
import urllib.request

import web


class APIError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


# Learnt at run time, per process: what this provider doesn't accept.
_no_vision = False          # images and PDFs rejected -> send text placeholders
_system_first_only = False  # a system message after the first one rejected -> fold into the user turn


def _post(base_url: str, api_key: str, proxy: str, body: dict, timeout: float = 180) -> dict:
    req = urllib.request.Request(f"{base_url.rstrip('/')}/chat/completions",
                                 data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"})
    handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})] if proxy else []
    opener = urllib.request.build_opener(*handlers)
    for attempt in range(3):
        try:
            with opener.open(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            detail = e.read()[:600].decode("utf-8", "replace")
            try:
                err = json.loads(detail).get("error") or {}
                detail = err.get("message") if isinstance(err, dict) else str(err) or detail
            except ValueError:
                pass
            if e.code in (429, 500, 502, 503, 504, 529) and attempt < 2:
                time.sleep(float(e.headers.get("Retry-After") or 0) or 2 * (attempt + 1))
                continue
            raise APIError(detail or f"HTTP {e.code}", e.code) from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            if attempt < 2 and not isinstance(e, ValueError):
                time.sleep(2 * (attempt + 1))
                continue
            raise APIError(f"连不上大模型接口：{getattr(e, 'reason', e)}") from e
    raise APIError("连不上大模型接口")


# ---------------------------------------------------------------- conversion

def _pdf_text(data_b64: str) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(base64.b64decode(data_b64)))
        return "\n".join((p.extract_text() or "") for p in reader.pages[:50]).strip()
    except Exception:  # noqa: BLE001 - pypdf missing or unreadable file
        return ""


def _parts(blocks: list[dict]) -> list[dict]:
    parts = []
    for b in blocks:
        t = b.get("type")
        if t == "text":
            parts.append({"type": "text", "text": b["text"]})
        elif t == "image":
            if _no_vision:
                parts.append({"type": "text", "text": "（图片：当前用的模型看不了图片）"})
            else:
                src = b["source"]
                parts.append({"type": "image_url",
                              "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
        elif t == "document":
            src, title = b.get("source") or {}, b.get("title") or "文件"
            if src.get("type") == "text":
                parts.append({"type": "text", "text": f"【文件「{title}」的内容】\n{src.get('data', '')}"})
            else:
                text = _pdf_text(src.get("data", ""))
                parts.append({"type": "text", "text": f"【文件「{title}」的内容】\n{text}" if text
                              else f"（文件「{title}」是 PDF，读不出文字）"})
    return parts


def _content(parts: list[dict]):
    """Plain string when there is only text: some providers accept nothing else."""
    if all(p["type"] == "text" for p in parts):
        return "\n".join(p["text"] for p in parts)
    return parts


def convert(system: str, messages: list[dict], situation: str) -> list[dict]:
    out = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            out.append({"role": "assistant",
                        "content": "\n".join(b.get("text", "") for b in m["content"] if b.get("type") == "text")})
        else:
            out.append({"role": "user", "content": _content(_parts(m["content"]))})
    if situation:
        if not _system_first_only:
            out.append({"role": "system", "content": situation})
        elif out[-1]["role"] == "user":
            last = out[-1]["content"]
            note = f"\n\n【系统说明，不是对方说的话】\n{situation}"
            out[-1]["content"] = last + note if isinstance(last, str) else last + [{"type": "text", "text": note}]
        else:
            out.append({"role": "user", "content": f"【系统说明】\n{situation}"})
    return out


def _tools(tool_defs: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                              "parameters": t.get("input_schema") or {"type": "object"}}}
            for t in tool_defs]


THINK = re.compile(r"<think>.*?</think>", re.S)


def _text(msg: dict) -> str:
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return THINK.sub("", content).strip()


def _media(messages: list[dict]) -> bool:
    return any(b.get("type") in ("image", "document") for m in messages for b in m["content"]
               if isinstance(b, dict))


# ---------------------------------------------------------------- requests

def reply(cfg: dict, system: str, messages: list[dict], situation: str, tool_defs: list[dict],
          run_tool, web_on: bool, max_steps: int) -> tuple[str, dict]:
    """cfg: base_url, api_key, model, proxy. Same contract as llm.reply()."""
    global _no_vision, _system_first_only
    own = tool_defs if run_tool is not None else []
    web_defs = web.tool_defs() if web_on else []
    tools = _tools(web_defs + own)
    started = time.time()
    totals = {"in": 0, "out": 0, "cacheRead": 0, "webSearches": 0, "webFetches": 0}
    calls: list[str] = []
    for retry in range(3):
        msgs = convert(system, messages, situation)
        try:
            data = None
            for _ in range(max_steps):
                body = {"model": cfg["model"], "messages": msgs}
                if tools:
                    body["tools"] = tools
                data = _post(cfg["base_url"], cfg["api_key"], cfg["proxy"], body)
                u = data.get("usage") or {}
                totals["in"] += u.get("prompt_tokens") or 0
                totals["out"] += u.get("completion_tokens") or 0
                totals["cacheRead"] += (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    break
                assistant = {"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls}
                if msg.get("reasoning_content"):
                    assistant["reasoning_content"] = msg["reasoning_content"]
                msgs.append(assistant)
                for call in tool_calls:
                    fn = call.get("function") or {}
                    name = fn.get("name", "")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except ValueError:
                        out, is_error = json.dumps({"error": "参数不是合法的 JSON"}, ensure_ascii=False), True
                    else:
                        if name in web.NAMES and web_on:
                            out, is_error = web.run(name, args)
                            totals["webSearches" if name == "web_search" else "webFetches"] += 1
                        elif run_tool is not None and any(t["name"] == name for t in own):
                            out, is_error = run_tool(name, args)
                            calls.append(name + ("!" if is_error else ""))
                        else:
                            out, is_error = json.dumps({"error": f"没有 {name} 这个工具"}, ensure_ascii=False), True
                    msgs.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": out})
            else:
                raise APIError(f"工具调用超过 {max_steps} 轮，放弃这次回复")
            break
        except APIError as e:
            text = str(e).lower()
            if e.status == 400 and not _no_vision and _media(messages) and retry < 2:
                _no_vision = True                      # text-only model: try again without pictures
                continue
            if e.status == 400 and not _system_first_only and "system" in text and retry < 2:
                _system_first_only = True              # only one system message allowed
                continue
            raise
    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    info = {"model": data.get("model") or cfg["model"], "stop": choice.get("finish_reason"),
            "seconds": round(time.time() - started, 1),
            **{k: v for k, v in totals.items() if v or k in ("in", "out")}}
    if calls:
        info["tools"] = calls
    text = _text(msg)
    if choice.get("finish_reason") == "content_filter" and not text:
        return "这个问题我没法回答。", info
    if not text:
        raise APIError("模型没有给出文字回复")
    return text, info


def complete(cfg: dict, system: str, text: str, json_schema: dict | None = None) -> str:
    """One plain request (no tools). With json_schema: ask for JSON matching it and return the JSON text."""
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": text}]
    body = {"model": cfg["model"], "messages": msgs}
    if json_schema is not None:
        msgs[0]["content"] = (system + "\n\n只输出一个 JSON 对象，不要任何别的文字，格式符合这个 JSON Schema：\n"
                              + json.dumps(json_schema, ensure_ascii=False))
        body["response_format"] = {"type": "json_object"}
    try:
        data = _post(cfg["base_url"], cfg["api_key"], cfg["proxy"], body)
    except APIError as e:
        if json_schema is None or e.status != 400:
            raise
        body.pop("response_format")              # provider without JSON mode
        data = _post(cfg["base_url"], cfg["api_key"], cfg["proxy"], body)
    out = _text((data.get("choices") or [{}])[0].get("message") or {})
    if json_schema is not None:
        start, end = out.find("{"), out.rfind("}")
        out = out[start:end + 1] if start >= 0 and end > start else out
    return out
