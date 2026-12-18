"""Oracle for O03-qpdf-structure: qpdf's boxes.pdf.

Eight Letter pages with /Rotate 0/90/180/270, CropBox/BleedBox/TrimBox and
(pages 5-8) a MediaBox extended past the sheet. Each page has seven short
English lines describing the page boxes, and four stroked rectangles (red at
the MediaBox, green at the CropBox, blue at the BleedBox, orange at the
TrimBox) - page furniture, not artwork. There are no raster images.

A correct Czech book:
  * succeeds (the file is perfectly readable; no refusal is warranted);
  * carries >= 90 % of the source English words as translated text
    (pseudo mock: "word" -> "wordš");
  * never reprints the English page text as a picture. A frame drawn round the
    page's text is not an illustration: a crop of it shows the untranslated
    English lines again beside their translation. Any displayed image whose
    source region holds >= 8 source words (or >= 30 % of that page's words)
    is a failure.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

WORD = re.compile(r"[A-Za-z]{2,}")


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    case = json.loads(Path("case.json").read_text("utf-8"))
    problems: list[str] = []

    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no output for a readable 8-page PDF: {exc.get('type')} {exc.get('code')} {exc.get('detail')!r}")
        return 1

    src = pymupdf.open(case["pdf"])
    pages_words = []  # per source page: list of (word, display-rect)
    for page in src:
        m = page.rotation_matrix
        pages_words.append([(w[4], pymupdf.Rect(w[:4]) * m) for w in page.get_text("words")])
    source = Counter(t.lower() for words in pages_words for w, _ in words for t in WORD.findall(w))

    out_text = "\n".join(p.get("text", "") for p in (report.get("output") or {}).get("pages", []))
    translated = Counter(t.lower() for t in re.findall(r"([A-Za-z]{2,})š", out_text))
    covered = sum(min(c, translated[w]) for w, c in source.items())
    total = sum(source.values())
    if covered < .9 * total:
        missing = sorted((w for w, c in source.items() if translated[w] < c))[:15]
        problems.append(f"only {covered}/{total} source words translated (missing e.g. {missing})")

    # Displayed images and where they came from.
    job = Path(report.get("job_dir") or "")
    book_json, book_typ = job / "book.json", job / "book.typ"
    if not (book_json.is_file() and book_typ.is_file()):
        problems.append(f"cannot inspect job manuscript in {job}")
    else:
        book = json.loads(book_json.read_text("utf-8"))
        shown = set(re.findall(r'#image\("assets/([^".]+)\.', book_typ.read_text("utf-8")))
        for image in book.get("images", []):
            if image.get("id") not in shown:
                continue
            page_no = image.get("source_page")
            bbox = image.get("bbox")
            if not page_no or not bbox or not 1 <= page_no <= len(pages_words):
                continue
            box = pymupdf.Rect(bbox)
            words = pages_words[page_no - 1]
            inside = [w for w, r in words if box.contains(pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))]
            if len(inside) >= 8 or (words and len(inside) >= .3 * len(words)):
                problems.append(
                    f"image {image['id']} (source page {page_no}, bbox {[round(v) for v in bbox]}) reprints "
                    f"{len(inside)}/{len(words)} English source words as a picture: {' '.join(inside[:10])!r}...")

    if problems:
        print("FAIL:\n  " + "\n  ".join(problems))
        return 1
    print(f"OK: {covered}/{total} source words translated; no English page text reprinted as a picture")
    return 0


if __name__ == "__main__":
    sys.exit(main())
