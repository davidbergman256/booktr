"""Oracle for 56-aged-skewed-scan (run: toolsvenv/bin/python check.py report.json).

Input (see make_pdf.py): a 4-page 1868 pamphlet scanned by library scanning
software with MRC "high compression": a yellowed, foxed, low-contrast paper
background JPEG covering each page, skewed 3 degrees, with the printed text,
a red library stamp and blue handwritten marginalia as separate 1-bit
coloured stencil masks (/ImageMask) cropped to their ink, a woodcut as a
separate continuous-tone JPEG picture region (page 3), and an invisible
skewed ABBYY OCR text layer.
  aged-mrc.pdf        (case PDF) the layered scan
  aged-mrc-notext.pdf the same layers without the OCR text layer
  aged-flat.pdf       control: each page one flattened JPEG (+ OCR layer)

Mock: normal (legacy plain-text OCR, "Scanned paragraph number N ..." and
"Second scanned paragraph N." per OCR call, no figure boxes).

A correct Windows app, judged as the end user:
  * success: an ordinary scanned book is translatable;
  * every scanned page is OCR'd once and both of its OCR paragraphs appear
    translated ("CZ: ..."), the first (title) page included;
  * the MRC foreground layers are part of the scanned page, not artwork: no
    picture of the English text block, the library stamp or the handwritten
    marginalia is printed in the Czech book;
  * the woodcut picture region (when the PDF has one as its own raster) is
    printed exactly once and intact (its aspect, real picture content);
  * no empty output pages.
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

fail: list[str] = []


def source_rasters(path: str) -> tuple[int, list[dict], list[dict]]:
    """(pages, stencil foreground layers, separate picture regions) of the source."""
    import pymupdf

    doc = pymupdf.open(path)
    stencils, pictures = [], []
    for page in doc:
        area = page.rect.width * page.rect.height
        for info in page.get_image_info(xrefs=True):
            x0, y0, x1, y1 = info["bbox"]
            entry = {"page": page.number + 1, "w": info["width"], "h": info["height"]}
            if info["bpc"] == 1:
                stencils.append(entry)
            elif (x1 - x0) * (y1 - y0) < .85 * area:
                pictures.append(entry)
    return doc.page_count, stencils, pictures


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: the app refused an ordinary scanned book: {exc.get('type')} "
              f"code={exc.get('code')} detail={exc.get('detail')!r}")
        return 1
    pages, stencils, pictures = source_rasters(report["pdf"])

    calls = report.get("api_calls") or {}
    if calls.get("OCR", 0) != pages:
        fail.append(f"{calls.get('OCR', 0)} OCR calls for {pages} scanned pages (want one per page)")

    import pymupdf
    from PIL import Image, ImageStat

    doc = pymupdf.open(report["output_pdf"])
    texts, printed, empty = [], [], []
    for page in doc:
        text = page.get_text()
        texts.append(text)
        infos = page.get_image_info(xrefs=True)
        if not re.sub(r"[\d\s]", "", text) and not infos:
            empty.append(page.number + 1)
        for info in infos:
            x0, y0, x1, y1 = info["bbox"]
            printed.append((page.number + 1, info, x1 - x0, y1 - y0))
    full = "\n".join(texts)
    flat = re.sub(r"\s+", " ", full)

    for n in range(1, pages + 1):
        for para in (f"Scanned paragraph number {n} recovered by OCR.", f"Second scanned paragraph {n}."):
            count = flat.count("CZ: " + para)
            if count != 1:
                fail.append(f"OCR paragraph printed translated {count}x (want 1): {para!r}")
    for junk in ("Mi1ler", "Dcfo", "I9O3", "morning broke grey", "RAMBLE THROUGH"):
        if junk in full:
            fail.append(f"text-layer / English source text in the output: {junk!r}")

    def same(info, raster):
        return (abs(info["width"] - raster["w"]) <= 2 and abs(info["height"] - raster["h"]) <= 2)

    layer_pictures, art, other = [], [], []
    for item in printed:
        page_no, info, w, h = item
        if any(same(info, s) for s in stencils):
            layer_pictures.append(item)
        elif any(abs(info["width"] / info["height"] / (p["w"] / p["h"]) - 1) <= .03 for p in pictures):
            art.append(item)
        else:
            other.append(item)
    for page_no, info, w, h in layer_pictures:
        kind = ("text block of the English page" if w * h > 40000
                else "handwritten margin note" if max(w / h, h / w) > 2.5 else "library stamp")
        fail.append(f"output page {page_no}: scan foreground layer printed as a picture "
                    f"({info['width']}x{info['height']} px, {w:.0f}x{h:.0f} pt, likely the {kind})")
    for page_no, info, w, h in other:
        fail.append(f"output page {page_no}: unexpected picture {info['width']}x{info['height']} px "
                    f"({w:.0f}x{h:.0f} pt): not the woodcut")
    if len(art) != len(pictures):
        fail.append(f"woodcut printed {len(art)}x, want {len(pictures)}x")
    for page_no, info, w, h in art:
        if w < 72 or h < 72:
            fail.append(f"output page {page_no}: woodcut printed as a {w:.0f}x{h:.0f} pt sliver")
        if abs((w / h) / (info["width"] / info["height"]) - 1) > .03:
            fail.append(f"output page {page_no}: woodcut distorted")
        try:
            data = doc.extract_image(info["xref"])["image"]
            with Image.open(io.BytesIO(data)) as picture:
                if ImageStat.Stat(picture.convert("L")).stddev[0] < 15:
                    fail.append(f"output page {page_no}: woodcut is blank paper")
        except Exception as exc:  # noqa: BLE001
            fail.append(f"output page {page_no}: woodcut unreadable: {exc}")
    if empty:
        fail.append(f"empty output pages: {empty}")

    if fail:
        for item in fail:
            print("FAIL:", item)
        return 1
    print(f"OK: {pages} scanned pages OCR'd and translated, {len(art)} woodcut(s) printed once, "
          f"no scan layers reproduced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
