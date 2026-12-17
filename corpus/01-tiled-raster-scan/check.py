"""Oracle for 01-tiled-raster-scan (GitHub issue #2 repro).

Input: tiled-grid.pdf, a 2-page English academic article produced by "Microsoft: Print To PDF"
with NO text layer; every page is 30 JPEG tiles (1275x220 px @ 300 DPI, 2 cols x 15 rows),
so no single image covers more than 3.3% of the page. Each page has a captioned historical map
straddling ~10 tiles and mixed-script words (Arabic, Hebrew, Greek, Latin diacritics).
The harness runs with --ocr-truth ocr-truth.json (OCR mock returns the page layout with
abridged <=7-word blocks -- see make_pdf.TRUTH for why -- and one figure bbox per page; both pages share the same skeleton so concurrency-induced
round-robin order does not matter).

A correct Windows app must: OCR both pages, translate every body paragraph and caption
(mock: "CZ: <source>"), keep page 1 as article text (not an image cover), emit each map
once and intact (no tile strips, no page-sized English rasters), keep the mixed-script
characters with real glyphs, and report success only when all of that holds.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
fail = []


def bad(msg):
    fail.append(msg)


rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = [json.loads(t) for t in json.loads((HERE / "ocr-truth.json").read_text("utf-8"))]
exc = rep.get("exception") or {}

if not rep.get("success"):
    print(f"FAIL: app did not succeed on an OCR-able tiled scan: {exc.get('type')} "
          f"code={exc.get('code')} msg={str(exc.get('message'))[:300]}")
    sys.exit(1)

calls = rep.get("api_calls", {})
if calls.get("OCR", 0) < 2:
    bad(f"tiled image-only pages were not OCR'd (api_calls={calls})")

book = rep.get("book") or {}
if book.get("cover"):
    bad("page 1 (article start with title/abstract/body) was classified as a decorative cover")
if book.get("paragraphs", 0) < 6:
    bad(f"book has only {book.get('paragraphs')} paragraphs; source body has "
        f"{sum(1 for t in truth for b in t['blocks'] if b['type'] == 'paragraph')}")

import pymupdf  # noqa: E402

out = rep.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: no output PDF")
    sys.exit(1)
doc = pymupdf.open(out)


def norm(s):
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("­", "").replace("‐", "-")
    s = re.sub(r"-\s*\n", "", s)
    return re.sub(r"[\s\-]+", "", s)


full = "\n".join(p.get_text() for p in doc)
flat = norm(full)

# 1. every truth paragraph / caption / heading translated (starts with CZ: + Latin run)
def ltr_run(text, n=7):
    words = text.split()
    run = []
    for w in words:
        if any(unicodedata.bidirectional(c) in ("R", "AL") for c in w):
            break
        run.append(w)
        if len(run) >= n:
            break
    return " ".join(run)


expected = [b["text"] for t in truth for b in t["blocks"]]
for text in expected:
    head = ltr_run(text)
    if norm("CZ: " + head) not in flat:
        bad(f"missing translated paragraph: CZ: {head[:60]!r}")

# 2. mixed-script tokens preserved as text AND rendered with real glyphs
tokens = ["Γεωγραφικὴ", "Ὑφήγησις", "Κωνσταντινούπολις", "Ἀλεξάνδρεια", "Ḥafṣid", "al-Idrīsī",
          "Ålborg", "Kraków", "Çelebi", "Evliyâ", "Ifrīqiya", "São", "מפה", "התיכון", "المغرب",
          "الإدريسي"]
def rtl_present(n):
    # Typst prints RTL runs in visual order and maps an Arabic ligature glyph
    # (lam-meem, lam-alef) to its logical cluster text; MuPDF/PDFium reverse the
    # run per character, which swaps the letters inside each ligature cluster
    # ("المغرب" extracts as "املغرب"). The glyphs on the page are correct, so for
    # RTL tokens accept the same letters in a contiguous window of equal length.
    if not any(unicodedata.bidirectional(c) in ("R", "AL") for c in n):
        return False
    key = sorted(n)
    return any(sorted(flat[i:i + len(n)]) == key for i in range(len(flat) - len(n) + 1))


for tok in tokens:
    n = norm(tok)
    if n not in flat and n[::-1] not in flat and not rtl_present(n):
        bad(f"mixed-script token lost: {tok!r}")
notdef = set()
for page in doc:
    for span in page.get_texttrace():
        for ch in span.get("chars", ()):
            if ch[1] == 0 and ch[0] > 32:
                notdef.add(chr(ch[0]))
if notdef:
    bad(f"characters typeset as .notdef/tofu: {''.join(sorted(notdef))[:40]!r}")

# 3. illustrations: two intact maps, no strips, no page-sized English rasters
maps, strips, pagelike = 0, 0, 0
from PIL import Image  # noqa: E402
import io  # noqa: E402
for page in doc:
    area = page.rect.width * page.rect.height
    for info in page.get_image_info(xrefs=True):
        x0, y0, x1, y1 = info["bbox"]
        w, h = x1 - x0, y1 - y0
        if w <= 1 or h <= 1:
            continue
        if (info["width"], info["height"]) in ((1275, 220), (2550, 110)) or w / h > 4.5:
            strips += 1
            continue
        if w * h > .6 * area:
            pagelike += 1
            continue
        try:
            pix = pymupdf.Pixmap(doc, info["xref"]) if info.get("xref") else None
            img = Image.frombytes("RGB" if pix.n < 4 else "RGBA", (pix.width, pix.height), pix.samples).convert("RGB") if pix else None
        except Exception:
            img = None
        if img is None:
            continue
        small = img.resize((80, 48))
        px = list(small.getdata())
        sea = sum(1 for r, g, b in px if 170 < r < 215 and 195 < g < 230 and 210 < b < 240) / len(px)
        if sea > .2 and 1.3 < info["width"] / info["height"] < 2.1:
            maps += 1
if strips:
    bad(f"{strips} raster tile strips laid out as separate images (illustration split into bands)")
if pagelike:
    bad(f"{pagelike} page-sized raster(s) of the untranslated source page in the output")
if maps != 2:
    bad(f"expected the 2 maps once each and intact, found {maps} intact map image(s)")

# 4. no garbage: page count sane, no page that is only a page number
if doc.page_count > 10:
    bad(f"{doc.page_count} output pages for a 2-page article")
for page in doc:
    t = page.get_text().strip()
    if re.fullmatch(r"\d{1,3}", t) and not page.get_image_info():
        bad(f"output page {page.number + 1} contains only a page number")

if fail:
    print("FAIL:\n- " + "\n- ".join(fail))
    sys.exit(1)
print("PASS")
