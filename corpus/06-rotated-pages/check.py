"""Oracle for 06-rotated-pages (rotated-pages-C.pdf = make.py C, 8 source pages).

Source: a digital 6x9in book where
  p1 upright, p2 /Rotate 90 (content CTM-compensated -> reads upright landscape),
  p3 /Rotate 180 (content upside down in user space), p4 /Rotate 270 (compensated),
  p5 NO /Rotate but all prose drawn with a 90-degree CTM (landscape page, reader turns book),
  p6 scan stored sideways in a landscape MediaBox + /Rotate 90, with the scanner's invisible
     upright OCR text layer (variant A: no text layer -> needs OCR),
  p7 /Rotate 90 with prose and a raster illustration (lighthouse: tall red tower),
  p8 upright.
Every page is processable, so the only acceptable outcome is success with a complete,
readable Czech PDF:
  * every source paragraph represented (distinctive source words present in output text;
    substring match so a pseudo-Czech mock that decorates words still passes),
  * the OCR page's mock text present,
  * no garbage fragments (letter salad from reading vertical glyphs as lines),
  * sane length (no explosion into dozens of one-fragment chapter pages),
  * the illustration appears exactly once and upright as the reader sees it in the source
    (tower taller than wide), and no extra raster (e.g. the sideways scan background).
NOTE: with the shared harness mock (TRANSLATE -> "CZ: <English>") validation.suspect_entries
rejects ANY English digital paragraph (an upright control PDF fails the same way). That is a
harness artefact; never "fix" it by weakening suspect_entries.
"""
import json, re, sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
fail = []

if not report.get("success"):
    exc = report.get("exception") or {}
    msg = f"app did not succeed: {exc.get('type')} code={exc.get('code')} detail={str(exc.get('detail'))[:300]}"
    if exc.get("code") == "validation" and "Untranslated" in str(exc.get("detail")):
        msg += ("  [hint: with the stock harness mock this happens for every English digital book; "
                "see check.py docstring]")
    print("FAIL:", msg)
    sys.exit(1)

import pymupdf

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but output PDF missing:", out)
    sys.exit(1)
doc = pymupdf.open(out)
raw = "\n".join(page.get_text() for page in doc)
text = re.sub(r"\xad\s*\n?|-\n", "", raw).replace("\n", " ").casefold()

EXPECT = {
    "p1 heading": ["harbour", "wexley"],
    "p1 para1": ["quarrel"], "p1 para2": ["ashdown", "granite"], "p1 para3": ["shelves", "faded"],
    "p2 heading (/Rotate 90)": ["tides"], "p2 para1": ["almanac", "crowding"], "p2 para2": ["customs", "quay"],
    "p3 para1 (/Rotate 180)": ["upside", "binding"], "p3 para2": ["reconciling", "receipts"],
    "p3 para3": ["midnight", "satisfaction"],
    "p4 para1 (/Rotate 270)": ["pilots", "gull"], "p4 para2": ["thornbury", "sandbar"],
    "p5 heading (CTM-rotated, no /Rotate)": ["appendix", "survey"],
    "p5 para1 (CTM-rotated)": ["admiralty", "measured"], "p5 para2 (CTM-rotated)": ["soundings", "dredging"],
    "p6 scan (/Rotate 90 scan, OCR mock or its hidden text layer)": None,
    "p7 para1 (/Rotate 90 + figure)": ["penhallow", "clockwork"], "p7 para2": ["brass", "sunday"],
    "p8 heading": ["storm", "century"], "p8 para1": ["rattled", "pressure"], "p8 para2": ["moored", "eleven"],
}
def present(words):
    if words is None:  # p6: OCR mock output, or the scanner's own invisible text layer
        return "recovered" in text or ("frost" in text and "frozen" in text)
    return all(w in text for w in words)
missing = [name for name, words in EXPECT.items() if not present(words)]
if missing:
    fail.append(f"source paragraphs missing from output: {missing}")
if raw.count("CZ") < 18:
    fail.append(f"only {raw.count('CZ')} translated ('CZ') entries in output, expected >= 18")

# Letter salad: translated entries made of 1-2 letter fragments.
garbage = []
for chunk in re.split(r"(?=CZ\S*:)", raw)[1:]:
    body = re.sub(r"^CZ\S*:", "", chunk)
    body = re.sub(r"(?m)^\s*\d{1,4}\s*$", "", body)  # folios
    words = [w.rstrip("š") for w in re.findall(r"[^\W\d_]+", body)]
    if not words:
        continue
    short = sum(len(w) <= 2 for w in words)
    if len(words) <= 15 and short / len(words) > .5:
        garbage.append(body.strip()[:40])
if garbage:
    fail.append(f"{len(garbage)} garbage fragment entries (vertical glyphs read as lines), e.g. {garbage[:6]}")

if len(doc) > 12:
    fail.append(f"output has {len(doc)} pages for an 8-page source (expected <= 12)")

# Illustration: render pages, find the red tower of the lighthouse figure.
from PIL import Image
pages_with_fig = []
for page in doc:
    pix = page.get_pixmap(dpi=60)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    px = img.load()
    xs, ys = [], []
    for y in range(0, img.height):
        for x in range(0, img.width):
            r, g, b = px[x, y]
            if r > 150 and g < 100 and b < 90:
                xs.append(x); ys.append(y)
    if len(xs) > 60:
        pages_with_fig.append((page.number + 1, max(xs) - min(xs) + 1, max(ys) - min(ys) + 1))
if len(pages_with_fig) != 1:
    fail.append(f"illustration should appear exactly once, found on pages {pages_with_fig}")
else:
    n, w, h = pages_with_fig[0]
    if h < 2 * w:
        fail.append(f"illustration on output page {n} is not upright: tower bbox {w}x{h}px "
                    "(source shows a tall tower; output shows it lying sideways)")
images = sum(len(page.get_images(full=True)) for page in doc)
if images != 1:
    where = [(page.number + 1, len(page.get_images(full=True))) for page in doc if page.get_images(full=True)]
    fail.append(f"expected exactly 1 raster image (the figure) in output, found {images} on (page, count) {where}; "
                "a scanned page must not be reprinted as a picture (sideways/cropped scan background)")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print("OK: all rotated pages translated, no garbage, upright figure once")
