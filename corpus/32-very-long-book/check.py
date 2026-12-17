"""Oracle for 32-very-long-book (run: python check.py report.json, from this directory).

Input: a 950-page native-text novel (Word export style, 5.5x8.5in) with 64
chapters in four parts, running heads (verso: folio + author, recto: current
chapter title + folio), paragraphs flowing across page breaks.
Harness: --mock pseudo, so every translated unit starts with "CZ:" and every
Latin word of 2+ letters gets a trailing "š".

A correct app must succeed and print, in reading order, every body paragraph
of the novel as ONE translated unit ("CZ:" + whole paragraph, not split at a
page break, not merged with its neighbour), every chapter title before its
chapter, keep the title page, and never print running heads (chapter title
or author name with a folio) as text of the book.
"""
from __future__ import annotations

import gzip
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text.replace("š", "").replace("Š", "")).casefold()
    return "".join(c for c in text if c.isalnum())


def fail(reasons: list[str]) -> int:
    for r in reasons:
        print("FAIL:", r)
    return 1


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    truth = json.load(gzip.open(HERE / "truth.json.gz", "rt", encoding="utf-8"))
    if not report.get("success"):
        exc = report.get("exception") or {}
        return fail([f"no output for a valid {truth['pages']}-page native novel: "
                     f"{exc.get('type')} code={exc.get('code')} detail={str(exc.get('detail'))[:300]} "
                     f"message={str(exc.get('message'))[:300]}"])
    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    pages = []
    for page in doc:
        lines = [ln for ln in page.get_text().splitlines() if not re.fullmatch(r"\s*\d+\s*", ln)]
        pages.append("\n".join(lines))
    raw = "\n".join(pages)
    stream = norm(raw.replace("CZ:", " CZ "))
    reasons: list[str] = []

    # 1. Title page kept.
    head = norm(" ".join(pages[:3]))
    if norm(truth["title"]) not in head or norm(truth["author"]) not in head:
        reasons.append("title page (title + author) missing from the first output pages")

    # 2. Every chapter title and every body paragraph, in order, each one whole unit.
    pos = 0
    missing, split, total = [], [], 0
    for ch in truth["chapters"]:
        needles = [("heading", ch["title"])] + [("para", p) for p in ch["paragraphs"] if p != "* * *"]
        for kind, text in needles:
            total += 1
            needle = "cz" + norm(text)
            at = stream.find(needle, pos)
            if at >= 0:
                pos = at + len(needle)
                continue
            where = f"ch{ch['number']} {kind}: {text[:70]!r}"
            if stream.find(norm(text)[:40], pos) >= 0 or stream.find(norm(text)[-40:], pos) >= 0:
                split.append(where)
            else:
                missing.append(where)
    if split:
        reasons.append(f"{len(split)}/{total} source units not printed as one whole translated unit "
                       f"(split at a page break / merged / foreign text inserted), e.g. {split[:4]}")
    if missing:
        reasons.append(f"{len(missing)}/{total} source units missing or out of order, e.g. {missing[:4]}")

    # 3. Running heads must not become text of the book.
    keys = {norm(ch["title"]) for ch in truth["chapters"]} | {norm(truth["author"])}
    units = [norm(u) for u in raw.split("CZ:")[1:]]
    leaks = [u for u in units if (m := re.fullmatch(r"(\d*)(\D+?)(\d*)", u))
             and m[2] in keys and bool(m[1]) != bool(m[3])]
    if leaks:
        reasons.append(f"{len(leaks)} running heads (chapter title/author + folio) printed as book text, "
                       f"e.g. {leaks[:5]}")
    # Running-head text glued into prose: "...estuary The Salt Road 11 before anyone..."
    glued = []
    titles = sorted({norm(ch["title"]) for ch in truth["chapters"]}, key=len, reverse=True)
    pattern = re.compile(r"(?<!\d)(?:" + "|".join(map(re.escape, titles)) + r")\d{1,3}(?!\d)")
    for u in units:
        if u not in leaks:
            glued += pattern.findall(u)
    if glued:
        reasons.append(f"{len(glued)} running heads + folios glued into translated prose, e.g. {glued[:5]}")

    if reasons:
        return fail(reasons)
    print(f"OK: {total} headings/paragraphs printed whole and in order across {len(doc)} output pages; "
          f"no running heads leaked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
