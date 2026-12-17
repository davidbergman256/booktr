"""Oracle for 05-scan-garbage-hidden-ocr.

Input (keeper-letter-searchable-scan.pdf, made by gen.py fit-heavy): five scanned
5.5x8.5in book pages, each one readable 150 dpi JPEG placed 'fit to page' on a US
Letter sheet (51% coverage), with an invisible (Tr 3) OCR text layer that is
garbage: ~97% of words mangled ("Tbc 1lqbfhoii5c kceper"), wrong word order, noise
glyphs, and misaligned by a DPI bug into the bottom-left margin (it does not overlap
the picture at all). A human sees a perfectly readable book page.

A correct Windows app must NOT trust that text layer. It must OCR the visible pages
and publish a Czech book:
  * success (a readable scan; refusing it or translating the garbage is wrong),
  * every page's mock-OCR paragraphs present as translated text
    ("CZ: Scanned paragraph number N recovered by OCR." / "CZ: Second scanned paragraph N."),
  * none of the hidden garbage text-layer tokens in the output,
  * no English scan rasters reproduced as pictures (the source has no illustrations),
  * no empty/garbage pages; sane page count.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE_PAGES = 5


def main():
    rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    case = json.loads((HERE / "case.json").read_text("utf-8"))
    fails = []
    calls = rep.get("api_calls") or {}
    if not rep.get("success"):
        exc = rep.get("exception") or {}
        print(f"FAIL: app did not produce a book from a readable scan: {exc.get('type')} "
              f"code={exc.get('code')}: {(exc.get('message') or '')[:300]}  api_calls={calls}")
        if not calls.get("OCR"):
            print("FAIL: no OCR request was made: the garbage hidden text layer was trusted as native text")
        return 1

    import pymupdf

    src = pymupdf.open(str(HERE / case["pdf"]))
    garbage = set()
    for page in src:
        for w in page.get_text("words"):
            tok = w[4]
            # mangled OCR tokens: letters mixed with digits/noise, e.g. 0ricl, f0r, bc0vy
            if len(tok) >= 4 and re.search(r"[A-Za-z]", tok) and re.search(r"[0-9\\|¦¬«»°~^%_]", tok):
                garbage.add(tok)
    out = pymupdf.open(rep["output_pdf"])
    pages = [p.get_text() for p in out]
    whole = re.sub(r"\s+", " ", "\n".join(pages))

    if calls.get("OCR", 0) < SOURCE_PAGES:
        fails.append(f"only {calls.get('OCR', 0)} OCR requests for {SOURCE_PAGES} scanned pages "
                     f"(api_calls={calls}); the garbage hidden text layer was used instead of OCR")
    first = re.findall(r"CZ: Scanned paragraph number (\d+) recovered by OCR\.", whole)
    second = re.findall(r"CZ: Second scanned paragraph (\d+)\.", whole)
    if len(set(first)) < SOURCE_PAGES or len(set(second)) < SOURCE_PAGES:
        fails.append(f"translated OCR text for {len(set(first))}/{SOURCE_PAGES} pages "
                     f"(first paras {sorted(set(first))}, second paras {sorted(set(second))})")
    leaked = sorted(t for t in garbage if t in whole)
    if leaked or "(cid:" in whole:
        fails.append(f"{len(leaked)} garbage tokens from the hidden OCR layer reached the Czech book, "
                     f"e.g. {leaked[:8]}")
    images = sum(len(p.get_images(full=True)) for p in out)
    if images:
        where = [i for i, p in enumerate(out) if p.get_images(full=True)]
        fails.append(f"output embeds {images} image(s) on pages {where}: the English scan pages are "
                     "reproduced as illustrations (source has none)")
    for i, text in enumerate(pages):
        if i > 0 and "CZ:" not in text:
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            fails.append(f"output page {i} has no translated text: {lines[:4]}")
    if len(out) > 2 * SOURCE_PAGES + 2:
        fails.append(f"output has {len(out)} pages for a {SOURCE_PAGES}-page source")
    if fails:
        for f in fails:
            print("FAIL:", f)
        return 1
    print("OK: scan OCR'd, garbage text layer ignored, no scan rasters reproduced")
    return 0


if __name__ == "__main__":
    sys.exit(main())
