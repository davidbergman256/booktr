"""Oracle for 33-annotation-form-text (annot-form-mixed.pdf = make_pdf.py variant a, 5 pages).

Source: a digital English memoir edited in Acrobat Reader, AcroForm flagged as an XFA
(LiveCycle static) form. Native text on every page PLUS prose that exists ONLY outside
the page content streams (pdfium get_text / pdfplumber chars do not see it):
  p1 FreeText "A family memoir by Eleanor Whitcombe" (+ decorative APPROVED stamp)
  p2 FreeText "Editor's addition: Grandfather Tobias ... schooner Wren ..." (+ sticky note)
  p4 two filled multi-line AcroForm text fields answering the printed questions
     ("brass barometer ... Grandmother Philippa", "foghorn at Saltmarsh Light ...")
  p5 FreeText "Mother sealed the windows with candle wax ... Hennessy orchard ..."
All of this is printed on the page as the reader sees it, so the input is processable and
the only acceptable outcome is success with every visible paragraph translated. Sticky-note
popups and the stamp are review markup: NOT required in the output (allowed either way).

Accepted ways to recover annotation/field text: read it from the appearance streams /
field values (pseudo mock -> words end in "š"), or OCR the rendered page (harness OCR mock
-> "Scanned paragraph number N recovered by OCR."); a page counts as covered when its
keywords are present translated, or when enough OCR pages were requested and printed.
Run with --mock pseudo (stock "CZ: <English>" is rejected by the copied-English detector).
"""
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))

if not report.get("success"):
    exc = report.get("exception") or {}
    print(f"FAIL: app did not succeed on a processable PDF: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail') or exc.get('message'))[:300]}")
    sys.exit(1)

import pymupdf

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but output PDF missing:", out)
    sys.exit(1)
doc = pymupdf.open(out)
raw = "\n".join(page.get_text() for page in doc)
text = re.sub(r"\xad\s*\n?|-\n", "", raw).replace("\n", " ").casefold()

# Per source page: {paragraph label: keywords}. A keyword must appear translated
# (pseudo mock appends "š"), so copied English or annotation text left as-is fails.
PAGES = {
    1: {"title": ["lantern", "keeper"], "subtitle (native)": ["coastal", "childhood"],
        "byline (FreeText only)": ["whitcombe", "memoir"]},
    2: {"heading": ["chapter"], "para1": ["paraffin", "sailcloth"], "para2": ["ledger", "drawer"],
        "editor insertion (FreeText only)": ["tobias", "schooner", "wrist"]},
    3: {"para1": ["driftwood", "customers"], "para2": ["kilbrennan", "oar"]},
    4: {"heading": ["reflection"], "question1": ["object", "keep"], "question2": ["sound", "remember"],
        "answer1 (form field only)": ["barometer", "philippa"],
        "answer2 (form field only)": ["foghorn", "saltmarsh"]},
    5: {"heading": ["two"], "para1": ["shingle", "fishermen"],
        "continuation (FreeText only)": ["candle", "hennessy", "orchard"]},
}
NATIVE_ONLY_PAGES = {3}


def present(words):
    return all(re.search(rf"\b{re.escape(w)}š", text) for w in words)


missing = {page: [label for label, words in paras.items() if not present(words)]
           for page, paras in PAGES.items()}
missing = {page: labels for page, labels in missing.items() if labels}
ocr_printed = len(re.findall(r"recovered\S* by\S* ocr", text))
ocr_calls = (report.get("api_calls") or {}).get("OCR", 0)
fail = []
uncovered = [p for p in missing if p in NATIVE_ONLY_PAGES]
ocr_pages = [p for p in missing if p not in NATIVE_ONLY_PAGES]
if ocr_pages and (ocr_calls < len(ocr_pages) or ocr_printed < len(ocr_pages)):
    uncovered += ocr_pages
for page in sorted(uncovered):
    fail.append(f"source page {page}: paragraphs missing/untranslated in output: {missing[page]}")

# No raster copy of an English page (OCR'd page reprinted as a picture): the source
# has no illustrations; at most a decorative stamp may survive as artwork.
images = sum(len(page.get_images()) for page in doc)
if images > 1:
    fail.append(f"output contains {images} raster images; source has no illustrations")
# A sane length: 5 short source pages must not explode.
if len(doc) > 12:
    fail.append(f"output has {len(doc)} pages for a 5-page source")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print("OK: native and annotation/form-field prose all translated")
