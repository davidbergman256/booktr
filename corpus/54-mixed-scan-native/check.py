"""Oracle for 54-mixed-scan-native.

Input (mixed-d.pdf, see make_pdf.py): an 8-page native-text booklet (Word, Letter) where
  * pages 4-5 are inserted image-only scans (full-page grayscale JPEG, no text layer) of the
    old printed edition: a section heading and six body paragraphs exist ONLY in the pixels;
  * page 7 has two native paragraphs on top and, below, a pasted screenshot of a forum post
    holding two more body paragraphs (prose, not an illustration);
  * a library lending platform stamped a two-line licence notice near the bottom of every
    page, including over the two scans.
Run with --mock pseudo and --ocr-truth ocr-truth.json (OCR returns the scan/screenshot text;
calls are round-robin, so only membership and a coarse position are checked).

A correct Windows app must succeed and produce a complete Czech book:
  * every native, scanned and screenshot body paragraph present as translated text
    (pseudo mock: "CZ: " + words suffixed "š"; compared after stripping "š");
  * the scanned section heading translated; scanned text placed before chapter VI;
  * the inserted scans OCR'd (api_calls OCR >= 2), never silently dropped and never
    reproduced as page-sized English pictures;
  * first page kept as text (no image cover), "Dvořák" preserved, no empty/garbage pages.
The licence stamp may be kept, dropped or translated: it is not judged.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = json.loads((HERE / "expected.json").read_text("utf-8"))
fails = []


def norm(s):
    s = unicodedata.normalize("NFKC", s).replace("š", "")
    s = s.replace("\u00ad", "").replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"[\s\-\u2010\u2011]+", "", s)


def main():
    rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    if not rep.get("success"):
        exc = rep.get("exception") or {}
        print(f"FAIL: app refused/failed an ordinary mixed native+scanned book: {exc.get('type')} "
              f"code={exc.get('code')}: {(exc.get('message') or '')[:300]}")
        return 1
    calls = rep.get("api_calls") or {}
    if calls.get("OCR", 0) < 2:
        fails.append(f"the two inserted image-only scan pages were not OCR'd (api_calls={calls})")
    if (rep.get("book") or {}).get("cover"):
        fails.append("native first page (title + introduction) was turned into an image cover")

    import pymupdf
    doc = pymupdf.open(rep["output_pdf"])
    pages = [p.get_text() for p in doc]
    flat = norm("\n".join(pages))

    def find(para, n=8):
        words = para.split()
        head = norm("CZ: " + " ".join(words[:n]))
        tail = norm(" ".join(words[-n:]))
        at = flat.find(head)
        return at if at >= 0 and tail in flat[at:] else -1

    groups = [("native", EXP["native"]), ("scanned (page 4-5)", EXP["scan"]),
              ("screenshot (page 7)", EXP["screenshot"])]
    for name, paras in groups:
        missing = [p for p in paras if find(p) < 0]
        if missing:
            fails.append(f"{len(missing)}/{len(paras)} {name} paragraphs missing as translated text, e.g. "
                         + "; ".join(repr(" ".join(p.split()[:8])) for p in missing[:3]))
    for h in EXP["headings"] + ["III. THE FULLING SHED"]:
        if norm("CZ: " + h).lower() not in flat.lower():
            fails.append(f"heading not translated/missing: {h!r}")
    last = flat.find(norm("CZ: VI. The Mill Today"))
    if last >= 0:
        late = [p for p in EXP["scan"] + EXP["screenshot"] if find(p) > last]
        if late:
            fails.append(f"{len(late)} scanned/screenshot paragraphs placed after chapter VI (out of order)")
    if "Dvořák" not in "\n".join(pages):
        fails.append("mixed-script name 'Dvořák' lost")

    for i, page in enumerate(doc):
        area = page.rect.width * page.rect.height
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if (x1 - x0) * (y1 - y0) > .5 * area or abs(info["width"] / max(info["height"], 1) - 1275 / 1650) < .02:
                fails.append(f"output page {i + 1} reproduces a scanned English page as a picture "
                             f"({info['width']}x{info['height']} px)")
        if "CZ:" not in pages[i] and not page.get_image_info():
            fails.append(f"output page {i + 1} has no translated text: {pages[i].strip()[:80]!r}")

    if fails:
        for f in fails:
            print("FAIL:", f)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
