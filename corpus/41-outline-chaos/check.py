"""Oracle for 41-outline-chaos.

Input (outline-chaos.pdf, see make_pdf.py): a 12-page A4 Word-style
"Harbor Point HP-450 Wireless Router - Administrator Reference and FAQ".
Body Carlito 11 pt; numbered headings (16 pt chapter, 14 pt section) sit above
nearly every paragraph, one section heading in three wraps onto a second line;
the FAQ chapter has long 14 pt questions with one-line answers, several of
which start with a number ("24 hours, ...", "10 minutes is how long ...").
Navigation is chaotic, as left by a bookmark plugin / broken export:
  * /Outlines: 500 nested bookmarks (depth 8), ~45% with broken destinations
    (dangling refs, missing named dests, page numbers past the end, empty or
    short dest arrays), a /Next cycle back to the first bookmark, an item whose
    /First points to its grandparent, lying /Count values;
  * Contents page link annotations: valid /XYZ null dests plus broken ones (a
    missing named dest, a dest page that is not in the page tree, a short dest
    array, and a GoTo action whose /Next chain is cyclic; two links carry a
    "Footnote N" tooltip /Contents).
The printed text itself is perfectly ordinary and every PDF viewer shows it.

What a correct app does, judged as the end user (digital English -> run with
--mock pseudo, which appends "š" to Latin words of 2+ letters):
  * success: broken bookmarks/links are navigation metadata only; refusing the
    book (e.g. bad_pdf "maximum recursion depth exceeded") is a failure;
  * every chapter/section heading, FAQ question and body paragraph appears
    translated (pseudo form), in source order, in the output PDF; the printed
    title lines appear on the first output pages;
  * the source has no footnotes: no body text is turned into footnotes
    (book.json footnotes empty), FAQ answers stay right after their question;
  * a heading that wraps onto two lines in the source stays ONE heading: its
    full text is printed on a single output page (not split into two headings
    on two pages);
  * section headings must not each start a new page: the output may have at
    most 3x the source page count + 4 pages (A4, 14 pt; the source is 12 pages).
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
truth_name = "truth_c.json" if case["pdf"] == "var_c.pdf" else "truth.json"
units = [tuple(u) for u in json.loads((HERE / truth_name).read_text("utf-8"))["units"]]
problems: list[str] = []


def pseudo(text: str) -> str:
    return re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\u00ad", "")
    text = re.sub(r"\bCZ:\s*", "", text)
    return "".join(ch for ch in text.casefold() if ch.isalnum())


exc = report.get("exception") or {}
if not report.get("success"):
    print(f"FAIL: ordinary 12-page manual refused because of its bookmarks/links: {exc.get('type')} "
          f"code={exc.get('code')} message={str(exc.get('message'))[:300]!r}")
    sys.exit(1)
out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print(f"FAIL: success reported but no output PDF ({out!r})")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
# Drop folio lines so prose continuing across an output page stays contiguous.
pages = [norm("\n".join(line for line in page.get_text().splitlines()
                        if not re.fullmatch(r"\s*\d{1,4}\s*", line))) for page in doc]
whole = "".join(pages)
source_pages = (report.get("source") or {}).get("page_count") or 12

# 1. Title lines on the first output pages.
front = "".join(pages[:3])
for kind, text in units:
    if kind == "title" and norm(pseudo(text)) not in front:
        problems.append(f"printed title line missing from the first output pages: {text!r}")

# 2. Every heading / question / paragraph translated and in source order.
position = 0
missing = []
for kind, text in units:
    if kind not in ("h1", "h2", "body"):
        continue
    key = norm(pseudo(text))
    found = whole.find(key, position)
    if found < 0:
        anywhere = whole.find(key)
        if anywhere >= 0:
            missing.append(f"{kind} out of order: {text[:70]!r}")
        elif norm(text) in whole and key != norm(text):
            missing.append(f"{kind} untranslated: {text[:70]!r}")
        else:
            missing.append(f"{kind} missing: {text[:70]!r}")
        continue
    position = found + len(key)
if missing:
    problems.append(f"{len(missing)} source units missing/out of order, e.g. {missing[:4]}")

# 3. No invented footnotes.
job_dir = report.get("job_dir")
book_path = Path(job_dir) / "book.json" if job_dir else None
if book_path and book_path.is_file():
    notes = json.loads(book_path.read_text("utf-8")).get("footnotes") or []
    if notes:
        problems.append(f"{len(notes)} body paragraphs turned into footnotes (source has none), "
                        f"e.g. {[n.get('text', '')[:50] for n in notes[:3]]}")

# 4. Wrapped headings stay whole on one page.
split = []
for kind, text in units:
    if kind in ("h1", "h2"):
        key = norm(pseudo(text))
        if key in whole and not any(key in page for page in pages):
            split.append(text[:70])
if split:
    problems.append(f"{len(split)} headings split across output pages (one wrapped heading became two), "
                    f"e.g. {split[:3]}")

# 5. No page per section.
limit = 3 * source_pages + 4
if len(doc) > limit:
    sparse = sum(1 for page in doc if len(page.get_text().strip()) < 120)
    problems.append(f"output has {len(doc)} pages for a {source_pages}-page source (limit {limit}); "
                    f"{sparse} pages hold little more than a heading")

if problems:
    print("FAIL: " + "\n  ".join(problems))
    sys.exit(1)
print(f"OK: {len(doc)} pages, all units translated in order")
