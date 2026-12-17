"""Oracle for 26-tables-heavy (run: toolsvenv/bin/python check.py report.json).

Input (make_pdf.py variant a; b = same content with unruled tables): a 3-page
Word-style annual-report chapter with a digital text layer. Prose paragraphs
surround two tables: a 9-row income statement (6 columns, right-aligned
numbers, negatives in parentheses) and a 60-row district table that runs over
three pages with its header row repeated on each page. Variant a draws a full
0.5 pt cell grid, a shaded header row and zebra-striped body rows. There are
no illustrations in the source.

A correct app, judged as the reader of the Czech book:
  * succeeds (this is an ordinary digital document) and translates every
    prose paragraph, heading, caption and the table note (pseudo mock:
    "CZ: " + words suffixed "s-caron"); never invents OCR text;
  * keeps every table row readable: the row label followed by ALL of that
    row's values, unchanged and in column order (either as one text run or on
    one printed line, so both a linear and a real table rendering pass) -
    never the label torn from its numbers, half the columns moved to a
    different place, or several rows' values pooled together;
  * prints each table's column headings at least once, in order;
  * keeps the tables where they were: income-statement rows after prose
    paragraph 3 and before paragraph 4, district rows after paragraph 4 and
    before paragraph 5, district rows in source order;
  * prints no pictures: the source has none, so any picture in the output is
    the English table re-printed as an image (untranslated text shown to
    the reader, the table appearing twice).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def norm(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("\u0161", "")
    text = re.sub(r"CZ:\s*", " ", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u2010", "-").replace("\u2011", "-")
    text = text.replace("\u2212", "-")
    text = re.sub(r"(?<=[a-z])-\s*\n\s*(?=[a-z])", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,:;!?'])", r"\1", text)
    return text.strip().lower()


def row_pattern(cells: list[str]) -> re.Pattern:
    """Cells in order, separated only by whitespace or a cell separator."""
    sep = r"\s*[|\t;]?\s*"
    return re.compile(r"(?<![\w$(+-])" + sep.join(re.escape(norm(c)) for c in cells) + r"(?![\w.,])")


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    case = json.loads((HERE / "case.json").read_text("utf-8"))
    variant = re.search(r"tables-(\w)\.pdf", case["pdf"]).group(1)
    truth = json.loads((HERE / f"truth-{variant}.json").read_text("utf-8"))
    problems: list[str] = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no output for an ordinary digital report chapter: {exc.get('type')} {exc.get('code')} "
              f"{str(exc.get('message', ''))[:300]}")
        return 1
    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    raw = "\n".join(page.get_text() for page in doc)
    text = norm(raw)
    # printed lines: words grouped by baseline (a real table row is one line)
    lines = []
    for page in doc:
        rows: dict[int, list] = {}
        for x0, y0, x1, y1, word, *_ in page.get_text("words"):
            rows.setdefault(round((y0 + y1) / 2), []).append((x0, word))
        for y in sorted(rows):
            lines.append(norm(" ".join(w for _, w in sorted(rows[y]))))
    by_line = "\n".join(lines)

    # 1. prose, headings, captions, note
    if "recovered by ocr" in text or "scanned paragraph" in text:
        problems.append(f"invented OCR text printed; api_calls={report.get('api_calls')}")
    para_pos = []
    for i, para in enumerate(truth["paragraphs"] + truth["captions"] + truth["notes"]):
        words = norm(para).split()
        head, tail = " ".join(words[:6]), " ".join(words[-6:])
        if head not in text or tail not in text:
            problems.append(f"source text #{i} missing or corrupted in output: {para[:70]!r}")
        if i < len(truth["paragraphs"]):
            para_pos.append(text.find(head))
    for heading in truth["headings"]:
        if norm(heading) not in text:
            problems.append(f"heading {heading!r} missing")
    if "\u0161" not in raw:
        problems.append("nothing in the output was translated")

    # 2. tables: every row whole, headers present, rows in place
    for t, table in enumerate(truth["tables"]):
        broken, positions = [], []
        for row in table["rows"]:
            pattern = row_pattern(row)
            hit = pattern.search(text)
            if not hit and not pattern.search(by_line):
                found = sum(norm(c) in text for c in row)
                broken.append(f"{row[0]!r} ({found}/{len(row)} cells found, not together in order)")
            positions.append(hit.start() if hit else text.find(norm(row[0])))
        if broken:
            problems.append(f"table {t + 1} ({table['caption'][:24]}...): {len(broken)}/{len(table['rows'])} rows "
                            f"torn apart - label separated from its values or columns split off: {broken[:4]}")
        head = table["head"]
        if not (row_pattern(head).search(text) or row_pattern(head).search(by_line)):
            problems.append(f"table {t + 1} column headings {head} never printed together in order")
        lo, hi = para_pos[2 + t], para_pos[3 + t]
        located = [p for p in positions if p >= 0]
        if lo >= 0 and hi >= 0 and located and not all(lo < p < hi for p in located):
            outside = sum(not lo < p < hi for p in located)
            problems.append(f"table {t + 1}: {outside} rows printed outside their place between prose "
                            f"paragraphs {3 + t} and {4 + t}")
        if t == 1 and located != sorted(located):
            problems.append("table 2 district rows printed out of source order")

    # 3. no pictures: the source has no illustrations
    images = []
    for page in doc:
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if x1 - x0 > 1 and y1 - y0 > 1:
                images.append((page.number + 1, [round(v) for v in info["bbox"]]))
    if images:
        problems.append(f"{len(images)} pictures in the output although the source has none - the English "
                        f"tables re-printed as images (untranslated, shown twice): {images[:6]}")

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: prose translated, every table row whole and in place, no spurious pictures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
