"""Resolve printed contents against the headings present in a reflowed book."""
import re

from .document import NOTE_TOKEN
from .segment import _CHAPTER_WORDS

_TITLE = re.compile(r"(?:table of )?contents|obsah|indice|inhaltsverzeichnis|sommaire|table des matières|índice", re.I)
_FOLIO = re.compile(r"[\s.…]+(?:\d+|[ivxlcdm]+)\s*$", re.I)
_CHAPTER = re.compile(rf"^(?:{_CHAPTER_WORDS})\s+(\d+|[ivxlcdm]+)\b", re.I)


def _key(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _matches(row, heading):
    label, target = _key(row), _key(heading)
    if (label == target or (len(target) >= 4 and label.startswith(target + " "))
            or re.sub(rf"^(?:{_CHAPTER_WORDS})\s+", "", target) == label):
        return True
    # The same chapter number may be Roman in one place and Arabic in another.
    if _CHAPTER.match(label) and _CHAPTER.match(target):
        subtitle = _CHAPTER.sub("", target).strip()
        return bool(subtitle and _CHAPTER.sub("", label).strip() == subtitle)
    return False


def headings(book, *, after=None):
    for ch in book["chapters"]:
        if after is None and ch.get("heading"):
            yield ch["id"] + "-h000", ch["heading"]
        for p in ch["paragraphs"]:
            if after is not None:
                if p["id"] == after:
                    after = None
            elif p.get("style") == "section":
                yield p["id"], p["text"]


def _rows(blocks):
    blocks = iter(blocks)
    start = next((p for p in blocks if _TITLE.fullmatch(p["text"].strip().rstrip(":"))), None)
    rows = []
    for p in blocks:
        # A printed part label inside the contents page is not the end
        # of the list. Keep it as a heading without inventing a folio.
        if (p.get("style") == "section" and start and start.get("source_page")
                and p.get("source_page") == start["source_page"] and not _FOLIO.search(p["text"])):
            continue
        if (p.get("style") or p.get("type") == "heading" or "table" in p
                or NOTE_TOKEN.search(p["text"]) or not _FOLIO.search(p["text"])):
            break
        rows.append(p)
    return start, rows


def missing_headings(pages):
    """Locate possible dropped headings only where printed and PDF folios align."""
    _, rows = _rows(b for page in pages for b in page["blocks"])
    if not rows:
        return {}
    seen = {_key(b["text"]): page["index"] for page in pages for b in page["blocks"]
            if b.get("style") == "section" or b.get("type") == "heading"}
    labels = {_key(_FOLIO.sub("", p["text"])): int(m[1]) for p in rows
              if (m := re.search(r"(\d{1,6})\s*$", p["text"]))}
    offsets = [seen[label] - n for label, n in labels.items() if label in seen]
    if len(offsets) < 3 or len(set(offsets)) != 1:
        return {}
    return {n + offsets[0]: label for label, n in labels.items()
            if label and label not in seen and 1 <= n + offsets[0] <= len(pages)}


def contents_rows(book, final):
    """Only replace a run of folios with several confirmed forward targets."""
    targets = {}
    mapped = {}
    start = None
    for ch in book["chapters"]:
        if ch.get("structure_id"):
            targets[ch["structure_id"]] = ch["id"] + "-h000"
        for p in ch["paragraphs"]:
            if p.get("structure_id"):
                targets[p["structure_id"]] = p["id"]
            if p.get("toc_title") and not start:
                start = p["id"]
            if p.get("toc"):
                mapped[p["id"]] = p.get("target_structure")
    if mapped:
        result = {}
        for ident, key in mapped.items():
            target = targets.get(key)
            title = final[target] if target else _FOLIO.sub("",final[ident])
            result[ident] = (" ".join(title.split()), target)
        return start or next(iter(mapped)), result
    heading, rows = _rows(p for ch in book["chapters"] for p in ch["paragraphs"])
    if len(rows) < 2:
        return None, {}
    start = heading["id"]
    titles = dict(headings(book, after=rows[-1]["id"]))
    result = {}
    used = set()
    for p in rows:
        ident = p["id"]
        label = _FOLIO.sub("", p["text"])
        target = next((k for k, t in titles.items() if k not in used and not NOTE_TOKEN.search(t)
                       and _matches(label, t)), None)
        title = _FOLIO.sub("", final[ident])
        if target:
            used.add(target)
            if target.endswith("-h000"):
                title = " ".join(final[target].split())
        result[ident] = (title, target)
    return (start, result) if len(used) >= 2 else (None, {})


def minor_headings(book):
    """Bare numerals inside explicitly titled chapters are subsection labels."""
    chapters = book["chapters"]
    if sum(bool(_CHAPTER.match(ch.get("heading", ""))) for ch in chapters) < 2:
        return set()
    return {ch["id"] for ch in chapters if re.fullmatch(r"(?:[IVXLCDM]+|\d+)\.?", ch.get("heading", ""))}
