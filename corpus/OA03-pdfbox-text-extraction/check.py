"""Oracle for OA03-pdfbox-text-extraction.

Input: PDFBOX-3127-RAU4G6QMOVRYBISJU7R6MOVZCRFUO7P4-VFont.pdf (Apache PDFBox
test input, PDFBOX-3127), a one-page English "NOTICE OF PUBLIC HEARING" of the
South Carolina Department of Insurance, printed from Word on Windows through
Acrobat Distiller 9.2. Heading and body are set in an embedded subset of
Arial Unicode MS used as a Type0 font with the *Identity-V* (vertical) CMap
and a proper ToUnicode; every glyph is placed by its own text matrix along
ordinary horizontal lines, upright. Only the parentheses of "Section
38-3-110 (5)" are drawn as the vertical presentation forms U+FE35/U+FE36,
turned 90 degrees. The page renders as plain horizontal English and every
extractor (PyMuPDF, pdfplumber by position, PDFBox) reads it correctly.

Because the glyphs come from a vertical-mode font (pdfminer reports a
negative advance), the app treats the whole page as tategaki CJK columns and
reads it top-to-bottom, right-to-left, turning the notice into letter salad
("c-sn7eedne i 3 s 7 e n l - w d h e b e 5itteo ...") that it translates and
reports as a success.

A correct app reads the page as the horizontal English it is and succeeds
with every body sentence translated (mock "pseudo": "š" after Latin words).
A refusal is wrong: the text layer is perfectly good.

Run with: --mock pseudo
"""
import json
import re
import sys
from pathlib import Path

SOURCE = (
    "NOTICE OF PUBLIC HEARING\n"
    "The South Carolina Department of Insurance will hold a public hearing in accordance with the "
    "requirements of Section 38-3-110 (5) Thursday, April 29, 2010 at The Conference and Business Center "
    "at the Grand Strand Campus of the Horry-Georgetown Technical College, 950 Crabtree Lane, Myrtle Beach, "
    "S.C., 29577 from 5:30 p.m.-7:00 p.m. The purpose of this hearing is to provide an opportunity to discuss "
    "and offer input concerning the status of the coastal property insurance market. The Conference Center "
    "is located one mile south of the Myrtle Beach International Airport between Highway 17 Business and "
    "Highway 17 Bypass. The telephone number for the Conference and Business Center is 843-477-2042."
)

rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
exc = rep.get("exception") or {}
if not rep.get("success"):
    print(f"FAIL: app did not succeed on a readable one-page English notice: {exc.get('type')} "
          f"code={exc.get('code')} detail={str(exc.get('detail'))[:200]!r}")
    sys.exit(1)
out = rep.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but no output PDF")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
text = "\n".join(p.get_text() for p in doc)
flat = re.sub(r"\xad\s*", "", text)
flat = re.sub(r"-\n(?=[A-Za-z])", "", flat)
fail = []

vocab = {w.lower() for w in re.findall(r"[A-Za-z]+", SOURCE)}
body_words = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", SOURCE.split("\n", 1)[1])]
translated = [m.lower() for m in re.findall(r"([A-Za-z]+)š", flat)]
tset = set(translated)

# 1. Every body word (3+ letters) appears translated.
hit = sum(w in tset for w in set(body_words))
share = hit / len(set(body_words))
if share < .9:
    missing = sorted(set(body_words) - tset)
    fail.append(f"only {hit}/{len(set(body_words))} ({share:.0%}) distinct source body words reach the book "
                f"translated; missing e.g. {missing[:12]!r}")

# 2. No letter salad: the translated tokens must be source words, not fragments.
if translated:
    foreign = [t for t in translated if t not in vocab]
    if len(foreign) > max(3, .1 * len(translated)):
        fail.append(f"{len(foreign)}/{len(translated)} translated tokens are not words of the source "
                    f"(letter salad), e.g. {foreign[:12]!r}")
lone = re.findall(r"(?<![A-Za-z])[b-zB-Z](?![A-Za-zš.])", flat.split("\n", 2)[-1] if flat else "")
if len(lone) > 15:
    fail.append(f"{len(lone)} stray single letters in the book text (glyphs read column-wise), "
                f"e.g. {' '.join(lone[:20])!r}")

# 3. Reading order: the sentences keep their order.
order = ["department", "requirements", "thursday", "conference", "technical", "purpose", "opportunity",
         "coastal", "located", "airport", "bypass", "telephone"]
low = flat.lower()
pos = [low.find(w + "š") for w in order]
if all(p >= 0 for p in pos) and pos != sorted(pos):
    fail.append(f"body sentences out of order: positions {dict(zip(order, pos))}")

# 4. Heading present.
if not re.search(r"notice\w*š?\s+of\w*š?\s+public\w*š?\s+hearing", low):
    fail.append("heading 'NOTICE OF PUBLIC HEARING' missing from the book")

if fail:
    for f in fail:
        print("FAIL:", f)
    print("output excerpt:", repr(flat[:400]))
    sys.exit(1)
print(f"OK: {share:.0%} of body words translated, no letter salad, order kept")
