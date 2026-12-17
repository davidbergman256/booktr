"""Oracle for FA16-intentionally-left-blank-versos (run with --mock pseudo).

Input (see make_pdfs.py): a Word-style duplex report (US Letter, embedded
Liberation fonts, perfect ToUnicode text layer). Chapters start on rectos, so
almost every chapter is followed by a near-blank verso holding only the running
header (book title, left), the folio and a "this page intentionally left blank"
notice; rectos carry the current chapter name as a right-aligned running head;
"PART TWO" is a divider page.
  a_mixed_notice.pdf    "This page intentionally left blank." centred (7 versos)
  b_caps_notice.pdf     "THIS PAGE INTENTIONALLY LEFT BLANK" centred, bold (7 versos)
  c_bracket_notice.pdf  (case PDF) "[This page is intentionally blank]" at the top
                        of 8 versos; Chapter 2's last sentence is cut by a blank
                        verso (a removed foldout): "... are shown in" / blank /
                        "the tables of Appendix A, ...".
Truth = <pdf stem>.json (units in reading order, headings, notice).

A correct app translates the report a reader sees, judged with --mock pseudo:
  1. the run succeeds and does not OCR (perfect digital text);
  2. manuscript (job_dir/book.json): every unit is ONE entry with its words in
     order (the sentence cut by the blank verso is joined again);
  3. the blank-page notice is page furniture: it is never a chapter heading,
     never spliced into another entry, and kept as a standalone entry at most
     once (one stray tolerated);
  4. no spurious or duplicated chapters: every truth heading is an entry exactly
     once (a recto running head repeating the chapter title is furniture) and
     there are at most len(headings) + 1 headings (the title leaf may be one);
  5. output PDF: every unit present in reading order, the notice printed at
     most once, >= 97 % of words are source words.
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
headings: list[str] = truth["headings"]
notice: str = truth["notice"]
problems: list[str] = []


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


NOTICE = norm(notice)
NOTICE_RE = re.compile(r"intentionally", re.I)

api = report.get("api_calls") or {}
exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
if int(api.get("OCR", 0) or 0):
    problems.append(f"OCR called {api.get('OCR')} times on a perfect digital text layer")

job_dir = Path(report.get("job_dir") or "")
book_title = str((report.get("book") or {}).get("title") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    entries: list[str] = []
    found_headings: list[str] = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            found_headings.append(ch["heading"])
            entries.append(ch["heading"])
        entries += [p["text"] for p in ch.get("paragraphs", [])]
    entry_words = [words(e) for e in entries]
    broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
    if broken:
        problems.append(f"manuscript: {len(broken)}/{len(units)} units are not one intact entry "
                        f"(split across a blank verso?), e.g. {broken[0][:70]!r}")
    notice_heads = [h for h in found_headings if NOTICE_RE.search(clean(h))]
    if notice_heads:
        problems.append(f"manuscript: the blank-page notice became {len(notice_heads)} chapter headings "
                        f"({notice_heads[0]!r}): spurious empty chapters")
    standalone = [e for e in entries if norm(e) == NOTICE]
    spliced = [e for e in entries if NOTICE_RE.search(clean(e)) and norm(e) != NOTICE]
    if len(standalone) > 1:
        problems.append(f"manuscript: the blank-page notice {notice!r} kept as {len(standalone)} "
                        f"book entries (page furniture translated as text)")
    if spliced:
        problems.append(f"manuscript: the blank-page notice spliced into {len(spliced)} entries, "
                        f"e.g. {spliced[0][:90]!r}")
    dup = {h: sum(norm(e) == norm(h) for e in entries) for h in headings}
    dup = {h: n for h, n in dup.items() if n > 1}
    if dup:
        problems.append(f"manuscript: chapter titles repeated as extra entries (recto running head kept): "
                        f"{dup!r}")
    real_heads = [h for h in found_headings if not NOTICE_RE.search(clean(h))]
    if len(real_heads) > len(headings) + 1:
        problems.append(f"manuscript: {len(real_heads)} non-notice chapter headings, expected <= "
                        f"{len(headings) + 1}: {[h[:30] for h in real_heads]!r}")
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        with pymupdf.open(out) as doc:
            # Output folios (a lone number line) are not book text.
            text = "\n".join(re.sub(r"(?m)^\s*\d{1,4}\s*$\n?", "", page.get_text()) for page in doc)
        stream = norm(text)
        pos, missing, disorder = 0, [], []
        for u in units:
            key = norm(u)
            at = stream.find(key, pos)
            if at < 0:
                (disorder if key in stream else missing).append(u)
            else:
                pos = at + len(key)
        if missing:
            problems.append(f"output PDF: {len(missing)}/{len(units)} units missing or broken, "
                            f"e.g. {missing[0][:70]!r}")
        if disorder:
            problems.append(f"output PDF: {len(disorder)} units out of reading order, e.g. {disorder[0][:60]!r}")
        n_notice = len(NOTICE_RE.findall(clean(text)))
        if n_notice > 1:
            problems.append(f"output PDF: the blank-page notice is printed {n_notice} times as book text")
        vocab = {w for u in units + truth.get("title_units", []) + [book_title] for w in words(u)}
        out_words = [w for w in words(text) if not w.isdigit()]
        foreign = [w for w in out_words if w not in vocab]
        if out_words and len(foreign) / len(out_words) > .03:
            problems.append(f"output PDF: {len(foreign)}/{len(out_words)} words are not source body words, "
                            f"e.g. {sorted(set(foreign))[:10]!r}")

if problems:
    print(f"FAIL ({pdf_name}):")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print(f"OK ({pdf_name}): {len(units)} units intact, blank-page notices and running heads dropped")
