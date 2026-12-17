"""Oracle for 03-ccitt-jbig2-scan (keepers-log-scan.pdf).

Input: an 8-page bilevel 600 dpi scan, no text layer at all. Every page is ONE 1-bit
/ImageMask (odd pages JBIG2Decode generic-region MMR, even pages CCITTFaxDecode G4)
drawn through a Form XObject, trimmed to its ink bounding box like MRC/JBIG2 PDF
compressors do. Pages 1 (title), 2 (5.5 pt copyright notice) and 3 (dedication line)
are sparse, so their masks cover only 29 %, 2 % and 1 % of the page; pages 4-8 cover
~46-49 %. Page 5 also contains a dithered (bilevel) illustration.

Correct behaviour (mock --mock normal, plain-text OCR mock, no figure data):
  * success, no exception;
  * the document is a scan: every one of the 8 pages carries printed text and must go
    to OCR (OCR calls >= 8) - a sparse page is not an "illustration";
  * every OCR result (mock paragraphs "Scanned paragraph number N recovered by OCR." /
    "Second scanned paragraph N.") is in the output, translated ("CZ:" prefix);
  * no untranslated English text scan is pasted into the Czech book: the plain-text
    OCR mock returns no figures, so the only acceptable image in the output is at most
    one picture with a non-strip aspect ratio (the page-5 lighthouse plate, if a fix
    preserves it); no English title-page cover (book.cover must be false because the
    OCR of page 1 returns body text).
"""
import json
import re
import sys

SOURCE_PAGES = 8


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


r = json.load(open(sys.argv[1], encoding="utf-8"))
if not r.get("success"):
    exc = r.get("exception") or {}
    fail(f"app did not succeed on a processable scan: {exc.get('type')} {exc.get('code')} {exc.get('message', '')[:300]}")

ocr = (r.get("api_calls") or {}).get("OCR", 0)
if ocr < SOURCE_PAGES:
    fail(f"only {ocr} OCR calls for {SOURCE_PAGES} image-only scanned pages; sparse pages "
         f"(title/copyright/dedication with small trimmed JBIG2/CCITT masks) skipped OCR")

out = r.get("output") or {}
if out.get("error"):
    fail(f"output unreadable: {out['error']}")
text = "\n".join(p.get("text", "") for p in out.get("pages", []))
flat = re.sub(r"\s+", " ", text)
missing = []
for n in range(1, ocr + 1):
    for s in (f"Scanned paragraph number {n} recovered by OCR.", f"Second scanned paragraph {n}."):
        if f"CZ: {s}" not in flat:
            missing.append(s)
if missing:
    fail(f"{len(missing)} OCR paragraphs missing/untranslated in output, e.g. {missing[:3]}")

book = r.get("book") or {}
if book.get("cover"):
    fail("book keeps the untranslated English scanned title page as a cover image although page 1 OCR returned text")

# Inspect raster images actually placed in the output PDF.
try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf
doc = pymupdf.open(r["output_pdf"])
placed = []
for pno, page in enumerate(doc):
    for info in page.get_image_info(xrefs=True):
        x0, y0, x1, y1 = info["bbox"]
        if x1 - x0 < 2 or y1 - y0 < 2:
            continue
        placed.append((pno + 1, info["width"], info["height"], round(x1 - x0), round(y1 - y0)))
bad = [p for p in placed if not (0.6 <= p[1] / p[2] <= 1.8)]
if bad:
    fail(f"output contains strip/text-shaped scan images (untranslated English text pasted as pictures): "
         f"(page, px_w, px_h, pt_w, pt_h) = {bad}")
if len(placed) > 1:
    fail(f"output contains {len(placed)} images; at most the one illustration plate is acceptable: {placed}")

print(f"OK: {ocr} OCR calls, all OCR paragraphs translated, images={placed}")
