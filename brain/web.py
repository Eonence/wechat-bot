"""Web search and page reading for models that don't bring their own (the "openai" API format).

web_search asks a SearXNG instance (SEARCH_URL, its JSON API must be enabled); without one the
model can still open pages it knows the address of. web_fetch only opens public addresses: no
private, loopback or link-local IPs, so a chat message can't make the bot read the home
network or the other containers. It honours robots.txt.
"""

from __future__ import annotations

import gzip
import html
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser

SEARCH_URL = os.environ.get("SEARCH_URL", "").rstrip("/")
PROXY = os.environ.get("LLM_PROXY") or os.environ.get("ANTHROPIC_PROXY", "")
UA = "Mozilla/5.0 (compatible; wechat-bot)"
MAX_BYTES = 3_000_000
MAX_CHARS = 20_000
MAX_RESULTS = 8


class WebError(Exception):
    pass


def tool_defs() -> list[dict]:
    defs = []
    if SEARCH_URL:
        defs.append({"name": "web_search",
                     "description": "在网上搜索。query 用简短的关键词；和地点有关时把城市、国家写进去；"
                                    "只想搜某个网站时加 site:域名。返回标题、链接和摘要。",
                     "input_schema": {"type": "object", "properties": {"query": {"type": "string"}},
                                      "required": ["query"], "additionalProperties": False}})
    defs.append({"name": "web_fetch",
                 "description": "打开一个网页（http/https 完整网址），返回页面上的文字（最多约两万字）。",
                 "input_schema": {"type": "object", "properties": {"url": {"type": "string"}},
                                  "required": ["url"], "additionalProperties": False}})
    return defs


NAMES = {"web_search", "web_fetch"}


def run(name: str, args: dict) -> tuple[str, bool]:
    """Execute web_search / web_fetch. Returns (text, is_error)."""
    try:
        if name == "web_search":
            return search(str(args.get("query") or "")), False
        return fetch(str(args.get("url") or "")), False
    except WebError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False), True


# ---------------------------------------------------------------- HTTP

def _opener(follow: bool = True) -> urllib.request.OpenerDirector:
    handlers: list = []
    if PROXY:
        handlers.append(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    if not follow:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        handlers.append(NoRedirect)
    return urllib.request.build_opener(*handlers)


def _read(resp) -> bytes:
    data = resp.read(MAX_BYTES + 1)[:MAX_BYTES]
    if resp.headers.get("Content-Encoding") == "gzip":
        data = gzip.decompress(data)
    return data


def _public(url: str) -> urllib.parse.SplitResult:
    """Parse and check that the URL points at a public internet address."""
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise WebError("只能打开 http / https 网址")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))
    except (socket.gaierror, UnicodeError) as e:
        raise WebError(f"找不到这个网站：{u.hostname}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise WebError("不能打开内网或本机地址")
    return u


_robots: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}
_robots_lock = threading.Lock()


def _allowed(u: urllib.parse.SplitResult) -> bool:
    base = f"{u.scheme}://{u.netloc}"
    with _robots_lock:
        hit = _robots.get(base)
    if hit and time.time() - hit[0] < 3600:
        rp = hit[1]
    else:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA})
            with _opener().open(req, timeout=8) as r:
                rp.parse(_read(r).decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            rp = None if e.code >= 500 else rp   # 4xx: no robots.txt, everything allowed
            if rp is not None:
                rp.parse([])
        except (urllib.error.URLError, OSError, ValueError):
            rp = None
        with _robots_lock:
            _robots[base] = (time.time(), rp)
    return True if rp is None else rp.can_fetch(UA, urllib.parse.urlunsplit(u))


# ---------------------------------------------------------------- search

def search(query: str) -> str:
    if not SEARCH_URL:
        raise WebError("没有配置搜索（SEARCH_URL）")
    if not query.strip():
        raise WebError("query 不能为空")
    url = f"{SEARCH_URL}/search?" + urllib.parse.urlencode({"q": query, "format": "json"})
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(_read(r).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise WebError(f"搜索服务出错：{getattr(e, 'code', '') or e}") from e
    results = []
    for it in (data.get("results") or [])[:MAX_RESULTS]:
        results.append({"title": it.get("title", ""), "url": it.get("url", ""),
                        "snippet": " ".join((it.get("content") or "").split())[:300],
                        **({"date": it["publishedDate"]} if it.get("publishedDate") else {})})
    if not results:
        return json.dumps({"results": [], "note": "没搜到，换个说法或更短的关键词再试"}, ensure_ascii=False)
    return json.dumps({"results": results}, ensure_ascii=False)


# ---------------------------------------------------------------- fetch

class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template", "head"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if not self.skip:
            self.out.append(data)


def html_text(page: str) -> tuple[str, str]:
    p = _Text()
    try:
        p.feed(page)
    except Exception:  # noqa: BLE001 - malformed HTML: fall back to stripping tags
        return "", html.unescape(re.sub(r"<[^>]+>", " ", page))
    text = "".join(p.out)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return " ".join(p.title.split()), text.strip()


def fetch(url: str) -> str:
    for _ in range(5):                       # follow redirects ourselves: every hop is checked
        u = _public(url)
        if not _allowed(u):
            raise WebError("这个网站不允许程序读取这个页面（robots.txt）")
        req = urllib.request.Request(urllib.parse.urlunsplit(u), headers={
            "User-Agent": UA, "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
            "Accept-Encoding": "gzip", "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
        try:
            with _opener(follow=False).open(req, timeout=20) as r:
                ctype = r.headers.get("Content-Type", "")
                data = _read(r)
                charset = r.headers.get_content_charset() or "utf-8"
            break
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                url = urllib.parse.urljoin(urllib.parse.urlunsplit(u), e.headers["Location"])
                continue
            raise WebError(f"网页打不开（HTTP {e.code}）") from e
        except (urllib.error.URLError, OSError) as e:
            raise WebError(f"网页打不开：{getattr(e, 'reason', e)}") from e
    else:
        raise WebError("跳转次数太多")
    if "pdf" in ctype:
        try:
            import io
            from pypdf import PdfReader
            text = "\n".join((pg.extract_text() or "") for pg in PdfReader(io.BytesIO(data)).pages[:30])
            title = ""
        except Exception as e:  # noqa: BLE001
            raise WebError("这是 PDF，读不出文字") from e
    elif "html" in ctype or "xml" in ctype or not ctype:
        page = data.decode(charset, "replace")
        m = re.search(r'<meta[^>]+charset=["\']?([\w-]+)', page[:3000], re.I)
        if m and m.group(1).lower() != charset.lower():
            try:
                page = data.decode(m.group(1), "replace")
            except LookupError:
                pass
        title, text = html_text(page)
    elif ctype.startswith("text/") or "json" in ctype:
        title, text = "", data.decode(charset, "replace")
    else:
        raise WebError(f"不是网页（{ctype.split(';')[0]}）")
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n……（后面还有，太长没附上）"
    return json.dumps({"url": url, "title": title, "text": text or "（页面上没有文字，可能要在浏览器里运行脚本才显示）"},
                      ensure_ascii=False)
