"""Oracle for O04-pypdf-sample-files (run with --mock pseudo).

Input: tagged.pdf from py-pdf/sample-files (030-tagged-pdf), a 3-page tagged A4 document
(Helvetica, real text layer, /StructTreeRoot, /MarkInfo, header/footer marked as
/Artifact Pagination). Page 1: heading "Structure destinations" + one sentence. Page 2:
heading "A figure", a colour-swatch figure (a 4x2-pixel RGB image, 8 coloured cells,
drawn at 200x100 pt with no /Interpolate - every viewer shows 8 crisp blocks), and a
paragraph that continues on page 3. Page 3: two more sentences (one drawn from a form
XObject). Running header "Tagged PDF sample" and footer "Page N of 3" on every page.

A correct Windows app, judged as the Czech reader of the output:
  * succeeds (ordinary digital document, nothing unprocessable);
  * every body heading/sentence is present and translated (pseudo mock: Latin words of
    2+ letters get an "s-caron" suffix) - >= 90% of body words, every paragraph found;
    the running header/footer may be dropped;
  * the swatch figure appears exactly once, with the source aspect ratio (2:1, +-3%),
    showing the same 8 colours in the same 4x2 arrangement (rendered cell centres within
    a tolerance), on the page that carries the translated "A figure" heading;
  * no garbage: at most 5 output pages, no U+FFFD.
Failure modes this catches: a false "typeset" refusal of a perfectly good book (the
illustration audit rejecting a tiny scaled-up image), a lost/duplicated/distorted figure.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
problems: list[str] = []

BODY = [
    "Structure destinations",
    "This paragraph links to the figure on page 2.",
    "A figure",
    "This paragraph starts on page 2 and continues on page 3.",
    "This text is drawn by a form XObject.",
    "Back to the first page",
]
# Source image pixels (row-major, 4x2), as printed by every viewer.
SWATCH = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200),
          (245, 130, 48), (145, 30, 180), (70, 240, 240), (240, 50, 230)]


def done():
    if problems:
        print("FAIL O04-pypdf-sample-files [tagged.pdf]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("OK O04-pypdf-sample-files [tagged.pdf]")
    sys.exit(0)


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(
        "no Czech book: run failed with "
        f"{exc.get('type')}({exc.get('code')}): {exc.get('detail') or exc.get('message')}"
        " - an ordinary 3-page digital document with one figure must be translated")
    done()

out_path = report.get("output_pdf") or (report.get("output") or {}).get("path")
if not out_path or not Path(out_path).is_file():
    problems.append(f"success reported but output PDF missing: {out_path!r}")
    done()

doc = pymupdf.open(out_path)
if doc.page_count > 5:
    problems.append(f"{doc.page_count} output pages for a 3-page source")
texts = [unicodedata.normalize("NFC", doc[i].get_text()) for i in range(doc.page_count)]
full = "\n".join(texts)
if "\ufffd" in full:
    problems.append("output contains U+FFFD replacement characters")


def words(s: str) -> list[str]:
    return re.findall(r"[A-Za-z]{2,}", s)


# Translated words seen in output (pseudo mock: word + "š").
flat = re.sub(r"\s+", " ", full)
translated = [w.casefold() for w in re.findall(r"([A-Za-z]{2,})š", flat)]
pool: dict[str, int] = {}
for w in translated:
    pool[w] = pool.get(w, 0) + 1
need = [w.casefold() for s in BODY for w in words(s)]
hit = 0
for w in need:
    if pool.get(w, 0) > 0:
        pool[w] -= 1
        hit += 1
if hit < 0.9 * len(need):
    problems.append(f"only {hit}/{len(need)} source body words appear translated in the output")
seq = " " + " ".join(translated) + " "
for s in BODY:
    if " " + " ".join(w.casefold() for w in words(s)) + " " not in seq:
        problems.append(f"source paragraph not found translated: {s!r}")

# Figure: exactly one picture, aspect 2:1, same 8 colours, on the "A figure" page.
placements = []
for i in range(doc.page_count):
    for info in doc[i].get_image_info(xrefs=True):
        r = pymupdf.Rect(info["bbox"])
        if r.width > 2 and r.height > 2:
            placements.append((i, r))
if len(placements) != 1:
    problems.append(f"the single source figure is printed {len(placements)} times in the output")
else:
    page_no, rect = placements[0]
    ratio = rect.width / rect.height
    if abs(ratio / 2.0 - 1) > 0.03:
        problems.append(f"figure distorted: aspect {ratio:.3f}, source 2.000")
    if not re.search(r"figureš", texts[page_no]):
        problems.append(f"figure on output page {page_no + 1}, not on the page of its heading 'A figure'")
    pix = doc[page_no].get_pixmap(clip=rect, dpi=144, alpha=False)
    bad = []
    for n, want in enumerate(SWATCH):
        cx = int((n % 4 + 0.5) / 4 * pix.width)
        cy = int((n // 4 + 0.5) / 2 * pix.height)
        got = pix.pixel(min(cx, pix.width - 1), min(cy, pix.height - 1))[:3]
        if max(abs(a - b) for a, b in zip(got, want)) > 30:
            bad.append((n, want, got))
    if bad:
        problems.append(f"figure colours/arrangement differ from the source swatch: {bad}")
done()
