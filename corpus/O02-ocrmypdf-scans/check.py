"""Oracle for O02-ocrmypdf-scans (cardinal.pdf from OCRmyPDF's test resources).

Input: a 4-page image-only scan (bilevel JBIG2, 300 dpi, no text layer, no /Rotate) of the
same LinnSequencer brochure page fed to the scanner in the four cardinal directions:
page 1 upright (portrait MediaBox), page 2 content turned 90 deg in a landscape MediaBox,
page 3 upside down (portrait), page 4 turned 270 deg (landscape). This is what a sheet-feed
scanner or phone scan app emits when pages go in sideways/reversed; OCRmyPDF ships
--rotate-pages precisely for it. Every page is readable English prose, so the only correct
outcome is success with the whole brochure translated four times.

Checks (mock: --mock pseudo, --ocr-truth ocr_truth.json = what a good model returns for the
upright page):
  1. success, no exception; 4 OCR calls (every page is a scan).
  2. >= 95% of the expected pseudo-translated words ("word"+"š", 4 copies of the truth) are in
     the output PDF (line-break hyphens joined).
  3. Every page image the app sends to the OCR model (job pages.json -> "ocr_image") is
     UPRIGHT. The mock returns the upright transcription whatever it is shown, so the only
     place the defect is observable offline is the image itself: a real vision model shown a
     sideways or upside-down page misreads or drops text and returns block/figure boxes in a
     turned frame (figure crops come out sideways). Orientation is measured by normalised
     correlation of each OCR image, in each of the 4 quarter turns, against an upright
     rendering of source page 1 (all 4 pages carry identical, only rotated, bitmaps); the
     best match must be the unturned image. A fix that corrects orientation by another means
     must still leave the image it sends to OCR upright (or record that image path in
     pages.json "ocr_image").
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
fails = []


def done():
    if fails:
        for f in fails:
            print("FAIL:", f)
        sys.exit(1)
    print("PASS")
    sys.exit(0)


r = json.loads(Path(sys.argv[1]).read_text("utf-8"))
if not r.get("success"):
    exc = r.get("exception") or {}
    print(f"FAIL: app did not succeed on a readable 4-page scan: {exc.get('type')} {exc.get('code')} "
          f"{(exc.get('message') or '')[:300]}")
    sys.exit(1)

ocr = (r.get("api_calls") or {}).get("OCR", 0)
if ocr < 4:
    fails.append(f"only {ocr} OCR calls for 4 image-only scanned pages")

# 2. text completeness
import pymupdf

truth = json.loads((HERE / "ocr_truth.json").read_text("utf-8"))
page = json.loads(truth[0])
src_words = Counter()
for block in page["blocks"]:
    for w in re.findall(r"\b[A-Za-z]{2,}\b", block["text"]):
        src_words[w + "š"] += 4
out_pdf = r.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    fails.append(f"success reported but output PDF missing: {out_pdf}")
    done()
raw = "\n".join(p.get_text() for p in pymupdf.open(out_pdf))
raw = re.sub(r"(?<=[A-Za-z])-\s*\n\s*", "", raw.replace("\u00ad", ""))
out_words = Counter(re.findall(r"[A-Za-z]+š", raw))
total = sum(src_words.values())
found = sum(min(n, out_words[w]) for w, n in src_words.items())
if found < .95 * total:
    missing = [w for w, n in src_words.items() if out_words[w] < n][:12]
    fails.append(f"only {found}/{total} expected translated words in output, e.g. missing {missing}")

# 3. orientation of the images sent to OCR
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = None
SIZE = (120, 155)


def vec(im):
    im = ImageOps.grayscale(im).resize(SIZE, Image.BILINEAR)
    data = list(im.tobytes())
    mean = sum(data) / len(data)
    d = [v - mean for v in data]
    norm = sum(v * v for v in d) ** .5 or 1
    return [v / norm for v in d]


src = pymupdf.open(HERE / "cardinal.pdf")
pix = src[0].get_pixmap(dpi=50, colorspace=pymupdf.csGRAY)
ref = vec(Image.frombytes("L", (pix.width, pix.height), pix.samples))
job = Path(r.get("job_dir") or "")
pages_json = job / "pages.json"
if not pages_json.is_file():
    fails.append(f"no pages.json in job dir {job}; cannot verify what OCR was shown")
    done()
turned = []
for meta in json.loads(pages_json.read_text("utf-8")):
    rel = meta.get("ocr_image")
    if not rel or not (job / rel).is_file():
        fails.append(f"source page {meta.get('index')}: no OCR image recorded ({rel})")
        continue
    with Image.open(job / rel) as im:
        im.load()
        scores = {}
        for angle in (0, 90, 180, 270):
            v = vec(im.rotate(angle, expand=True))
            scores[angle] = sum(a * b for a, b in zip(v, ref))
    best = max(scores, key=scores.get)
    if best != 0:
        turned.append(f"p{meta.get('index')} ({rel}) needs {best} deg CCW to be upright "
                      f"[corr upright-as-sent={scores[0]:.2f}, best={scores[best]:.2f}]")
if turned:
    fails.append(f"{len(turned)}/4 page images were sent to the OCR model sideways/upside down "
                 f"(no orientation detection for scans): " + "; ".join(turned))
done()
