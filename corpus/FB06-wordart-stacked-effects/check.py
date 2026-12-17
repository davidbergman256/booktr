"""Oracle for FB06-wordart-stacked-effects.

Input (var_b.pdf, see make_pdf.py): a 3-page A5 garden-club newsletter as
exported from Publisher/Word. Every heading is WordArt, written by the
exporter as 8 stacked copies of the same text: a grey drop shadow (+3/-3 pt),
four pale "glow" copies (fill+stroke, render mode 2, 1-4 pt offsets), a faded
vertically MIRRORED reflection hanging below the line (text matrix d < 0),
the main fill, and an outline copy (render mode 1). Body text is ordinary.
A reader sees each heading exactly once (the rest is decoration; the
reflection is upside-down). var_a / var_c are sibling variants (large
headings with a 1:1 reflection / per-glyph positioning); this check works for
all of them (truth file named in case.json).

A correct app, judged with --mock pseudo (TRANSLATE returns "CZ: " + every
Latin word suffixed with "š"):
  1. succeeds (an ordinary readable newsletter, nothing to refuse);
  2. the manuscript (job_dir/book.json: chapter headings + paragraphs) holds
     every visible heading/paragraph exactly once, character-exact (quotes
     unified), with no extra units -- no reflection/glow copy as an extra
     paragraph or empty chapter, no "Members'' 'Corner" glyph salad;
  3. the output PDF text (excluding a short generated title page) contains
     every unit exactly once (ignoring "CZ:"/"š", whitespace, hyphens).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
# optional 2nd arg: truth file of a sibling variant (var_a.json / var_c.json)
truth = json.loads((HERE / (sys.argv[2] if len(sys.argv) > 2 else case["truth"])).read_text("utf-8"))
units: list[str] = truth["units"]
problems: list[str] = []

QUOTES = str.maketrans({c: "'" for c in "\u2018\u2019\u201a\u201b\u2032`\u00b4"})


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s).translate(QUOTES)


def key(s: str, fold: bool = True) -> str:
    """Letters, digits and apostrophes only: tolerant of wrapping/hyphenation,
    strict about doubled glyphs and stray quote copies. The output count is
    case-sensitive (fold=False) so "the planting calendar for April" in body
    text is not mistaken for the "Planting Calendar" heading."""
    s = clean(s)
    return "".join(ch for ch in (s.casefold() if fold else s) if ch.isalnum() or ch == "'")


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

# --- 2. manuscript -------------------------------------------------------
want = {key(u): u for u in units}
job = report.get("job_dir")
book_path = Path(job) / "book.json" if job else None
if book_path and book_path.exists():
    book = json.loads(book_path.read_text("utf-8"))
    found: list[str] = []
    for ch in book.get("chapters", []):
        if (ch.get("heading") or "").strip():
            found.append(ch["heading"])
        for p in ch.get("paragraphs", []):
            if (p.get("text") or "").strip():
                found.append(p["text"])
    counts: dict[str, int] = {}
    for text in found:
        k = key(text)
        if not k or k.isdigit():
            continue
        if k in want:
            counts[k] = counts.get(k, 0) + 1
        else:
            problems.append(f"manuscript unit not on the page as the reader sees it: {text[:90]!r}")
    for k, u in want.items():
        n = counts.get(k, 0)
        if n == 0:
            problems.append(f"manuscript lacks visible unit: {u[:70]!r}")
        elif n > 1:
            problems.append(f"manuscript holds visible unit {n}x (WordArt copy/reflection duplicated): {u[:70]!r}")
elif report.get("success"):
    problems.append("job_dir/book.json missing")

# --- 3. output PDF -------------------------------------------------------
out = report.get("output_pdf") or (report.get("output") or {}).get("path")
if report.get("success"):
    if not out or not Path(out).exists():
        problems.append("success reported but output PDF missing")
    else:
        import pymupdf

        doc = pymupdf.open(out)
        pages = [pg.get_text() for pg in doc]
        if pages and len(clean(pages[0]).strip()) < 200:
            pages = pages[1:]  # generated title page may repeat the title
        stream = key("\n".join(pages), fold=False)
        for u in units:
            k = key(u, fold=False)
            n = stream.count(k)
            if n == 0:
                problems.append(f"output lacks unit: {u[:70]!r}")
            elif n > 1:
                problems.append(f"output prints unit {n}x: {u[:70]!r}")
        src_vocab = set(re.findall(r"[a-z']+", " ".join(clean(u).casefold() for u in units)))
        words = re.findall(r"[a-z']+", clean("\n".join(pages)).casefold())
        words = [w.strip("'") for w in words if w.strip("'")]
        if words:
            vocab = {w.strip("'") for w in src_vocab} | {"var", "a", "b", "c"}
            bad = [w for w in words if w not in vocab]
            if len(bad) > .05 * len(words):
                problems.append(f"{len(bad)}/{len(words)} output words not in source: {bad[:10]}")

if problems:
    print("FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK")
