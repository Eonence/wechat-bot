"""Turn pictures and files the bridge copied out of WeChat into content blocks for the model."""

from __future__ import annotations

import base64
import io
import os
import urllib.error
import urllib.parse
import urllib.request

BRIDGE_URL = os.environ.get("BRIDGE_URL", "http://wechat:8700").rstrip("/")
BRIDGE_TOKEN = os.environ.get("BRIDGE_TOKEN", "")
DATA_DIR = os.environ.get("BRAIN_DATA", "/data")
MEDIA_CACHE = os.path.join(DATA_DIR, "media")

MAX_TEXT_CHARS = 150_000
MAX_PDF_BYTES = 30 * 1024 * 1024
IMAGE_LONG_EDGE = 1568          # models scale larger pictures down anyway
IMAGE_MAX_BYTES = 3_500_000
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp"}
TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".log", ".xml", ".html", ".htm", ".yaml", ".yml",
             ".ini", ".conf", ".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".sh", ".sql"}


class MediaError(RuntimeError):
    pass


def fetch(name: str) -> bytes:
    """Bytes of a media file from the bridge (cached locally)."""
    name = os.path.basename(name)
    if not name:
        raise MediaError("empty media name")
    cached = os.path.join(MEDIA_CACHE, name)
    if os.path.isfile(cached):
        with open(cached, "rb") as f:
            return f.read()
    req = urllib.request.Request(f"{BRIDGE_URL}/media/{urllib.parse.quote(name)}",
                                 headers={"X-Bot-Token": BRIDGE_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
    except (urllib.error.URLError, OSError) as e:
        raise MediaError(f"could not fetch {name} from the bridge: {e}") from e
    os.makedirs(MEDIA_CACHE, exist_ok=True)
    with open(cached, "wb") as f:
        f.write(data)
    return data


def _b64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode("ascii")


def image_block(name: str) -> dict:
    data = fetch(name)
    media_type = IMAGE_TYPES.get(os.path.splitext(name)[1].lower(), "image/png")
    from PIL import Image

    with Image.open(io.BytesIO(data)) as im:
        if max(im.size) > IMAGE_LONG_EDGE * 1.5 or len(data) > IMAGE_MAX_BYTES:
            im = im.convert("RGB")
            im.thumbnail((IMAGE_LONG_EDGE, IMAGE_LONG_EDGE))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            data, media_type = buf.getvalue(), "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": _b64(data)}}


def _text_document(text: str, title: str) -> list[dict]:
    blocks = []
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS]
        blocks.append({"type": "text", "text": f"（文件「{title}」很长，下面只附上了前 {MAX_TEXT_CHARS} 个字。）"})
    if not text.strip():
        return [{"type": "text", "text": f"（文件「{title}」里没有读到文字。）"}]
    blocks.insert(0, {"type": "document", "title": title,
                      "source": {"type": "text", "media_type": "text/plain", "data": text}})
    return blocks


MAX_OFFICE_BYTES = 20 * 1024 * 1024          # the file as received
MAX_OFFICE_UNZIPPED = 150 * 1024 * 1024      # .docx / .xlsx are zip files: refuse "zip bombs"
MAX_SHEET_ROWS = 20_000


def _check_zip(data: bytes, title: str) -> None:
    import zipfile

    if len(data) > MAX_OFFICE_BYTES:
        raise MediaError(f"文件「{title}」太大（{len(data) // 1024 // 1024} MB）")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            total = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile as e:
        raise MediaError(f"文件「{title}」打不开，可能已损坏") from e
    if total > MAX_OFFICE_UNZIPPED:
        raise MediaError(f"文件「{title}」解压后太大，不读了")


def _docx_text(data: bytes) -> str:
    import docx

    doc = docx.Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append("\t".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def _xlsx_text(data: bytes) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    parts, size = [], 0
    for ws in wb.worksheets:
        parts.append(f"## 工作表 {ws.title}")
        for n, row in enumerate(ws.iter_rows(values_only=True)):
            if n >= MAX_SHEET_ROWS or size > MAX_TEXT_CHARS:
                parts.append("（后面的行太多，没有读）")
                break
            if any(v is not None for v in row):
                line = "\t".join("" if v is None else str(v) for v in row)
                parts.append(line)
                size += len(line)
        if size > MAX_TEXT_CHARS:
            break
    wb.close()
    return "\n".join(parts)


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def file_blocks(name: str, title: str) -> list[dict]:
    """Content blocks for a file; raises MediaError for formats we cannot read."""
    ext = os.path.splitext(title or name)[1].lower()
    data = fetch(name)
    if ext == ".pdf":
        if len(data) > MAX_PDF_BYTES:
            raise MediaError(f"PDF 太大（{len(data) // 1024 // 1024} MB）")
        return [{"type": "document", "title": title,
                 "source": {"type": "base64", "media_type": "application/pdf", "data": _b64(data)}}]
    if ext in IMAGE_TYPES:
        return [image_block(name)]
    if ext == ".docx":
        _check_zip(data, title)
        return _text_document(_docx_text(data), title)
    if ext in (".xlsx", ".xlsm"):
        _check_zip(data, title)
        return _text_document(_xlsx_text(data), title)
    if ext in TEXT_EXTS:
        return _text_document(_decode(data), title)
    raise MediaError(f"暂时读不了 {ext or '这种'} 格式的文件")
