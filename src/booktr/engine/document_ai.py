"""Independent, content-addressed OCR inventories for the Document AI edition."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re
import threading
import time

import httpx
from PIL import Image

from ..credentials import native_vault
from . import ocr_first, ocr_quota

ENABLED = (ocr_first.DATA / "document-ai").is_file()
EDITION = (ocr_first.DATA / "document-ai").read_text(encoding="ascii").strip() if ENABLED else ""
STRUCTURE = EDITION in {"v5.1", "v5.1.1", "v5.1.2"}
VERSION = "pretrained-ocr-v2.1-2024-08-07"
_lock = threading.Lock()
_slots = threading.BoundedSemaphore(3)
_credentials = None
_processor = None


def authorization():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    global _credentials, _processor
    with _lock:
        if _credentials is None:
            data = json.loads(native_vault().get_password("BookTr / Document AI", "eu-ocr") or "{}")
            processor = data.pop("processor", "")
            if not re.fullmatch(r"projects/[a-z0-9-]+/locations/eu/processors/[a-zA-Z0-9_-]+", processor):
                raise ValueError("Document AI is not connected")
            _credentials = Credentials.from_authorized_user_info(data)
            _processor = processor
        if not _credentials.valid:
            _credentials.refresh(Request())
        return _processor, {"Authorization": "Bearer " + _credentials.token,
                            "x-goog-user-project": _processor.split("/")[1]}


def recognize(engine, png):
    with _slots:
        processor, headers = authorization()
        gate = ocr_quota.Gate(processor.split("/")[1])
        url = f"https://eu-documentai.googleapis.com/v1/{processor}/processorVersions/{VERSION}:process"
        data = {"rawDocument": {"content": base64.b64encode(png).decode(), "mimeType": "image/png"}}
        for attempt in range(3):
            started = gate.acquire(engine)
            if attempt:
                _, headers = authorization()
            try:
                response = httpx.post(url, headers=headers, json=data, timeout=90)
                if response.status_code == 429:
                    gate.throttled(started, response.headers.get("Retry-After"))
                    if attempt == 2:
                        response.raise_for_status()
                    continue
                if response.status_code not in (500, 502, 503, 504) or attempt == 2:
                    response.raise_for_status()
                    gate.succeeded(started)
                    return response.json()["document"]
            except httpx.TransportError:
                if attempt == 2:
                    raise
            time.sleep(2 ** attempt)


def google_lines(document):
    text = document["text"]
    page, = document["pages"]
    lines = []
    cursor = 0

    def unboxed(value):
        for s in value.splitlines():
            if s.strip():
                lines.append(dict(text=s.strip(), box=None, confidence=0))

    for line in page.get("lines", []):
        layout = line["layout"]
        spans = layout["textAnchor"]["textSegments"]
        pieces = []
        for span in spans:
            start, end = int(span.get("startIndex", 0)), int(span["endIndex"])
            if not cursor <= start < end <= len(text):
                # Nonsequential anchors cannot be flattened without risking loss.
                lines.clear()
                unboxed(text)
                return lines
            unboxed(text[cursor:start])
            pieces.append(text[start:end])
            cursor = end
        value = "".join(pieces).strip()
        if not value:
            continue
        poly = layout["boundingPoly"]
        vertices = poly.get("normalizedVertices")
        if not vertices:
            vertices = [{a: v.get(a, 0) / page["dimension"][d] for a, d in
                         (("x", "width"), ("y", "height"))} for v in poly["vertices"]]
        box = [max(0, min(1000, round(1000 * op(p.get(a, 0) for p in vertices))))
               for op in (min, max) for a in ("x", "y")]
        lines.append(dict(text=value, box=box, confidence=round(layout.get("confidence", 0), 3),
                          offsets=[[int(s.get("startIndex", 0)), int(s["endIndex"])] for s in spans]))
    unboxed(text[cursor:])
    return lines


def local_lines(path, language):
    import tesserocr as t

    if language not in ocr_first.LANGUAGES:
        return []
    with ocr_first._SLOTS, Image.open(path) as image, t.PyTessBaseAPI(
            path=str(ocr_first.DATA), lang=language, psm=t.PSM.AUTO) as reader:
        reader.SetImage(image.convert("L"))
        reader.SetSourceResolution(220)
        if not reader.Recognize(30000):
            return []
        it = reader.GetIterator()
        lines = []
        block = 0
        while it:
            if it.IsAtBeginningOf(t.RIL.BLOCK):
                block += 1
            if not lines or it.IsAtBeginningOf(t.RIL.TEXTLINE):
                box = it.BoundingBox(t.RIL.TEXTLINE)
                if not box:
                    break
                lines.append(dict(text=(it.GetUTF8Text(t.RIL.TEXTLINE) or "").strip(),
                                  box=[round(x * 1000 / w) for x, w in zip(box, image.size * 2)],
                                  confidence=round(it.Confidence(t.RIL.TEXTLINE) / 100, 3),
                                  block=block, words=[]))
            lines[-1]["words"].append([it.GetUTF8Text(t.RIL.WORD), it.BoundingBox(t.RIL.WORD),
                                       it.Confidence(t.RIL.WORD)])
            if not it.Next(t.RIL.WORD):
                break
        return [line for line in lines if line["text"]]


def inventory(engine, path: Path, language, native):
    from ..errors import BookTrError

    png = path.read_bytes()
    digest = hashlib.sha256(png).hexdigest()
    key = "ocr-" + digest
    job = engine.job
    result = {"sha256": digest, "version": VERSION, "native": native}
    if job.has_chunk("evidence", key):
        try:
            cached = job.load_chunk("evidence", key)
            if cached["version"] == VERSION and cached["sha256"] == digest:
                result["document"] = cached["document"]
        except (OSError, KeyError, ValueError, TypeError):
            pass
    try:
        if "document" not in result:
            result["document"] = recognize(engine, png)
        lines = google_lines(result["document"])
    except BookTrError:
        raise
    except ocr_quota.QuotaExhausted:
        result["failure"] = "HTTP 429 (shared cooldown)"
        lines = []
    except Exception as exc:
        # Never log headers, token responses or OCR contents.
        result["failure"] = (f"HTTP {exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError)
                             else type(exc).__name__)
        lines = []
    if not lines or any(x["confidence"] < .75 and len(x["text"]) > 3 for x in lines):
        try:
            result["secondary"] = local_lines(path, language)
        except (RuntimeError, ValueError, ImportError, OSError):
            result["secondary"] = []
    if lines:
        result["source"] = "google"
    elif result.get("secondary"):
        lines = result["secondary"]
        result["source"] = "tesseract"
    else:
        lines = [dict(text=s.strip(), box=None, confidence=None)
                 for s in native.splitlines() if s.strip()]
        result["source"] = "pdf" if lines else "vision"
    result["lines"] = lines
    job.save_chunk("evidence", key, result)
    return key, result
