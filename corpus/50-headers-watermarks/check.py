"""Oracle for 50-headers-watermarks.

Input (var_b.pdf by default, see make_pdf.py): a 7-page A5 "advance reader
copy" of a short novel (4 chapters, 28 body paragraphs, embedded Liberation
fonts, perfect ToUnicode text layer). Every page carries
  * a running header on one baseline: "The Salt Road - Advance Reader Copy"
    at the left and the current chapter ("Chapter One".."Chapter Four") at
    the right, over a hairline rule;
  * a footer: "Uncorrected proof - not for resale" left, "Page N of 7" right
    (8pt, baseline 30pt above the A5 bottom edge);
  * a large diagonal watermark drawn as real text:
      var_a  Word style: 110pt light-grey "DRAFT" at 45 deg, painted BEFORE
             the body, tagged /Artifact /Subtype /Watermark;
      var_b  Acrobat "Add Watermark" style: 60pt red "CONFIDENTIAL" at 55 deg,
             30 % fill opacity, painted ON TOP of the body inside an optional
             content group named "Watermark" (ON in the default view);
      var_c  like var_b but "ADVANCE / READER COPY" in two diagonal lines set
             one glyph per text object, grey at 50 % opacity.
Truth = <pdf stem>.json: units (title, byline, 4 headings, 28 paragraphs, in
order), the watermark words and the running-furniture phrases.

A correct app translates the book a reader sees, not the page furniture.
Judged with --mock pseudo (TRANSLATE returns "CZ: " + Latin words + "š"):
  1. the run succeeds (ordinary digital book; refusing it is wrong) and does
     not OCR anything (the text layer is perfect);
  2. manuscript (job_dir/book.json): every unit is ONE entry holding its
     words in order (no watermark letters spliced into words, no two body
     lines interleaved, no paragraph cut at each line), at most 5 chapter
     headings (title + 4 chapters) and no entry that is only watermark
     letters;
  3. output PDF: every unit present, in reading order (alphanumeric stream,
     ignoring the mock's "CZ:"/"š" marks, case and hyphenation);
  4. >= 97 % of the output's words are words of the source body (no
     run-together/interleaved words, no stray watermark letters);
  5. page furniture is not printed as book text: the running header/footer
     phrases appear at most once each in the output (one stray is
     tolerated), and no output line is a lone capital letter.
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
furniture: list[str] = truth["furniture"]
watermark: list[str] = truth["watermark"]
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


wm_letters = set("".join(watermark).replace(" ", "").upper())

def watermark_only(text: str) -> bool:
    t = re.sub(r"[\s\W_]", "", clean(text))
    return bool(t) and set(t.upper()) <= wm_letters and len(t) <= 4


api = report.get("api_calls") or {}
exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
if int(api.get("OCR", 0) or 0):
    problems.append(f"OCR called {api.get('OCR')} times on a perfect digital text layer")

job_dir = Path(report.get("job_dir") or "")
title = str((report.get("book") or {}).get("title") or "")  # job title, printed on the title page
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    entries = [book.get("title") or ""]
    headings = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            headings.append(ch["heading"])
            entries.append(ch["heading"])
        entries += [p["text"] for p in ch.get("paragraphs", [])]
    entry_words = [words(e) for e in entries]
    broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
    if broken:
        vocab = {w for u in units for w in words(u)}
        odd = sorted({w for ew in entry_words for w in ew if w not in vocab and len(w) > 2})[:8]
        problems.append(f"manuscript: {len(broken)}/{len(units)} units are not one intact entry, "
                        f"e.g. {broken[0][:60]!r}; non-source words: {odd!r}")
    if len(headings) > 5:
        problems.append(f"manuscript: {len(headings)} chapter headings (expected <= 5), "
                        f"e.g. {[h[:20] for h in headings[:12]]!r}")
    lone = [e for e in entries[1:] if watermark_only(e)]  # entries[0]: job title (file name)
    if lone:
        problems.append(f"manuscript: {len(lone)} entries are watermark letters only, e.g. {lone[:8]!r}")
    stray = [e[:50] for e in entries if any(f.casefold() in clean(e).casefold() for f in furniture)]
    if len(stray) > 1:
        problems.append(f"manuscript: running header/footer kept as book text in {len(stray)} entries, "
                        f"e.g. {stray[:2]!r}")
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
        pos, missing, disorder = 0, [], []
        for u in units:
            key = norm(u)
            at = stream.find(key, pos)
            if at < 0:
                (disorder if key in stream else missing).append(u)
            else:
                pos = at + len(key)
        if missing:
            problems.append(f"output PDF: {len(missing)}/{len(units)} units missing or garbled, "
                            f"e.g. {missing[0][:60]!r}")
        if disorder:
            problems.append(f"output PDF: {len(disorder)} units out of reading order, e.g. {disorder[0][:60]!r}")
        vocab = {w for u in units + [title] for w in words(u)}
        out_words = [w for w in words(text) if not w.isdigit()]
        foreign = [w for w in out_words if w not in vocab]
        if out_words and len(foreign) / len(out_words) > .03:
            problems.append(f"output PDF: {len(foreign)}/{len(out_words)} words are not source body words "
                            f"(furniture/watermark/garbage), e.g. {sorted(set(foreign))[:10]!r}")
        for phrase in furniture:
            n = norm(text).count(norm(phrase))
            if n > 1:
                problems.append(f"output PDF: running furniture {phrase!r} printed {n} times as book text")
        lone_lines = [ln for ln in text.splitlines() if re.fullmatch(r"CZ:\s*[A-Z]{1,2}š?", ln.strip())]
        if lone_lines:
            problems.append(f"output PDF: {len(lone_lines)} lines are stray watermark letters, "
                            f"e.g. {lone_lines[:6]!r}")

if problems:
    print(f"FAIL ({pdf_name}):")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print(f"OK ({pdf_name}): {len(units)} units intact, no furniture or watermark text")
