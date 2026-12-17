"""Oracle for 40-metadata-title-chaos.

Input ("Microsoft Word - Document1.pdf", see make_pdf.py): a 4-page English
short story ("The Lighthouse Keeper's Daughter" by Margaret A. Hollis) as the
Adobe PDF printer writes it from an unsaved Word document: Info /Title is the
boilerplate "Microsoft Word - Document1" (UTF-16BE) and the printer's default
file name is that same boilerplate; XMP dc:title carries the real title; /Author
holds a U+202E RTL override, /Keywords CR/LF/TAB/BEL, /Subject is 5,000 chars.
Page 1 prints the real title and author; pages 2-4 hold three chapters (nine
paragraphs) and one JPEG illustration with a caption.

What a correct app does, judged as the end user (digital English -> run with
--mock pseudo, which appends "š" to Latin words):
  * success (this is a perfectly ordinary book; any refusal is a failure);
  * every heading/paragraph/caption present, translated (pseudo markers), and
    each body paragraph printed once; the illustration exactly once, intact;
  * no metadata garbage leaks into the book: no U+FFFD, RTL overrides or
    control characters in the text or the output PDF's document title;
  * the book is NOT presented as "Microsoft Word - Document1": neither the
    first output page (generated title page) nor the output PDF's document
    title may show that producer boilerplate, and the real title must appear on
    the first output page or the one after it.  The real title is available to
    the app both printed on page 1 and in XMP dc:title.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
units: list[str] = truth["units"]
title = truth["title"]
problems: list[str] = []
BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069\ufffd]")
BOILERPLATE = ("microsoftword", "document1")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s).replace("\u00ad", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "").replace("Š", "")
    return "".join(ch for ch in s.casefold() if ch.isalnum())


exc = report.get("exception") or {}
if not report.get("success"):
    print(f"FAIL: ordinary 4-page book refused: {exc.get('type')} code={exc.get('code')} "
          f"message={str(exc.get('message'))[:300]!r}")
    sys.exit(1)
out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print(f"FAIL: success reported but no output PDF ({out!r})")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
pages = [p.get_text() for p in doc]
raw = "\n".join(pages).replace("\u00ad\n", "").replace("\u00ad", "")
stream = norm(raw)
flat = " ".join(raw.split())

if BAD_CHARS.search(raw):
    problems.append(f"output text contains control/bidi-override/U+FFFD chars: {BAD_CHARS.findall(raw)[:5]!r}")

missing = [u for u in units if norm(u) not in stream]
if missing:
    problems.append(f"{len(missing)}/{len(units)} headings/paragraphs/caption missing or garbled, e.g. {missing[0][:70]!r}")
body = units[2:]
dup = [u for u in body if stream.count(norm(u)) > 1]
if dup:
    problems.append(f"{len(dup)} body units printed more than once, e.g. {dup[0][:60]!r}")
untranslated = [u for u in body if " ".join(u.split()[:5]) in flat]
if untranslated:
    problems.append(f"{len(untranslated)} units left in plain English, e.g. {untranslated[0][:60]!r}")

images = []
for page in doc:
    for info in page.get_image_info():
        w = info["bbox"][2] - info["bbox"][0]
        h = info["bbox"][3] - info["bbox"][1]
        if w > 40 and h > 40:
            images.append((round(w), round(h)))
if len(images) != 1:
    problems.append(f"expected the illustration exactly once, found {len(images)} placements {images}")
elif not 1.1 < images[0][0] / images[0][1] < 1.6:
    problems.append(f"illustration distorted/cropped: placed {images[0]} (source is 4:3)")

doc_title = doc.metadata.get("title") or ""
if BAD_CHARS.search(doc_title):
    problems.append(f"output PDF document title contains control/bidi chars: {doc_title[:80]!r}")
if any(b in norm(doc_title) for b in BOILERPLATE):
    problems.append(f"output PDF document title is producer boilerplate: {doc_title[:80]!r} (real title: {title!r})")
first = norm(pages[0]) if pages else ""
if any(b in first for b in BOILERPLATE):
    problems.append(f"first output page presents the book as {' '.join(pages[0].split())[:80]!r} "
                    f"instead of {title!r}")
if norm(title) not in norm("\n".join(pages[:2])):
    problems.append(f"real title {title!r} not on the first two output pages")

if problems:
    print("FAIL: " + "; ".join(problems))
    sys.exit(1)
print(f"OK: complete translated book, illustration once, real title {title!r} up front, no metadata garbage")
