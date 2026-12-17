"""Oracle for 49-justified-wordspacing.

Input (var_c.pdf by default, see make_pdf.py): "The Quiet Harbour", a 4-page
English essay booklet (A5) written the way iText/PDFlib-style engines and
`awidthshow` print drivers write justified text: each line is one text object
in an embedded TrueType WinAnsi subset (Liberation Serif) with real code-32
spaces; justification slack is carried by Tw (word spacing) and Tc (character
spacing: a loose base tracking plus a per-line share of the slack), and the
title lines, headings and running header are heavily tracked with Tc.
  var_a  glyphs written left to right
  var_b  each line's WORDS written last-to-first (one Tm + Tj per word)
  var_c  each line is one TJ array whose GLYPHS are written right-to-left
         (last letter first, positive kerning numbers step back), so the
         content-stream order of an English line is reversed. Every viewer
         (Acrobat, Edge, Chrome, PDFium rendering) shows a normal page; only
         stream-order text extraction (PDFium's text page, copy/paste in some
         viewers) reads it backwards ("ehT sub morf").
The truth (<pdf stem>.json) lists every visible unit in reading order.

A correct app translates what the reader sees. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word suffixed "š"):
  1. the run succeeds (an ordinary digital book that renders perfectly);
  2. manuscript (job_dir/book.json): every title line / heading / paragraph is
     ONE entry containing its words in order (no reversed letters, no
     paragraphs fused across boundaries);
  3. output PDF: each unit present in reading order (alphanumeric stream,
     ignoring "CZ:"/"š" marks, case and hyphenation);
  4. >= 97 % of the output's words are words of the source (no mirrored
     "eht"/"morf" garbage, no letter-split "T H E");
  5. the running header "THE QUIET HARBOUR" (on every body page) is not
     translated as body text on each page: the phrase appears at most twice
     in the output (title page + one generated title).
An app may instead OCR pages whose text layer it cannot trust: when OCR was
called, units missing from the manuscript/output are tolerated as long as the
output holds the mock's OCR text for every OCR call and rule 4 holds (with the
OCR mock's words added to the vocabulary).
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
pdf_name = Path(str(report.get("pdf") or case["pdf"])).name
truth_path = HERE / Path(pdf_name).with_suffix(".json").name
if not truth_path.is_file():
    truth_path = HERE / Path(case["pdf"]).with_suffix(".json").name
truth = json.loads(truth_path.read_text("utf-8"))
units: list[str] = truth["units"]
problems: list[str] = []
OCR_WORDS = {"scanned", "paragraph", "number", "recovered", "by", "ocr", "second"}


def clean(s: str) -> str:
    s = re.sub(r"\[\[(?:FN|REF):[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(s).casefold())


def contains(seq: list[str], sub: list[str]) -> bool:
    n = len(sub)
    return any(seq[i:i + n] == sub for i in range(len(seq) - n + 1))


vocab = {w for u in units for w in words(u)}
ocr_calls = int((report.get("api_calls") or {}).get("OCR", 0) or 0)
exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    entries = [book.get("title") or ""]
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            entries.append(ch["heading"])
        entries += [p["text"] for p in ch.get("paragraphs", [])]
    entry_words = [words(e) for e in entries]
    broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
    if broken and not ocr_calls:
        foreign = sorted({w for ew in entry_words for w in ew if w not in vocab and len(w) > 2})
        problems.append(
            f"manuscript: {len(broken)}/{len(units)} visible units are not one intact entry, "
            f"e.g. {broken[min(3, len(broken) - 1)][:60]!r}; {len(foreign)} non-source words in "
            f"manuscript, e.g. {foreign[:8]!r}")
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        with pymupdf.open(out) as doc:
            text = "\n".join(page.get_text() for page in doc)
        stream = norm(text)
        if ocr_calls:
            found = len(set(re.findall(r"Scanned paragraph number (\d+)", text)))
            if found < ocr_calls:
                problems.append(f"output PDF: only {found} of {ocr_calls} OCR'd pages' text printed")
        else:
            pos, missing, order = 0, [], []
            for u in units:
                key = norm(u)
                if key not in stream:
                    missing.append(u)
                    continue
                at = stream.find(key, pos)
                if at < 0:
                    order.append(u)
                else:
                    pos = at + len(key)
            if missing:
                problems.append(f"output PDF: {len(missing)}/{len(units)} units absent or garbled, "
                                f"e.g. {missing[min(3, len(missing) - 1)][:60]!r}")
            if order:
                problems.append(f"output PDF: {len(order)} units out of reading order, e.g. {order[0][:60]!r}")
        allowed = vocab | {w for w in words(Path(pdf_name).stem) if len(w) > 1}  # generated title page
        if ocr_calls:
            allowed |= OCR_WORDS
        ws = [w for w in words(text) if not w.isdigit()]
        stray = [w for w in ws if w not in allowed]
        if ws and len(stray) / len(ws) > .03:
            problems.append(f"output PDF: {len(stray)}/{len(ws)} words are not words of the source "
                            f"(reversed/mirrored or letter-split text), "
                            f"e.g. {sorted(set(stray), key=len, reverse=True)[:8]!r}")
        header = len(re.findall(r"the\s+quiet\s+harbour", clean(text), re.I))
        if header > 2:
            problems.append(f"output PDF: running header 'THE QUIET HARBOUR' printed {header} times "
                            f"(translated as body text on each page)")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: Tw/Tc-justified text read in visual order, every unit translated once")
