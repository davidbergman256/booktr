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
    if label == target or (len(target) >= 4 and label.startswith(target + " ")):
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


def contents_rows(book, final):
    """Only replace a run of folios with several confirmed forward targets."""
    rows = None
    for ch in book["chapters"]:
        for p in ch["paragraphs"]:
            if rows is None:
                if not _TITLE.fullmatch(p["text"].strip().rstrip(":")):
                    continue
                start = p["id"]
                rows = []
                continue
            if p.get("style") or "table" in p or NOTE_TOKEN.search(p["text"]) or not _FOLIO.search(p["text"]):
                break
            rows.append(p)
        if rows is not None:
            break
    if not rows or len(rows) < 2:
        return None, {}
    titles = dict(headings(book, after=start))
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
