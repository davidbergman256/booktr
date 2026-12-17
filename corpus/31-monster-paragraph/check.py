"""Oracle for 31-monster-paragraph.

Input (case.json's pdf; var_a/var_b/var_c are siblings, see make_pdf.py): a
"Word Save-as-PDF" novel chapter, A4, Liberation Serif 11 pt justified.
Page 1 has the heading "Eleven: The Night Shift"; then ONE ~15,000-word
paragraph (first-line indent on page 1 only) runs over ~23 pages. It embeds
long URLs, SHA-256/SHA-512 hex digests, a Windows path, e-mail addresses and
one 5,000-character hex (var_a/b) or ACGT (var_c) "word" that Word wrapped
character by character over ~60 lines with no space and no hyphen. Several
page turns fall inside such a token, and one falls at a sentence end (the
next page starts with a capital but WITHOUT a paragraph indent).
Ground truth: var_X.json next to the PDF.

This is an ordinary digital book: nothing to refuse. Judged with
--mock pseudo (TRANSLATE returns "CZ: " + every Latin word of 2+ letters
suffixed "š"), a Czech reader must get:
  1. success (a 'typeset' refusal of a plain Word document is a failure);
  2. every character of the source paragraph printed, in order (compared
     alphanumerically, ignoring "š", the "CZ:" mock prefixes and folios);
  3. nothing printed outside the page: no glyph beyond the paper edge or
     more than a few points into the side margins (long tokens must wrap,
     not run off the page and get clipped);
  4. every URL, digest, path, e-mail and the 5,000-char word verbatim:
     the printed token may wrap across lines (optionally with a hyphen) but
     must contain no space -- spaces inserted inside a wrapped token break
     links and checksums;
  5. the paragraph stays one paragraph: no spurious paragraph break (an
     indented line starting a new paragraph) at page turns of the source;
  6. the prose is translated (mock "š" marks on >= 95% of Latin words).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
pdf_name = Path(str(report.get("pdf") or case["pdf"])).name
truth = json.loads((HERE / Path(pdf_name).with_suffix(".json").name).read_text("utf-8"))
problems: list[str] = []


def fail(msg: str) -> None:
    problems.append(msg)


def alnum(s: str) -> str:
    s = unicodedata.normalize("NFC", s).replace("š", "")
    s = re.sub(r"CZ:\s*", "", s)
    return "".join(c for c in s.casefold() if c.isalnum())


def finish() -> None:
    if problems:
        print(f"FAIL ({len(problems)} problems):")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("OK")
    sys.exit(0)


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
lines_all: list[str] = []          # printed lines in reading order (folios dropped)
overflow: list[str] = []
indented: list[str] = []
for pno, page in enumerate(doc):
    W, H = page.rect.width, page.rect.height
    raw = page.get_text("rawdict", flags=0)  # unclipped: see glyphs printed off the paper too
    rows: list[list] = []  # [baseline, chars]; one printed line = one baseline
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
    page_lines = []
    for y, chars in rows:
        # Stable sort on x rounded to 0.1pt: a ligature's zero-width second
        # component ("fi" -> 'f','i') shares the next glyph's x0 up to float
        # noise and must keep the text order PyMuPDF gives it.
        chars.sort(key=lambda ch: round(ch["bbox"][0], 1))
        visible = [ch for ch in chars if ch["c"].strip()]
        if not visible:
            continue
        x0 = min(ch["bbox"][0] for ch in visible)
        x1 = max(ch["bbox"][2] for ch in visible)
        on_paper = [ch for ch in chars if ch["bbox"][0] < W and ch["bbox"][2] > 0]
        text = "".join(ch["c"] for ch in on_paper if ch["bbox"][2] <= W + 0.5)  # what the reader can see
        if text.strip().isdigit() and y > H - 80:
            continue  # folio
        if x1 > W - 8 or x0 < 8:
            outside = sum(1 for ch in visible if ch["bbox"][2] > W + 0.5 or ch["bbox"][0] < -0.5)
            overflow.append(f"page {pno + 1}: {text.strip()[:45]!r} reaches x={x1:.0f} of {W:.0f}"
                            f" ({outside} glyphs off the paper)")
        page_lines.append((x0, x1, text))
    if page_lines:
        lefts = Counter(round(x0) for x0, _, _ in page_lines)
        left = lefts.most_common(1)[0][0]
        right = Counter(round(x1) for _, x1, _ in page_lines).most_common(1)[0][0]
        for x0, x1, text in page_lines:
            # A new paragraph's first line: indented ~1-2.5 em, running to the measure.
            if 8 <= x0 - left <= 40 and x1 >= right - 30 and len(text.strip()) > 30:
                indented.append(f"page {pno + 1}: {text.strip()[:60]!r}")
    lines_all.extend(t for _, _, t in page_lines)

printed = "\n".join(lines_all)

# 2. all source characters printed in order
src = alnum(truth["paragraph"])
got = alnum(printed)
if src not in got:
    # locate first divergence for a useful message
    best = 0
    probe = 200
    pos = 0
    while pos < len(src):
        frag = src[pos:pos + probe]
        if frag in got:
            pos += probe
            continue
        break
    fail(f"source paragraph not printed completely/in order: first missing text near source char {pos}"
         f" of {len(src)}: {src[pos:pos + 60]!r}")
if alnum(truth["heading"]) not in got:
    fail("chapter heading 'Eleven: The Night Shift' missing")

# 3. nothing off the page
if overflow:
    fail(f"{len(overflow)} printed lines run off the page/into the paper edge, e.g. {overflow[:3]}")

# 4. long tokens verbatim, no inserted spaces
clean = re.sub(r"CZ:\s*", "", unicodedata.normalize("NFC", printed).replace("š", ""))
clean = clean.replace("\u00ad", "").replace("\u200b", "")
broken = []
for tok in truth["tokens"] + [truth["monster"]]:
    pattern = r"(?:-?\n)?".join(re.escape(c) for c in tok)
    if not re.search(pattern, clean):
        broken.append(tok)
if broken:
    shown = [t if len(t) < 90 else t[:40] + "..." + f"({len(t)} chars)" for t in broken[:4]]
    fail(f"{len(broken)} of {len(truth['tokens']) + 1} long tokens (URLs/digests/paths/5000-char word) not printed "
         f"verbatim (space inserted, characters lost or reordered), e.g. {shown}")

# 5. one paragraph
if len(indented) > 1:
    fail(f"the single source paragraph was printed as {len(indented) + 1}+ paragraphs "
         f"(spurious indented paragraph starts: {indented[:4]})")

# 6. translated
latin = re.findall(r"\b[A-Za-zš]{2,}\b", printed)
words = [w for w in latin if len(w.rstrip("š")) >= 2]
marked = sum(1 for w in words if w.endswith("š"))
if not words or marked / len(words) < 0.95:
    fail(f"prose not translated: only {marked}/{len(words)} Latin words carry the mock mark")

finish()
