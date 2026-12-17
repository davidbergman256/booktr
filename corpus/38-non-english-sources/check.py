"""Oracle for 38-non-english-sources.

Inputs (make_pdf.py, synthetic text; truth in <variant>.json):
  ru.pdf (case PDF)  4-page A5 Russian novella excerpt in a legacy "Times Cyr" font:
         Cyrillic glyphs live in the cp1251 code positions of a WinAnsi-style font,
         so the page renders as perfect Russian but PDFium/pdfplumber/PyMuPDF all
         extract cp1252 mojibake ("Ãëàâà ïåðâàÿ").  Classic for older Russian PDFs.
  fr.pdf  2-page French article typeset TeX-OT1 style: every accent is a separate
         spacing glyph over the base letter ("e´tude", "Franc¸ois", "roˆle").
  de.pdf  3-page German novella in a Fraktur face with long s (ſ) and the Fraktur
         double hyphen (⸗) at line-end word breaks.

What a correct Windows app does, judged as the end user (stock mock, --mock normal:
LANG always answers "en", TRANSLATE returns "CZ: <source>", OCR returns
"Scanned paragraph number N recovered by OCR."):
  * ru: never translate the mojibake layer.  Either OCR every page (mock OCR text in
    the output, OCR called for each source page) or decode the legacy encoding back
    to Cyrillic (every truth paragraph present).  Success is required: the book
    renders perfectly, so it is processable.
  * fr: success with every heading/paragraph present with composed diacritics
    (é, è, ê, ç, ô, Ë ...) and no words split around an accent ("roˆ le").
  * de: success with every paragraph present (ſ may stay or become s) and words broken
    at line end with ⸗ re-joined.
  * all: no mojibake words, no U+FFFD, the source page folios must not become chapter
    headings/paragraphs, a running header repeated on >=3 source pages must not be
    printed as body text.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
variant = Path(report.get("pdf", "ru.pdf")).stem
truth = json.loads((HERE / f"{variant}.json").read_text("utf-8"))
exc = report.get("exception") or {}
calls = report.get("api_calls") or {}
problems: list[str] = []

if not report.get("success"):
    print(f"FAIL[{variant}]: readable {variant} book not delivered: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail'))[:240]!r} message={str(exc.get('message'))[:160]!r} api_calls={calls}")
    sys.exit(1)

doc = pymupdf.open(report["output_pdf"])
pages_text = [page.get_text() for page in doc]
full = "\n".join(pages_text)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\bCZ:\s*", "", s)
    return "".join(ch for ch in s.casefold() if ch.isalnum())


out_norm = norm(full)

# --- mojibake (cp1251 read as cp1252) and replacement characters -------------
LATIN1_LETTERS = set(chr(c) for c in range(0xC0, 0x100)) - {"×", "÷"}
moji = [w for w in re.findall(r"[^\W\d_]{3,}", full)
        if sum(ch in LATIN1_LETTERS for ch in w) >= .5 * len(w)]
if len(moji) > 3:
    problems.append(f"{len(moji)} mojibake words printed in the Czech book, e.g. {moji[:6]} "
                    f"(cp1251 text layer translated as-is)")
if "\ufffd" in full:
    problems.append("U+FFFD replacement characters in output")

# --- content completeness -----------------------------------------------------
missing = [u for u in truth["units"][1:] if norm(u) not in out_norm]
ocr_lines = re.findall(r"Scanned paragraph number \d+ recovered by OCR", full)
if variant == "ru":
    source_pages = (report.get("source") or {}).get("page_count") or 4
    ocr_ok = calls.get("OCR", 0) >= source_pages and len(ocr_lines) >= source_pages and len(moji) <= 3
    if not ocr_ok and missing:
        problems.append(f"Russian text neither OCR'd (OCR calls={calls.get('OCR', 0)}, mock OCR paragraphs "
                        f"in output={len(ocr_lines)}, need >= {source_pages}) nor decoded: "
                        f"{len(missing)}/{len(truth['units']) - 1} Cyrillic units missing, e.g. {missing[0][:70]!r}")
else:
    if missing:
        problems.append(f"{len(missing)}/{len(truth['units']) - 1} source units missing or damaged, e.g. "
                        + "; ".join(repr(m[:60]) for m in missing[:3]))

# --- variant-specific damage ---------------------------------------------------
if variant == "fr":
    spacing = re.findall(r"\w*[´`ˆ¨¸][ \t]?\w*", full)
    if spacing:
        problems.append(f"{len(spacing)} words carry detached spacing accents instead of composed letters, "
                        f"e.g. {spacing[:6]}")
if variant == "de":
    broken = re.findall(r"\w+\u2e17\s+[a-zäöüßſ]\w*", full)
    if broken:
        problems.append(f"Fraktur line-end hyphenations (⸗) not re-joined: {broken[:4]}")

# --- page furniture leaking into the book -----------------------------------
folios = []
for page in doc:
    h = page.rect.height
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            text = re.sub(r"^CZ:\s*", "", text)
            if re.fullmatch(r"\d{1,3}", text) and line["bbox"][3] < .88 * h:
                folios.append((page.number + 1, text))
if folios:
    problems.append(f"source folios printed as headings/paragraphs (output page, text): {folios[:6]}")

header = truth.get("header") or ""
if variant == "ru":
    header = "А. Ветров. Сторож маяка"
    occurrences = [line for line in full.splitlines() if norm(header) and norm(line) == norm(header)]
    moji_header = [line for line in full.splitlines() if norm(line) == norm(header.encode("cp1251").decode("cp1252"))]
    if len(occurrences) + len(moji_header) >= 2:
        problems.append(f"running header printed {len(occurrences) + len(moji_header)}x as body text")

if problems:
    print(f"FAIL[{variant}]: " + " | ".join(problems) + f" (api_calls={calls})")
    sys.exit(1)
print(f"OK[{variant}]: complete readable output, no mojibake/accent damage/furniture (api_calls={calls})")
