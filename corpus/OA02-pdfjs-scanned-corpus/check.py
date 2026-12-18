"""Oracle for OA02-pdfjs-scanned-corpus (pdf.js test/pdfs/issue14415.pdf).

Input: a one-page English contract clause - heading "Authority" and two body
paragraphs ("This agreement hereby states ..." / "Signatures on this page ...").
The page is a scan stored upside down with /Rotate 180; its OCR text layer is
visible text drawn with negative font sizes (-15 Tf etc.), so after the page
rotation every glyph is upright and reads left to right. Every viewer and
extractor (Acrobat, pdf.js, PDFium, pdfplumber) shows/reads normal English.

A correct app (harness --mock pseudo: every Latin word gets "s-caron", units start
with "CZ:") produces a Czech PDF where, judged as the end user:
  * the job succeeds (an ordinary, readable page; a refusal is a failure);
  * >= 90% of the source words appear as (pseudo-)translated words;
  * no word is printed back to front (e.g. "sreyolpme" for "employers");
  * the heading and the two paragraphs keep their reading order;
  * the body prose is typeset as paragraphs, not as a run of chapter headings
    (book.json: >= 2 paragraphs, no heading longer than 8 words).
The scanned background raster may be dropped (its text is the text layer),
page numbers/title page are ignored.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
problems: list[str] = []

SOURCE = """Authority
This agreement hereby states that both [Client. Company] and [Sender.Company] have the authority that's
legally necessary to enter into this binding agreement with each other.
Signatures on this page from [Client. Company] and [Sender.Company] are reflective of their employers and
are legally authorised to mutually enter into this contractual agreemento n behalf of their employers."""
ORDER = ["authority", "thisagreementherebystates", "legallynecessarytoenter",
         "signaturesonthispage", "arelegallyauthorisedtomutually"]


def words(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Za-z]+", text.replace("\u0161", ""))]


if not report.get("success"):
    exc = report.get("exception") or {}
    problems.append(f"job failed: {exc.get('type')} {exc.get('code')} {str(exc.get('message'))[:200]}")
else:
    out_text = "\n".join(p.get("text", "") for p in (report.get("output") or {}).get("pages", []))
    out_text = out_text.replace("CZ:", " ")
    src_words = [w for w in words(SOURCE) if len(w) >= 2]
    vocab = set(src_words)
    out_counter = Counter(words(out_text))
    missing = Counter(src_words) - out_counter
    covered = 1 - sum(missing.values()) / len(src_words)
    if covered < .9:
        problems.append(f"only {covered:.0%} of {len(src_words)} source words in output "
                        f"(missing e.g. {sorted(missing)[:12]})")
    backwards = sorted({w for w in out_counter if len(w) >= 4 and w not in vocab and w[::-1] in vocab})
    if backwards:
        problems.append(f"{len(backwards)} words printed back to front, e.g. {backwards[:10]}")
    sig = "".join(words(out_text))
    pos, last = [], -1
    for phrase in ORDER:
        at = sig.find(phrase, last + 1)
        pos.append(at)
        if at < 0:
            problems.append(f"phrase {phrase!r} missing or out of reading order in output")
            break
        last = at
    book_path = Path(report.get("job_dir") or "") / "book.json"
    book = json.loads(book_path.read_text("utf-8")) if book_path.is_file() else None
    paragraphs = (report.get("book") or {}).get("paragraphs", 0)
    if paragraphs < 2:
        problems.append(f"body prose not typeset as paragraphs: book has {paragraphs} paragraphs, "
                        f"{(report.get('book') or {}).get('chapters')} chapters")
    if book:
        long_heads = [c.get("heading", "") for c in book.get("chapters", []) if len(c.get("heading", "").split()) > 8]
        if long_heads:
            problems.append(f"{len(long_heads)} body sentences typeset as chapter headings, e.g. {long_heads[0][:80]!r}")

if problems:
    print("FAIL:\n  " + "\n  ".join(problems))
    sys.exit(1)
print("OK")
