"""Oracle for FA03-sidebar-textbox-baseline-merge.

Input (gen.py): a 3-page A4 Word-style chapter ("Keeping Bees in the City",
Carlito 11 pt body at Word's 1.08 spacing, ~14.5 pt pitch) with a text set
BESIDE the body in a different size, so its baselines interleave with the
body's and every few lines land within ~2 pt of a body baseline:
  quote.pdf  (case PDF) 15 pt italic pull quote boxed at the right edge of the
             body; the body wraps around it with narrower lines;
  left.pdf   8.5 pt italic glossary notes in the left margin;
  right.pdf  shaded 9 pt "Did you know?" text box right of the body.
truth_<variant>.json holds the title, headings, body paragraphs and the box
texts. The variant is chosen from report["pdf"], so the same oracle judges
every variant.

A correct app produces a complete Czech book (harness --mock pseudo: each
Latin word gets "š", paragraphs start with "CZ:"). Judged as the end user:
  * success (an ordinary, readable Word document; any refusal is a failure);
  * manuscript (job_dir/book.json): every body paragraph is ONE translation
    unit containing its exact source text (not split line by line, nothing
    from the box mixed into it); every box text (quote / note / sidebar
    paragraph) is present verbatim in a unit of its own (a sidebar's heading
    may lead its first paragraph), never glued into a body paragraph;
  * output PDF: every heading, body paragraph and box text is printed with
    its words in order (Latin letters, mock "š"/"CZ:" removed), body
    paragraphs in source order, no superscript/subscript letter salad
    ("^", "^(", subscript letters) and at least one "CZ:" per body paragraph.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
variant = Path(str(report.get("pdf") or "quote.pdf")).stem
truth_file = HERE / f"truth_{variant}.json"
if not truth_file.is_file():
    truth_file = HERE / "truth_quote.json"
truth = json.loads(truth_file.read_text("utf-8"))
problems: list[str] = []


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s)).strip()


def latin_sig(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    return "".join(c for c in s if c.isascii() and c.isalnum())


def clip(s: str, n: int = 100) -> str:
    return repr(s if len(s) <= n else s[:n] + "...")


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} {exc.get('code')} {clip(str(exc.get('detail')), 160)}")
if exc.get("type") and exc.get("type") != "BookTrError":
    problems.append(f"unhandled exception {exc.get('type')}: {clip(str(exc.get('message')), 160)}")

paragraphs = [norm(p) for p in truth["paragraphs"]]
boxes = [norm(b) for b in truth["boxes"]]
headings = [norm(h) for h in truth["headings"]]
# Sidebar headings (right.pdf) are the short box entries without a full stop.
box_heads = {b for b in boxes if len(b.split()) <= 4 and not b.endswith(".")}

# --- manuscript ------------------------------------------------------------
job_dir = Path(report.get("job_dir") or "")
book_file = job_dir / "book.json"
if book_file.is_file():
    units: list[str] = []

    def walk(o):
        if isinstance(o, dict):
            for k in ("heading", "text"):
                if isinstance(o.get(k), str):
                    units.append(norm(o[k]))
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.load(book_file.open(encoding="utf-8")))
    for para in paragraphs:
        home = [u for u in units if para in u]
        if not home:
            near = max(units, key=lambda u: len(set(u.split()) & set(para.split())), default="")
            problems.append(f"manuscript has no unit holding body paragraph {clip(para, 60)}; closest: {clip(near, 160)}")
            continue
        extra = norm(home[0].replace(para, " "))
        mixed = [b for b in boxes if b not in box_heads and b in home[0]]
        mixed += [b for b in box_heads if re.search(rf"(^|[.!?] ){re.escape(b)}( |$)", extra)]
        if mixed:
            problems.append(f"box text glued into body paragraph {clip(para, 40)}: {[clip(b, 40) for b in mixed]}")
    for box in boxes:
        if box in box_heads:
            ok = any(u == box or u.startswith(box + " ") for u in units)
        else:
            ok = any(box in u and not any(p in u for p in paragraphs) for u in units)
        if not ok:
            near = max(units, key=lambda u: len(set(u.split()) & set(box.split())), default="")
            problems.append(f"manuscript lacks box text {clip(box, 60)} as a unit of its own; closest: {clip(near, 160)}")
    salad = [u for u in units if "^" in u or re.search(r"[\u2090-\u209c\u1d62-\u1d6a]", u)]
    if salad:
        problems.append(f"{len(salad)} manuscript unit(s) hold super/subscript letter salad, e.g. {clip(salad[0], 160)}")
else:
    problems.append(f"no manuscript at {book_file}")

# --- output PDF ------------------------------------------------------------
out = report.get("output_pdf")
if report.get("success") and out and Path(out).is_file():
    import pymupdf

    doc = pymupdf.open(out)
    printed = "\n".join(ln for page in doc for ln in page.get_text().splitlines() if not ln.strip().isdigit())
    flat = latin_sig(printed.replace("CZ:", " ").replace("š", "").replace("Š", ""))
    for unit in [truth["title"], *headings, *boxes]:
        if latin_sig(unit) not in flat:
            problems.append(f"output PDF lacks (Latin text of) {clip(unit, 80)}")
    last = -1
    for para in paragraphs:
        at = flat.find(latin_sig(para))
        if at < 0:
            problems.append(f"output PDF lacks body paragraph {clip(para, 80)}")
        elif at < last:
            problems.append(f"output PDF prints body paragraph out of order: {clip(para, 60)}")
        else:
            last = at
    if "^" in printed or re.search(r"[\u2090-\u209c\u1d62-\u1d6a]", printed):
        at = printed.find("^")
        problems.append(f"output PDF prints super/subscript letter salad: {clip(printed[max(0, at - 40):at + 80], 140)}")
    if printed.count("CZ:") < len(paragraphs):
        problems.append(f"only {printed.count('CZ:')} 'CZ:' units for {len(paragraphs)} body paragraphs")
elif report.get("success"):
    problems.append(f"success reported but output PDF missing: {out!r}")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print(f"OK ({variant}): body paragraphs and box texts translated as separate, intact units")
