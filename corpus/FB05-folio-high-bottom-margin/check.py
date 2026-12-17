"""Oracle for FB05-folio-high-bottom-margin.

Input var_c.pdf (see make_pdf.py): a 3-page US Letter essay ("Notes from a
Lighthouse Keeper", title + 3 chapters, 19 paragraphs) exported from Word:
body paragraphs formatted 10 pt Times-like, while the footer's PAGE field
keeps the 12 pt "Footer" style. Each page prints a bare folio "1".."3"
centred with its baseline 51 pt above the bottom edge (glyph box ends at
0.939 H, i.e. inside the 0.95 H band) and drawn first in the content stream.
Perfect embedded fonts with ToUnicode; no images.

A correct app translates the essay, not the page numbers. With --mock pseudo:
  1. the run succeeds (ordinary digital document) and calls no OCR;
  2. manuscript (job_dir/book.json): no chapter heading and no paragraph is
     a bare page number; at most 4 headings (title + 3 chapters); every
     source paragraph/heading is ONE entry with its words in order (a folio
     must not cut a paragraph that runs over a page turn);
  3. output PDF: every unit present in reading order; no line consisting of a
     bare number except the output's own folios in the bottom margin.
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
folios: list[str] = truth["folios"]
problems: list[str] = []
FOLIO = re.compile(r"(?:\d{1,4}|[ivxlc]{1,6})")


def clean(s: str) -> str:
    s = re.sub(r"\[\[(?:FN|REF):[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s).strip()


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(s).casefold())


def contains(seq: list[str], sub: list[str]) -> bool:
    n = len(sub)
    return any(seq[i:i + n] == sub for i in range(len(seq) - n + 1))


api = report.get("api_calls") or {}
exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
if int(api.get("OCR", 0) or 0):
    problems.append(f"OCR called {api.get('OCR')} times on a perfect digital text layer")

job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    headings, paras = [], []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            headings.append(ch["heading"])
        paras += [p["text"] for p in ch.get("paragraphs", [])]
    folio_heads = [h for h in headings if FOLIO.fullmatch(clean(h))]
    if folio_heads:
        problems.append(f"manuscript: {len(folio_heads)} page numbers became chapter headings: {folio_heads!r}")
    folio_paras = [p for p in paras if FOLIO.fullmatch(clean(p))]
    if folio_paras:
        problems.append(f"manuscript: {len(folio_paras)} page numbers became paragraphs: {folio_paras[:6]!r}")
    if len(headings) > 4:
        problems.append(f"manuscript: {len(headings)} chapter headings (expected <= 4): "
                        f"{[h[:20] for h in headings]!r}")
    entries = [book.get("title") or ""] + headings + paras
    entry_words = [words(e) for e in entries]
    broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
    if broken:
        problems.append(f"manuscript: {len(broken)}/{len(units)} units are not one intact entry, "
                        f"e.g. {broken[0][:70]!r}")
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        stray, texts = [], []
        with pymupdf.open(out) as doc:
            for pno, page in enumerate(doc, 1):
                height = page.rect.height
                for block in page.get_text("dict")["blocks"]:
                    for line in block.get("lines", []):
                        t = clean("".join(s["text"] for s in line["spans"]))
                        if FOLIO.fullmatch(t):
                            if line["bbox"][1] >= height * .9:
                                continue  # the output's own folio
                            stray.append((pno, t, round(line["bbox"][1])))
                        texts.append("".join(s["text"] for s in line["spans"]))
        if stray:
            problems.append(f"output PDF: {len(stray)} source page numbers printed as book text "
                            f"(page, text, y): {stray[:6]!r}")
        stream = norm("\n".join(texts))
        pos, missing, disorder = 0, [], []
        for u in units:
            key = norm(u)
            at = stream.find(key, pos)
            if at < 0:
                (disorder if key in stream else missing).append(u)
            else:
                pos = at + len(key)
        if missing:
            problems.append(f"output PDF: {len(missing)}/{len(units)} units missing or split, "
                            f"e.g. {missing[0][:60]!r}")
        if disorder:
            problems.append(f"output PDF: {len(disorder)} units out of reading order, e.g. {disorder[0][:60]!r}")

if problems:
    print(f"FAIL ({pdf_name}):")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print(f"OK ({pdf_name}): {len(units)} units intact, {len(folios)} folios dropped")
