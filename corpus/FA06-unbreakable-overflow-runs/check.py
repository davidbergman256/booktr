"""Oracle for FA06-unbreakable-overflow-runs.

Input (case.json's pdf; var_a/var_b/var_c are siblings, see make_pdf.py): a
"Word Save-as-PDF" course reader, A4, Liberation Serif 11 pt, left-aligned.
Each lesson quotes one manuscript line in scriptio continua -- Greek uncial,
Old Church Slavonic Cyrillic, Armenian, Georgian and (control) Latin -- set
in DejaVu Serif 9 pt so that one unbroken run of 60-76 letters fills the
source line (~435 pt).  At BookTr's A4/14 pt measure (~482 pt) each such run
is ~600 pt wide.  The exercise sheet (var_a/b) and the workbook (var_c) end
with full-measure answer lines of 82 underscores and "Name: ____" form rows.
Ground truth (every paragraph / run, in order): var_X.json next to the PDF.

This is an ordinary digital document: nothing to refuse.  Judged with
--mock pseudo (TRANSLATE returns "CZ: " + every Latin word suffixed "š"),
a Czech reader must get:
  1. success -- a 'typeset' refusal ("Rendered PDF text differs from the
     reviewed manuscript") of a fully translated, paid-for book is a failure;
  2. nothing printed outside the page: no glyph beyond, or within 8 pt of,
     the paper edge (an unbreakable run must wrap or shrink, not run off the
     paper and get clipped -- silently, for runs with no letters such as
     underscores, which the publication audit ignores);
  3. every manuscript quotation printed verbatim: its letters in order, no
     letter lost or replaced, no space inserted (a line wrap, optionally
     with a hyphen, inside the run is fine);
  4. every English paragraph and heading represented, in order (compared
     alphanumerically, ignoring "š", the "CZ:" mock prefixes and folios);
  5. every answer line / form row kept: as many printed runs of >= 20
     underscores as the source has answer lines;
  6. the prose is translated (mock "š" marks on >= 95% of Latin words).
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
truth = json.loads((HERE / Path(pdf_name).with_suffix(".json").name).read_text("utf-8"))["paragraphs"]
problems: list[str] = []


def fail(msg: str) -> None:
    problems.append(msg)


def finish() -> None:
    if problems:
        print(f"FAIL ({len(problems)} problems):")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("OK")
    sys.exit(0)


def alnum(s: str) -> str:
    s = unicodedata.normalize("NFC", s).replace("š", "")
    s = re.sub(r"CZ:\s*", "", s)
    return "".join(c for c in s.casefold() if c.isalnum())


if not report.get("success"):
    exc = report.get("exception") or {}
    fail(f"run did not succeed: {exc.get('type')} code={exc.get('code')} {str(exc.get('message'))[:200]}")
    if exc.get("type") != "BookTrError":
        fail("failure was not a clean BookTrError (unhandled exception)")
    finish()

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    fail(f"output PDF missing: {out}")
    finish()

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
lines_all: list[str] = []
overflow: list[str] = []
for pno, page in enumerate(doc):
    W, H = page.rect.width, page.rect.height
    raw = page.get_text("rawdict", flags=0)  # unclipped: glyphs printed off the paper too
    rows: list[list] = []
    for block in raw["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for ch in span["chars"]:
                    y = ch["origin"][1]
                    for row in rows:
                        if abs(row[0] - y) < 2:
                            row[1].append(ch)
                            break
                    else:
                        rows.append([y, [ch]])
    rows.sort(key=lambda r: r[0])
    for y, chars in rows:
        chars.sort(key=lambda ch: round(ch["bbox"][0], 1))
        visible = [ch for ch in chars if ch["c"].strip()]
        if not visible:
            continue
        x0 = min(ch["bbox"][0] for ch in visible)
        x1 = max(ch["bbox"][2] for ch in visible)
        text = "".join(ch["c"] for ch in chars)
        if text.strip().isdigit() and y > H - 80:
            continue  # folio
        if x1 > W - 8 or x0 < 8:
            outside = sum(1 for ch in visible if ch["bbox"][2] > W + 0.5 or ch["bbox"][0] < -0.5)
            overflow.append(f"page {pno + 1}: {text.strip()[:40]!r} reaches x={x1:.0f} of {W:.0f}"
                            f" ({outside} glyphs off the paper)")
        lines_all.append(text)

printed = "\n".join(lines_all)

# 2. nothing off the page
if overflow:
    fail(f"{len(overflow)} printed lines run off the page/into the paper edge, e.g. {overflow[:4]}")

# 3. quotations verbatim
clean = unicodedata.normalize("NFC", printed).replace("\u00ad", "").replace("\u200b", "")
clean = re.sub(r"CZ:\s*", "", clean)
runs = [p["run"] for p in truth if p["kind"] == "run" and not set(p["run"]) <= {"_"}]
broken = []
for run in runs:
    pattern = r"[-\u2010]?\n?".join(re.escape(c) for c in run)
    if not re.search(pattern, clean):
        broken.append(run[:24] + f"...({len(run)} letters)")
if broken:
    fail(f"{len(broken)} of {len(runs)} scriptio-continua quotations not printed verbatim "
         f"(letters lost/replaced or spaces inserted): {broken}")

# 4. every paragraph/heading in order
got = alnum(printed)
pos = 0
missing = []
for p in truth:
    want = alnum(p["text"])
    if not want:
        continue
    at = got.find(want, pos)
    if at < 0:
        missing.append(p["text"][:50])
    else:
        pos = at + len(want)
if missing:
    fail(f"{len(missing)} source paragraphs/headings missing or out of order, e.g. {missing[:4]}")

# 5. answer lines kept
want_lines = sum(1 for p in truth if p["kind"] == "run" and "_" * 20 in p["run"])
got_lines = len(re.findall(r"_{20,}", printed))
if got_lines < want_lines:
    fail(f"only {got_lines} of {want_lines} underscore answer lines/form rows printed")

# 6. translated
prose = re.sub(r"[\u00ad\-\u2010]\n", "", printed)  # rejoin hyphenated words
latin = re.findall(r"\b[A-Za-zš]{2,}\b", prose.replace("CZ:", ""))
# a quotation run (the Latin control line) is one "word" wrapped over lines
words = [w for w in latin if 2 <= len(w.rstrip("š")) <= 30]
marked = sum(1 for w in words if w.endswith("š"))
if not words or marked / len(words) < 0.95:
    fail(f"prose not translated: only {marked}/{len(words)} Latin words carry the mock mark")

finish()
