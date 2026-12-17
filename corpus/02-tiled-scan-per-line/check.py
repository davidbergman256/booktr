"""Oracle for 02-tiled-scan-per-line.

Input: 4-page image-only memoir chapter printed through a GDI/Edge driver that
rasterised every TEXT LINE as its own small image (varying widths, 1-bit
stencil masks), plus one real JPEG photo (40% of page 3). No text layer.

The input is fully processable (every page is a scan that needs OCR), so the
only acceptable outcome is SUCCESS with a complete Czech PDF:
  * every source page OCR'd (mock --ocr-truth gives one marker per page),
  * each page's transcription translated ("CZ: Tilepage one/two/three/four"),
  * mixed-script text from the OCR preserved (Czech diacritics + Greek),
  * no English line strips (or page-number strips) copied into the output as
    "illustrations", and no full-page raster of the untranslated first page,
  * the photograph present exactly once and intact (native pixels, not a crop).
A refusal or a success without these is a failure (issue #2: false success).
"""
import glob
import json
import os
import re
import sys
import unicodedata

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
MARKERS = ["one", "two", "three", "four"]
MIXED = ["nedělá", "nezkazí", "ἀρετή"]


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("­", "").replace("’", "'").replace("‘", "'")
    text = re.sub(r"-\s*\n\s*", "", text)
    return re.sub(r"\s+", " ", text)


def main() -> int:
    report = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "report.json"))
    case = json.load(open(os.path.join(HERE, "case.json")))
    failures: list[str] = []

    exc = report.get("exception")
    if not report.get("success"):
        print(f"FAIL: processable tiled scan was refused/crashed: {exc and exc.get('type')}:"
              f" {exc and exc.get('code')}: {exc and exc.get('detail')}")
        return 1
    out = report.get("output_pdf")
    if not out or not os.path.exists(out):
        print("FAIL: success reported but no output PDF")
        return 1

    ocr_calls = (report.get("api_calls") or {}).get("OCR", 0)
    if ocr_calls < 4:
        failures.append(f"only {ocr_calls} OCR calls for 4 image-only pages (pages skipped OCR)")

    doc = pymupdf.open(out)
    text = norm("\n".join(p.get_text() for p in doc))
    missing = [m for m in MARKERS if f"CZ: Tilepage {m}" not in text]
    if missing:
        failures.append(f"translated OCR text missing for source page markers {missing}")
    lost_scripts = [w for w in MIXED if w not in text]
    if lost_scripts:
        failures.append(f"mixed-script words missing from output: {lost_scripts}")

    # Source photo geometry (largest raster in the source).
    src = pymupdf.open(os.path.join(HERE, case["pdf"]))
    photo = max((i for p in src for i in p.get_image_info()), key=lambda i: i["width"] * i["height"])
    ratio = photo["width"] / photo["height"]

    strips = full_page = 0
    photos = []
    for page in doc:
        area = page.rect.width * page.rect.height
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            w, h = x1 - x0, y1 - y0
            if w <= 0 or h <= 0:
                continue
            if w * h > .8 * area:
                full_page += 1
            elif h < 30:
                strips += 1
            elif abs(info["width"] / info["height"] / ratio - 1) < .03 and w * h > .08 * area:
                photos.append(info)
    if strips:
        failures.append(f"{strips} raster text-line/page-number strips copied into the Czech output")
    if full_page:
        failures.append(f"{full_page} full-page raster(s) of untranslated source page in output (cover/scan kept)")
    if len(photos) != 1:
        failures.append(f"photo should appear exactly once, found {len(photos)}")
    elif photos[0]["width"] < .9 * photo["width"]:
        failures.append(f"photo degraded: {photos[0]['width']}x{photos[0]['height']} px vs source "
                        f"{photo['width']}x{photo['height']}")

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1
    print("PASS: all pages OCR'd and translated, photo intact, no strips")
    return 0


if __name__ == "__main__":
    sys.exit(main())
