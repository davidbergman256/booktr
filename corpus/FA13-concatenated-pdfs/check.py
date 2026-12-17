"""Oracle for FA13-concatenated-pdfs (run with --mock pseudo).

Input (gen/make.py rebuilds all): an English novella "The Salt Road" (A5, Carlito, Word metadata) that the
user had as two PDFs and joined on Windows with `copy /b part1.pdf+part2.pdf book.pdf`. The file holds two
complete documents back to back: two %PDF headers, two xref sections, two trailers, two %%EOF; part 2's
xref offsets are relative to its own start and both parts reuse the same object numbers.
PDFium/Edge, MuPDF, qpdf and pypdf all show ONLY the last part (3 of 7 pages); pdfminer shows part 1.
  a_copyb_word.pdf        CASE PDF. part 1 = title page + ch.1 (2 pages, JPEG illustration + caption)
                          + ch.2; part 2 = ch.3 (2 pages) + ch.4. Classic xref tables.
  b_copyb_xrefstream.pdf  same halves saved as PDF 1.5 object/xref streams (Word 2013+/Print to PDF).
  c_copyb_three.pdf       three joined parts (front+ch.1-2 / ch.3 / ch.4): the last part is one page.

Judged as the end user (Czech reader of the output PDF), one of:
  (a) success with the WHOLE book: every printed text of every part (title page, 4 headings, 16 body
      paragraphs, caption) present in the output, translated (pseudo mock: "š" suffixes and one "CZ:"
      per entry), in reading order part 1 -> part 2 (-> part 3); the illustration exactly once.
  (b) a clean refusal: BookTrError with a specific code (not 'unknown'), no paid API calls, no output PDF,
      and the job not left 'running' (it would be offered for resume on every launch and fail again).
Translating only the last joined part and reporting success is a false success: the first half of the
book (with its title page and illustration) silently disappears.
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
name = Path(report.get("pdf", "")).name
variant = name[0] if name[:1] in "abc" and name[1:2] == "_" else "a"
problems: list[str] = []
exc = report.get("exception") or {}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL FA13-concatenated-pdfs [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK FA13-concatenated-pdfs [{name}] ({label})")
    sys.exit(0)


parts = truth["parts"][variant]
calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v}
out = report.get("output_pdf")
status = (report.get("job_status") or {}).get("status")

if not report.get("success"):
    if exc.get("type") != "BookTrError":
        problems.append(f"not a clean refusal: {exc.get('type')} {str(exc.get('message'))[:200]!r}")
    elif exc.get("code") in (None, "", "unknown"):
        problems.append(f"uncategorised refusal (code={exc.get('code')!r}): {str(exc.get('detail'))[:160]!r}")
    if calls:
        problems.append(f"paid API calls for a refused file: {calls}")
    if out and Path(out).exists():
        problems.append(f"output PDF written for a refused file: {out}")
    if status == "running":
        problems.append(f"refusal ({exc.get('code')}: {str(exc.get('detail'))[:80]!r}) is not permanent: job left "
                        "in status 'running', offered for resume on every launch and failing again")
    done("clean refusal")

# ---- success: the whole book must be there -------------------------------------------------------
texts: list[str] = []
images = 0
if out and Path(out).exists():
    import pymupdf
    with pymupdf.open(out) as doc:
        for page in doc:
            texts.append(page.get_text())
            images += len(page.get_images(full=True))
else:
    problems.append(f"success reported but no output PDF ({out!r})")
    for page in (report.get("output") or {}).get("pages", []):
        texts.append(page.get("text", ""))
        images += page.get("images", 0)
whole = "\n".join(texts)
flat = norm(whole)

missing_by_part: list[list[str]] = []
cursor = 0
order_breaks = []
for pi, part in enumerate(parts, 1):
    lost = []
    for page in part:
        for t in page:
            key = norm(t)
            pos = flat.find(key)
            if pos < 0:
                lost.append(t)
            else:
                if pos < cursor:
                    order_breaks.append(t)
                cursor = max(cursor, pos)
    missing_by_part.append(lost)
for pi, lost in enumerate(missing_by_part, 1):
    total = sum(len(p) for p in parts[pi - 1])
    if lost:
        problems.append(f"joined part {pi}: {len(lost)}/{total} printed texts missing from the output, e.g. "
                        f"{[t[:50] for t in lost[:3]]}")
if order_breaks:
    problems.append(f"{len(order_breaks)} texts out of reading order, e.g. {order_breaks[0][:60]!r}")

body = [t for part in parts for page in part for t in page if len(t.split()) >= 8]
cz = whole.count("CZ:")
if cz < len(body):
    problems.append(f"only {cz} translated entries ('CZ:') for {len(body)} source body paragraphs")
pseudo = sum(1 for w in whole.split() if w.endswith("š") or w.rstrip(".,:;!?").endswith("š"))
if pseudo < 300:
    problems.append(f"output barely translated ({pseudo} pseudo-Czech words; the whole book has ~540)")
if images != 1:
    problems.append(f"illustration appears {images}x in the output (expected exactly once, from joined part 1)")
if norm(truth["title"]) not in flat:
    problems.append(f"book title {truth['title']!r} (title page of joined part 1) missing from the output")
warnings = (report.get("extraction_report") or {}).get("warnings") or []
if problems and not warnings:
    problems.append("no warning at all: the run reports success although part of the file was dropped")
done("whole book translated")
