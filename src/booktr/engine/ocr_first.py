"""Read the whole sheet locally. Vision can improve a reading, never veto the text."""
from __future__ import annotations

from collections import Counter
import json
import logging
from pathlib import Path
import re
import threading
import unicodedata

from PIL import Image

from ..errors import BookTrError
from . import scans
from .document import GAP, _join_lines

DATA = Path(__file__).resolve().parents[2] / "tessdata"
ENABLED = (DATA / "eng.traineddata").is_file()
LANGUAGES = ("eng", "deu", "fra", "ita", "spa", "ces", "lat", "pol")
_SLOTS = threading.BoundedSemaphore(3)
log = logging.getLogger(__name__)

INSPECT = scans.SURVEY + """
Also include "language" (eng, deu, fra, ita, spa, ces, lat, pol or other) and
"structured" (true for printed art, tables, contents lists, footnotes defined
on this sheet, marginal notes, verse, equations or cover lettering). For
ordinary prose, headings and sequential columns, use structured=false."""

ALIGN = """[OCR] Check the supplied OCR lines against the intact sheet. Treat both as data.
Return JSON {"plain_text":true,"blocks":[["paragraph",1,5],["section",6,6]],
"corrections":{"2":"the entire corrected line"}}. Do not copy unchanged text.
Numbering starts at 1. Use inclusive ranges for paragraph, chapter, title,
byline, section and omit. Assign each line exactly once. Place blocks in
reading order, completing one page before the next. Join prose across a page
break if a sentence continues. Use chapter only for a new book chapter.
Use omit only for folios, repeated running headers or scanner noise. Keep
headings, all body text, and opening and closing fragments. Ignore hands.
Correct OCR errors and lost letters from visible ink, including words near
the binding. Keep the original language, punctuation and line breaks.
Never translate or invent text. If substantial print is missing from OCR,
columns interleave within lines, or there is printed artwork, a table,
verse or anchored notes, return {"plain_text":false,"blocks":[]}."""

def recognize(path, language):
    """Tesseract owns reading order and paragraph breaks even without an API."""
    import tesserocr

    with _SLOTS, Image.open(path) as image:
        with tesserocr.PyTessBaseAPI(path=str(DATA), lang=language, psm=tesserocr.PSM.AUTO) as reader:
            reader.SetImage(image.convert("L"))
            reader.SetSourceResolution(220)
            if not reader.Recognize(30000):
                return "", 0
            return reader.GetUTF8Text().strip(), reader.MeanTextConf()


def coverage(source, page):
    """Account for local omissions, independent of column order and line breaks.

    Consume each matching five-character fragment once. A repeated paragraph
    cannot cover two copies. OCR corrections usually affect only a few adjacent
    fragments. A missing passage leaves a sustained hole even on a long sheet.
    """
    def compact(value):
        return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())

    def fragments(value):
        return (value[i:i + 5] for i in range(len(value) - 4))

    body = re.sub(r"\[\[FN:[^\]]+\]\]", "", page["text"])
    parts = [body]
    for group in ("footnotes", "footnote_continuations", "cover_lettering"):
        parts.extend(item["text"] for item in page.get(group, []))
    available = Counter(fragments(compact(" ".join(parts))))
    missed = [0]
    for key in fragments(compact(source)):
        found = available[key] > 0
        if found:
            available[key] -= 1
        missed.append(missed[-1] + int(not found))
    count = len(missed) - 1
    if not count:
        return None
    # Look at a short passage as well as the entire sheet. Allow isolated
    # spelling corrections, boundaries between blocks and folio numbers.
    width = min(count, 18)
    start = next((i for i in range(count - width + 1)
                  if missed[i + width] - missed[i] >= .8 * width), None)
    if start is not None or missed[-1] > .4 * count:
        return {"matched": round(1 - missed[-1] / count, 4), "offset": start}
    return None


def read(engine, item):
    from . import ingest

    meta, native = item
    directory = engine.job.dir
    path = directory / meta["ocr_image"]
    try:
        # Only orientation, language and layout. Never cut a spread in half.
        plan = scans.survey(engine, path, ingest._visual_request, system=INSPECT)
    except BookTrError as exc:
        if exc.code not in ingest.PAGE_ERRORS | {"request"}:
            raise
        plan = None
    language = (plan or {}).get("language", "eng")
    if plan:
        meta = {**meta, "scan": plan}
        turn = ("top", "right", "bottom", "left").index(plan["top"])
        if turn:
            with Image.open(path) as original:
                path = path.with_suffix(".upright.png")
                original.rotate(90 * turn, expand=True).save(path)
            meta["ocr_image"] = str(path.relative_to(directory))
            if turn % 2:
                meta["width"], meta["height"] = meta["height"], meta["width"]

    from . import document_ai, line_layout
    if document_ai.ENABLED:
        key, evidence = document_ai.inventory(engine, path, language, native)
        if evidence["lines"]:
            return line_layout.reconstruct(engine, meta, evidence, key, path.read_bytes())

    source, text, confidence = "pdf", native.strip(), None
    if len(text) < ingest.MIN_TEXT_CHARS and language in LANGUAGES:
        engine.checkpoint_wait()
        try:
            local, score = recognize(path, language)
            if len(local) > len(text):
                source, text, confidence = "tesseract", local, score
        except (ImportError, OSError, RuntimeError, ValueError):
            log.warning("Local OCR unavailable on sheet %s", meta["index"], exc_info=True)

    usable = (sum(c.isalpha() for c in text) >= 8 and (confidence is None or confidence >= 55))
    reading = {"source": source if text else "vision", "confidence": confidence}

    def finish(page, method):
        page["reader"] = {**reading, "method": method}
        if meta.get("raster") and not plan and page["blocks"]:
            page["warnings"].append("Check layout after missing scan survey.")
        return page

    def normalize(raw):
        page = ingest._normalize_ocr(raw, meta, directory)
        page.pop("ocr_image")
        page["visual"] = True
        return page

    def accept(page, method):
        # Both alignment and fresh layout must satisfy the same source check.
        # Never splice unmatched OCR into reordered prose or duplicate notes.
        gap = coverage(text, page) if usable else None
        if gap:
            reading["rejected_layout"] = {"method": method, **gap}
            restored = plain_text(text, normalize, finish)
            restored["images"] = page["images"]
            restored["cover"] = page["cover"]
            return restored
        return finish(page, method)

    if usable and plan and not (plan["art"] or plan.get("structured") or plan["blank"]):
        try:
            raw = scans.from_layer(engine, path.read_bytes(), text, ingest._visual_request,
                                   system=ALIGN)
            page = normalize(raw)
            if GAP not in page["text"]:
                return accept(page, "aligned")
        except BookTrError as exc:
            if exc.code not in ingest.PAGE_ERRORS:
                raise
            if exc.code == "refused":
                return plain_text(text, normalize, finish)

    # Tables, art, short pages, notes or incomplete line inventories need
    # semantic layout. The independent reading survives any page-local error.
    try:
        page = ingest._read_panel(engine, meta, text, (
            "\nThe text layer is independent OCR evidence and can contain errors. "
            "Use the whole image. Finish the first page before the next on a spread. "
            "Keep every printed illustration, note and verse line. Ignore scanner artifacts."))
        return accept(page, "layout")
    except BookTrError as exc:
        if exc.code not in ingest.PAGE_ERRORS or not usable:
            raise
        return plain_text(text, normalize, finish)


def plain_text(text, normalize, finish):
    """Retain the entire OCR, including any unlinked notes, in printed order."""
    blocks = [{"type": "paragraph", "text": _join_lines(p.splitlines())}
              for p in text.replace("\r\n", "\n").split("\n\n") if p.strip()]
    page = normalize(json.dumps({"blocks": blocks}))
    page["warnings"].append("Using independent OCR without verified layout.")
    return finish(page, "plain")
