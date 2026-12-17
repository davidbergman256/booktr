"""Oracle for FA15-roman-folio-front-matter.

Input (see make_pdf.py; case PDF var_c.pdf, var_a.pdf / var_b.pdf are sibling
variants judged by the same rules via their var_<v>.json truth): a 34-page
5.5 x 8.5 in trade paperback reprint, "The Salt Roads". Front matter: title
leaf, copyright, dedication, blank, CONTENTS (folio v), epigraph, PREFACE
(vii-x) and INTRODUCTION (xi-xiv), paged in LOWERCASE ROMAN folios; then five
chapters paged in arabic. Section openers carry a drop folio at the bottom
centre; other pages carry a running head on one baseline 38 pt from the top:
the folio in the outer corner and the section name centred in small spaced
capitals ("viii   PREFACE", "INTRODUCTION   xiii"; var_c letterspaces the
roman folio, "v i i i"). The preface ends with a lone signature line
(var_c: "ROBERT HALLORAN" in capitals, then place and date). Paragraphs run on
across page turns mid-sentence. Perfect embedded fonts with ToUnicode.

A correct app treats folios and running heads as page furniture, in the front
matter exactly as in the main matter. With --mock pseudo:
  1. the run succeeds and calls no OCR;
  2. manuscript (job_dir/book.json):
     - no heading or paragraph is a bare page number (arabic, roman, spaced);
     - no paragraph carries a running head (an upper-case section name such
       as PREFACE / INTRODUCTION / a chapter title, alone or with a folio);
     - every source unit (heading, paragraph, signature line) is in ONE entry
       with its words in order (a head must not cut a paragraph at a page turn);
     - headings drawn from page 7 on are only the real ones: PREFACE,
       INTRODUCTION, CHAPTER I..V and the five chapter titles (a lone
       signature line is not a chapter). Pages 1-6 (title leaf, contents,
       epigraph) are not judged for headings.
  3. output PDF: every unit present, intact and in reading order; no line is a
     source folio or a source running head (the output's own folios in the
     bottom tenth are fine).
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

CHAPTERS = ["The Harbour Wall", "Seines and Huers", "The Lifeboat", "Wreckers and Customs Men", "The Last Season"]
HEADS = ["PREFACE", "INTRODUCTION", "CONTENTS"] + [c.upper() for c in CHAPTERS]
ROMAN = r"(?:[ivxlc](?:\s?[ivxlc]){0,5})"
FOLIO = re.compile(rf"(?:\d{{1,4}}|{ROMAN})")
HEAD_RE = re.compile(r"\b(?:" + "|".join(re.escape(h) for h in HEADS) + r")\b")


def clean(s: str) -> str:
    s = re.sub(r"\[\[(?:FN|REF):[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s)).strip()


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(s).casefold())


def contains(seq: list[str], sub: list[str]) -> bool:
    n = len(sub)
    return any(seq[i:i + n] == sub for i in range(len(seq) - n + 1))


ALLOWED_HEADINGS = {norm(h) for h in ["PREFACE", "INTRODUCTION", *CHAPTERS,
                                      *(f"CHAPTER {r}" for r in ["I", "II", "III", "IV", "V"])]}
ALLOWED_HEADINGS |= {norm(f"CHAPTER {r} {t}") for r, t in zip(["I", "II", "III", "IV", "V"], CHAPTERS)}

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
    bogus = []
    for ch in book.get("chapters", []):
        page = ch.get("source_page") or 0
        if ch.get("heading"):
            headings.append(ch["heading"])
            if page >= 7 and norm(ch["heading"]) not in ALLOWED_HEADINGS:
                bogus.append((page, ch["heading"][:40]))
        paras += [p["text"] for p in ch.get("paragraphs", [])]
    folio_heads = [h for h in headings if FOLIO.fullmatch(clean(h))]
    if folio_heads:
        problems.append(f"manuscript: {len(folio_heads)} page numbers became chapter headings: {folio_heads!r}")
    folio_paras = [p for p in paras if FOLIO.fullmatch(clean(p))]
    if folio_paras:
        problems.append(f"manuscript: {len(folio_paras)} page numbers became paragraphs: {folio_paras[:6]!r}")
    leaked = []
    for p in paras:
        for m in HEAD_RE.finditer(clean(p)):
            t = clean(p)
            leaked.append(t[max(0, m.start() - 25):m.end() + 12])
    if leaked:
        problems.append(f"manuscript: {len(leaked)} running heads (with roman folios) left in the text: {leaked[:6]!r}")
    if bogus:
        problems.append(f"manuscript: {len(bogus)} bogus chapter headings from page 7 on "
                        f"(page, heading): {bogus!r}")
    entries = [book.get("title") or ""] + headings + paras
    entry_words = [words(e) for e in entries]
    broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
    if broken:
        problems.append(f"manuscript: {len(broken)}/{len(units)} units are not one intact entry "
                        f"(split at a page turn), e.g. {broken[0][:70]!r}")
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
                        raw = "".join(s["text"] for s in line["spans"])
                        t = clean(raw)
                        if FOLIO.fullmatch(t) and line["bbox"][1] >= height * .9:
                            continue  # the output's own folio
                        if FOLIO.fullmatch(t) or re.fullmatch(rf"(?:{FOLIO.pattern}\s+)?{HEAD_RE.pattern}"
                                                              rf"(?:\s+{FOLIO.pattern})?", t) and FOLIO.search(t) \
                                or re.search(rf"\b{ROMAN}\s+(?:PREFACE|INTRODUCTION)\b|"
                                             rf"\b(?:PREFACE|INTRODUCTION)\s+{ROMAN}\b", t):
                            stray.append((pno, t[-40:]))
                        texts.append(raw)
        if stray:
            problems.append(f"output PDF: {len(stray)} source folios/running heads printed as book text "
                            f"(page, text): {stray[:6]!r}")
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
print(f"OK ({pdf_name}): {len(units)} units intact, front-matter folios and heads dropped")
