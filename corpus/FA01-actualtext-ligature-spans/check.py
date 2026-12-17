"""Oracle for FA01-actualtext-ligature-spans.

Input: a 3-page A5 LibreOffice Writer export (FreeSerif) of an English book
chapter on yoga and Sufi practice: Sanskrit terms in Devanagari (conjuncts
प्रा, क्षे, श्र, ज्ञ, द्व, स्वा), Arabic phrases (lam-alef, harakat, shadda) and
dense fi/ff/fl/ffi/ffl ligatures. Every glyph cluster that is not one glyph per
character is wrapped in /Span <</ActualText (...)>> BDC ... EMC (as Word, Skia
and LibreOffice do), and the fonts' /ToUnicode is wrong for exactly those
glyphs (gen.py):
  first.pdf  (case PDF) a glyph maps to the first character of its cluster only
             (Chrome/Skia style): raw readers see "frst", "oce", "पपणपयपम";
  pua.pdf    those glyphs map to Private Use Area code points;
  nomap.pdf  those glyphs have no ToUnicode entry ("(cid:N)");
  lo.pdf     the untouched export (ToUnicode partly multi-char, partly missing).
Only a reader that honours /ActualText (Acrobat, PDFium, MuPDF) gets the text.

A correct app produces a complete Czech book (harness --mock pseudo: each Latin
word gets "š", paragraphs start with "CZ:"). Judged as the end user:
  * success (this is an ordinary, readable book; any refusal is a failure);
  * the extracted manuscript (job_dir/book.json) holds every printed paragraph
    and heading with the exact Unicode of the ActualText: no "frst"/"oce",
    no (cid:N), no PUA, no ligature presentation forms, Devanagari and Arabic
    terms intact (NFC-equal to the source text);
  * the output PDF holds every paragraph and heading (Latin letters, in
    order, with the mock's "š"/"CZ:" removed), the title is kept, and every
    Devanagari/Arabic letter of the source is printed (each Devanagari term in
    order right after its transliteration). Extractors may repeat a conjunct
    cluster of the output (Typst's ToUnicode), so repeats are tolerated.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
problems: list[str] = []


def script(c: str) -> str:
    name = unicodedata.name(c, "")
    if "DEVANAGARI" in name:
        return "deva"
    if "ARABIC" in name:
        return "arab"
    return "latn" if c.isalnum() else ""


def latin_sig(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    return "".join(c for c in s if c.isalnum() and script(c) == "latn")


def letters(s: str, which: str) -> Counter:
    # Base letters only (Lo): marks/vowel signs may be re-ordered or doubled by extractors.
    s = unicodedata.normalize("NFKC", s)
    return Counter(c for c in s if script(c) == which and unicodedata.category(c) == "Lo")


def clip(s: str, n: int = 100) -> str:
    return repr(s if len(s) <= n else s[:n] + "...")


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} {exc.get('code')} {clip(str(exc.get('detail')), 160)}")
if exc.get("type") and exc.get("type") != "BookTrError":
    problems.append(f"unhandled exception {exc.get('type')}: {clip(str(exc.get('message')), 160)}")

# --- manuscript (ingest) ---------------------------------------------------
job_dir = Path(report.get("job_dir") or "")
book_file = job_dir / "book.json"
if book_file.is_file():
    book = json.loads(book_file.read_text("utf-8"))
    texts = []
    def walk(o):
        if isinstance(o, dict):
            for k in ("heading", "text"):
                if isinstance(o.get(k), str):
                    texts.append(o[k])
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(book)
    norm = [unicodedata.normalize("NFC", re.sub(r"\s+", " ", t)).strip() for t in texts]
    blob = "\n".join(norm)
    for unit in truth["headings"] + truth["paragraphs"]:
        unit = unicodedata.normalize("NFC", unit)
        if unit not in blob:
            near = max(norm, key=lambda t: len(set(t.split()) & set(unit.split())), default="")
            problems.append(f"manuscript lacks the exact source text {clip(unit, 70)}; closest: {clip(near, 140)}")
    bad = sorted({c for c in blob if 0xE000 <= ord(c) <= 0xF8FF or 0xFB00 <= ord(c) <= 0xFB06
                  or 0xFE70 <= ord(c) <= 0xFEFF or 0xFB50 <= ord(c) <= 0xFDFF})
    if bad or "(cid:" in blob:
        problems.append(f"manuscript has glyph-code garbage: {[hex(ord(c)) for c in bad]} cid={'(cid:' in blob}")
else:
    problems.append(f"no manuscript at {book_file}")

# --- output PDF ------------------------------------------------------------
out = report.get("output_pdf")
if report.get("success") and out and Path(out).is_file():
    import pymupdf

    doc = pymupdf.open(out)
    pages = []
    for page in doc:
        lines = [ln for ln in page.get_text().splitlines() if not ln.strip().isdigit()]
        pages.append("\n".join(lines))
    printed = "\n".join(pages)
    if "(cid:" in printed or any(0xE000 <= ord(c) <= 0xF8FF for c in printed):
        problems.append("output PDF text has (cid:N)/PUA garbage")
    latin = latin_sig(printed.replace("CZ:", " ").replace("š", "").replace("Š", ""))
    for unit in [truth["title"]] + truth["headings"] + truth["paragraphs"]:
        if latin_sig(unit) not in latin:
            problems.append(f"output PDF lacks (Latin text of) {clip(unit, 80)}")
    if printed.count("CZ:") < len(truth["paragraphs"]):
        problems.append(f"only {printed.count('CZ:')} translated ('CZ:') units for {len(truth['paragraphs'])} paragraphs")
    for which in ("deva", "arab"):
        need = letters(" ".join(truth["paragraphs"]), which)
        have = letters(printed, which)
        missing = need - have
        if missing:
            problems.append(f"output PDF lost {which} letters: {dict(missing)}")
    # each Devanagari term follows its transliteration, letters in order
    flat = unicodedata.normalize("NFKC", printed.replace("š", ""))
    for translit, term in re.findall(r"(\S+) \(([\u0900-\u097F]+)\)", " ".join(truth["paragraphs"])):
        at = flat.find(unicodedata.normalize("NFKC", translit))
        if at < 0:
            problems.append(f"output PDF lacks transliteration {translit!r}")
            continue
        window = iter(flat[at:at + 25 + 4 * len(term)])
        base = [c for c in term if unicodedata.category(c) == "Lo"]
        if not all(any(c == w for w in window) for c in base):
            problems.append(f"Devanagari term {term!r} after {translit!r} not printed: {clip(flat[at:at + 40], 60)}")
elif report.get("success"):
    problems.append(f"success reported but output PDF missing: {out!r}")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print("OK: complete Czech book; ActualText text (ligatures, Devanagari, Arabic) intact")
