"""Oracle for 04-scan-good-hidden-ocr: a searchable scan (raster + invisible OCR text) of a
pocket paperback placed at actual size (31% of a Letter page).

A correct Windows app must produce a complete Czech book:
  * success (this is a perfectly ordinary, readable searchable scan; refusing it is wrong),
  * every source paragraph and both chapter headings translated (mock: "CZ: <source>"),
    whether the app reads the hidden text layer or OCRs the raster (--ocr-truth gives the same text),
  * the scanned English page rasters must NOT be reproduced as pictures (the source has no
    illustrations, so the output must contain zero images),
  * printed source folios (4,5,6,7 inside the scan) must not leak as headings/paragraphs/pages:
    each output page may carry at most one bare-number line (its own page number) and every
    output page must contain translated text.
"""
import json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRUTH = json.loads((HERE / "ocr_truth.json").read_text("utf-8"))


def norm(s):
    s = s.replace("­", "")
    s = re.sub(r"-\s*\n\s*", "", s)  # typesetter hyphenation
    return re.sub(r"\s+", "", s)


def main():
    rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    fails = []
    if not rep.get("success"):
        exc = rep.get("exception") or {}
        print(f"FAIL: app failed on a good searchable scan: {exc.get('type')} {exc.get('code')}: "
              f"{(exc.get('message') or '')[:300]}")
        return 1
    import pymupdf
    doc = pymupdf.open(rep["output_pdf"])
    pages = [p.get_text() for p in doc]
    whole = norm("\n".join(pages))
    paras = [p for page in TRUTH for p in page.split("\n\n")]
    headings = [p for p in paras if p.startswith("Chapter ")]
    body = [p for p in paras if p not in headings]
    missing = [p for p in body if norm("CZ: " + p) not in whole]
    if missing:
        fails.append(f"{len(missing)}/{len(body)} source paragraphs missing as translated text, e.g. {missing[:3]}")
    missing_h = [h for h in headings if norm(h) not in whole]
    if missing_h:
        fails.append(f"chapter headings missing: {missing_h}")
    images = sum(len(p.get_images(full=True)) for p in doc)
    if images:
        where = [i for i, p in enumerate(doc) if p.get_images(full=True)]
        fails.append(f"output embeds {images} image(s) on pages {where}; the source has no illustrations, "
                     "so these are the English scan rasters reproduced as pictures")
    for i, text in enumerate(pages):
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        numbers = [l for l in lines if re.fullmatch(r"\d{1,4}", l)]
        if len(numbers) > 1:
            fails.append(f"output page {i} has {len(numbers)} bare-number lines {numbers}: source folio leaked")
        if i > 0 and "CZ:" not in text:
            fails.append(f"output page {i} has no translated text (garbage/filler page): {lines[:4]}")
    if len(doc) > 2 * len(TRUTH) + 2:
        fails.append(f"output has {len(doc)} pages for a {len(TRUTH)}-page source")
    if fails:
        for f in fails:
            print("FAIL:", f)
        return 1
    print("OK: complete Czech book, no scan rasters, no leaked folios")
    return 0


if __name__ == "__main__":
    sys.exit(main())
