"""Oracle for 48-per-glyph-positioning.

Input (var_c.pdf, see make_pdf.py): a 4-page English memoir, A5, printed by a
GDI/XPS-style "print to PDF" path in which EVERY glyph is placed by its own
text matrix (`1 0 c 1 x y Tm <gid> Tj`). There is not a single space glyph
in the file: word spaces exist only as gaps between glyph positions, and body
lines are justified by widening those gaps. Embedded Caladea Regular/Bold
(Type0 Identity-H, full ToUnicode). On top of that:
  * italic passages (subtitle, epigraph, a quoted two-paragraph letter set as
    an inset block quote) use SYNTHETIC italic -- the regular face sheared by
    the per-glyph Tm (c = .25), as Chrome/Skia and Word do when no italic
    face is embedded;
  * var_c only: the CIDFonts have no /W array (default width 1000). Viewers
    do not need widths because every glyph has its own position, so Acrobat,
    Edge and Chrome render the book perfectly.
var_a (upright, correct widths) and var_b (synthetic italic, correct widths)
are milder siblings; this check works for all three (truth = <pdf stem>.json).

A correct app translates what the reader sees. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word of 2+ letters suffixed "š"):
  1. the run succeeds (ordinary digital book; refusing it is not acceptable --
     the page renders perfectly and OCR is available);
  2. manuscript (job_dir/book.json): every visible title line / heading /
     paragraph / quoted-letter paragraph is ONE entry containing its words in
     order: word gaps read as spaces ("the farm sat", not "thefarmsat"),
     doubled letters kept ("Hollow", "will", not "Holow", "wil"), and a
     justified inset block-quote paragraph not cut into one entry per line;
  3. output PDF: each unit present in reading order (alphanumeric stream,
     ignoring the mock's "CZ:"/"š" marks, case and hyphenation);
  4. >= 97 % of the output's words are words of the source (no run-together
     or letter-dropped words).
An app may instead OCR pages whose text layer it cannot trust: when OCR was
called, units missing from the manuscript/output are tolerated as long as
the output holds the mock's OCR text ("Scanned paragraph number N ...") for
every OCR call and still contains no run-together garbage (rule 4, with the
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
        italic = [u for u in broken if u in truth.get("italic", [])]
        vocab = {w for u in units for w in words(u)}
        merged = sorted({w for ew in entry_words for w in ew if w not in vocab and len(w) > 2})[:8]
        problems.append(
            f"manuscript: {len(broken)}/{len(units)} visible units are not one intact entry "
            f"({len(italic)} of them synthetic-italic), e.g. {broken[0][:60]!r}; "
            f"non-source words in manuscript: {merged!r}")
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
                                f"e.g. {missing[0][:60]!r}")
            if order:
                problems.append(f"output PDF: {len(order)} units out of reading order, e.g. {order[0][:60]!r}")
        vocab = {w for u in units for w in words(u)}
        vocab |= {w for w in words(Path(pdf_name).stem) if len(w) > 1}  # generated title page
        if ocr_calls:
            vocab |= OCR_WORDS
        ws = [w for w in words(text) if not w.isdigit()]
        stray = [w for w in ws if w not in vocab]
        if ws and len(stray) / len(ws) > .03:
            problems.append(f"output PDF: {len(stray)}/{len(ws)} words are not words of the source "
                            f"(run-together words / dropped doubled letters), "
                            f"e.g. {sorted(set(stray), key=len, reverse=True)[:8]!r}")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: per-glyph positioned text read as words, synthetic italic intact, every unit translated")
