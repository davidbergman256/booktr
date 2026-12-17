"""Oracle for 10-type3-fonts.

Input: type3-dvips-preprint.pdf, a 3-page 1990s LaTeX preprint (dvips + Metafont PK bitmap fonts
-> Ghostscript ps2pdf). EVERY glyph is a Type3 CharProc painting a 1-bit inline image mask; there is
no ToUnicode CMap and no space glyph (word gaps are TJ kerning). dvips coordinates: page CTM
`0.24 0 0 -0.24 0 792 cm`, FontMatrix [1 0 0 -1 0 0], `Tf 1`, so pdfplumber reports every char with
size 0.24 pt and upright=False although the text renders as ordinary 10-16 pt upright type.
  * Pages 1-2: glyph names are standard (/T /h /e /fi /eacute /alpha ...) -> the text layer IS
    decodable (pdfium and pdfplumber both extract correct Unicode, incl. Greek, é, ö, fi ligature).
  * Page 3 (merged from another ps2pdf run): Ghostscript-style opaque glyph names /a1../aN with
    first-use codes -> the text layer is NOT decodable (pdfplumber "(cid:N)", pdfium C0 control chars).
    The page renders perfectly, so it must be OCR'd (mock OCR: "Scanned paragraph number N ...").

A correct Windows app must, judged on the manuscript (job_dir/book.json) and, on success, the PDF:
  1. finish: success, or -- only because the offline mock returns English prefixed "CZ:", which the
     app (correctly) flags -- BookTrError('validation', 'Untranslated ...') with --mock normal.
     Any other exception/refusal is a failure: every page of this paper is readable.
  2. never put undecodable text into the book: no "(cid:N)", C0 control chars or U+FFFD.
  3. pages 1-2: every printed paragraph, the title and each heading is ONE manuscript unit (not one
     unit per printed line), with Greek letters, é/ö and the fi ligature preserved.
  4. page 3: OCR'd (api_calls OCR >= 1) and its content present (mock OCR text, or the true page-3
     paragraphs if an OCR truth file is used).
  5. on success: the output PDF has no "(cid:" text, carries a "CZ:" translation of every page-1/2
     paragraph, and contains no raster images (the source has no pictures).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
expected = json.loads((HERE / "expected.json").read_text("utf-8"))
problems: list[str] = []


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", re.sub(r"\[\[FN:[^\]]+\]\]", "", s)).casefold()
    return "".join(ch for ch in s if ch.isalnum())


GARBAGE = re.compile(r"\(cid:\d+\)|[\x00-\x08\x0b-\x1f�]")

exc = report.get("exception") or {}
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError"
              and exc.get("code") == "validation" and "Untranslated" in str(exc.get("detail"))
              and report.get("mock") == "normal")
if not report.get("success") and not mock_limit:
    problems.append(f"run did not succeed on a fully readable paper: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

book_path = Path(report.get("job_dir", "")) / "book.json"
if not book_path.is_file():
    problems.append("no book.json: extraction never completed")
else:
    book = json.loads(book_path.read_text("utf-8"))
    units = []
    if book.get("title"):
        units.append(book["title"])
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            units.append(ch["heading"])
        units.extend(p.get("text", "") for p in ch.get("paragraphs", []))
    units.extend(n.get("text", "") for n in book.get("footnotes", []))
    normed = [norm(u) for u in units]

    garbage = [u for u in units if GARBAGE.search(u)]
    if garbage:
        problems.append(f"{len(garbage)} manuscript unit(s) contain undecodable Type3 text "
                        f"(cid:N / control chars), e.g. {garbage[0][:80]!r}")

    for page_no in expected["native_pages"]:
        split = []
        for block in expected["pages"][page_no - 1]:
            key = norm(block["text"])
            if not any(key in u for u in normed):
                split.append(block["text"][:60])
        if split:
            problems.append(f"page {page_no}: {len(split)} printed block(s) not kept as one unit "
                            f"(split per line or lost), e.g. {split[0]!r}")

    joined = "\n".join(units)
    for ch in ("α", "β", "é", "ö"):
        if ch not in joined:
            problems.append(f"mixed-script character {ch!r} lost from the manuscript")

    calls = report.get("api_calls") or {}
    page3 = expected["pages"][expected["undecodable_pages"][0] - 1]
    p3_true = all(any(norm(b["text"]) in u for u in normed) for b in page3 if b["kind"] == "para")
    p3_ocr = "recovered by OCR" in joined
    if calls.get("OCR", 0) < 1:
        problems.append(f"page 3 has an undecodable Type3 text layer but was never OCR'd (api_calls={calls})")
    if not (p3_true or p3_ocr):
        problems.append("page 3 content missing from the manuscript (neither OCR text nor true text)")

if report.get("success"):
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        doc = pymupdf.open(out)
        text = "\n".join(p.get_text() for p in doc)
        if "(cid:" in text or GARBAGE.search(text.replace("\n", " ").replace("\t", " ")):
            problems.append("output PDF contains undecodable glyph garbage")
        # --mock pseudo (case.json) appends "š" to every Latin word of the
        # "CZ: <English>" mock translation; compare the underlying words.
        flat = norm(text.replace("š", "") if report.get("mock") == "pseudo" else text)
        for page_no in expected["native_pages"]:
            for block in expected["pages"][page_no - 1]:
                if block["kind"] != "para":
                    continue
                opening = norm("CZ: " + " ".join(block["text"].split()[:6]))
                if opening not in flat:
                    problems.append(f"output lacks translated paragraph {block['text'][:50]!r}")
        imgs = sum(len(p.get_images()) for p in doc)
        if imgs:
            problems.append(f"output contains {imgs} raster image(s); source has none (page raster pasted?)")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK")
