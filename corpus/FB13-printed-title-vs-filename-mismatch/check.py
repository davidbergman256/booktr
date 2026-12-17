"""Oracle for FB13-printed-title-vs-filename-mismatch (run: toolsvenv/bin/python check.py report.json).

Input (make_pdf.py): a short 6x9in memoir whose page 1 (or page 2, after a painted
cover) is a real printed title leaf -- "The Salt Road Letters" / "A Memoir of the
Cornish Coast" / "Edith Marlowe" -- followed by two chapters. The file name is a
default that says nothing about the book, and Info /Title is empty or the same junk:

  a (case PDF)  "014143951X.pdf"               library e-book saved under its ISBN-10
                                                (check digit X), Info /Title = the ISBN
  b             "9780141439518.pdf"            ISBN-13 name, painted raster cover first
                                                (run with --ocr-truth cover_ocr.json)
  c             "Adobe Scan May 14, 2023.pdf"  Adobe Scan default name; JPEG page photos
                                                with an invisible OCR text layer

What a correct app does, judged as the end user (digital -> --mock pseudo, which
returns "CZ: " + "š" appended to every Latin word):
  * success: nothing about the PDF is unusual;
  * the generated Czech title page (first output page with text), the output PDF's
    document title and the output file name never show the file-name junk (ISBN
    digits, "Adobe Scan", the scan date);
  * the generated title page shows the book's printed title (variant c, where the
    app OCRs the photos: the printed title or the OCR text of the scanned title leaf);
  * every heading and body paragraph, the subtitle and the author appear translated;
  * variant a: the printed title is folded into the generated title page, i.e. the
    title, subtitle and author are each printed exactly once (not a junk title page
    followed by the real title leaf as a "chapter").
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
truth = json.loads((HERE / "truth.json").read_text("utf-8"))


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\u00ad", "")
    text = re.sub(r"CZ:\s*", " ", text).replace("š", "").replace("Š", "")
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def flat(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\u00ad\n", "").replace("\u00ad", "")
    return re.sub(r"\s+", " ", text)


def pseudo(text: str) -> str:
    return re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    name = Path(report.get("pdf", "")).name
    variant = "c" if name.startswith("Adobe Scan") else "b" if name.startswith("978") else "a"
    junk = {"a": ["014143951"], "b": ["978014143951"], "c": ["adobescan", "may142023", "2023"]}[variant]
    problems: list[str] = []

    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no success for an ordinary book: {exc.get('type')} {exc.get('code')} {exc.get('message')}")
        return 1

    out_path = Path(report["output_pdf"])
    import pymupdf

    doc = pymupdf.open(str(out_path))
    pages = [page.get_text() for page in doc]
    meta_title = doc.metadata.get("title") or ""
    doc.close()
    whole = flat("\n".join(pages))
    allnorm = norm(whole)

    for bit in junk:
        if bit in norm(out_path.stem):
            problems.append(f"output file name shows file-name junk {bit!r}: {out_path.name!r}")
        if bit in norm(meta_title):
            problems.append(f"output PDF document title shows file-name junk {bit!r}: {meta_title!r}")

    first = next((i for i, t in enumerate(pages) if t.strip()), None)
    if first is None:
        print("FAIL: output PDF has no text")
        return 1
    title_page = pages[first]
    for bit in junk:
        if bit in norm(title_page):
            problems.append(f"generated title page (output page {first + 1}) shows file-name junk {bit!r}: "
                            f"{flat(title_page)[:120]!r}")
    real = norm(truth["title"])
    ocr_title = variant == "c" and "scannedparagraphnumber" in norm(title_page)
    if real not in norm(title_page) and not ocr_title:
        problems.append(f"generated title page (output page {first + 1}) does not show the printed title "
                        f"{truth['title']!r}: {flat(title_page)[:120]!r}")

    ocr_calls = (report.get("api_calls") or {}).get("OCR", 0)
    if variant == "c" and "scannedparagraphnumber" in allnorm:
        for n in range(1, ocr_calls + 1):
            for unit in (f"Scanned paragraph number {n} recovered by OCR.", f"Second scanned paragraph {n}."):
                if norm(unit) not in allnorm:
                    problems.append(f"OCR text of a scanned page missing: {unit!r}")
        if whole.count("CZ:") < 2 * ocr_calls:
            problems.append(f"only {whole.count('CZ:')} translated units for {ocr_calls} OCR'd pages")
    else:
        units = [truth["subtitle"], truth["author"], *truth["headings"], *truth["paragraphs"]]
        for unit in units:
            if norm(unit) not in allnorm:
                problems.append(f"source text missing from the Czech book: {unit[:60]!r}")
            elif pseudo(" ".join(unit.split()[:4])) not in whole:
                problems.append(f"source text printed untranslated: {unit[:60]!r}")
        if real not in allnorm:
            problems.append("printed title missing from the Czech book")

    if variant == "a":
        for label, unit in (("title", truth["title"]), ("subtitle", truth["subtitle"]),
                            ("author", truth["author"])):
            count = allnorm.count(norm(unit))
            if count != 1:
                problems.append(f"printed {label} {unit!r} appears {count}x in the Czech book (expected once, "
                                f"folded into the title page)")

    if problems:
        print(f"FAIL ({variant}): " + "\n  ".join(problems))
        return 1
    print(f"OK ({variant}): title page {flat(title_page)[:80]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
