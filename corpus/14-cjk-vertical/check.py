"""Oracle for 14-cjk-vertical (English book with vertical CJK, ruby, full-width punctuation).

usage: toolsvenv/bin/python check.py report.json   (run from this directory)

Expected: success, and the Czech output PDF contains
  * every English source paragraph/heading intact (letters in order, inline CJK kept,
    no foreign glyphs interleaved) - pseudo mock adds "š" and "CZ:", both ignored;
  * every Japanese line/column (horizontal and vertical/tategaki) in reading order:
    columns top-to-bottom, right-to-left. Ruby (furigana) may be dropped, kept
    after its base, or kept as a separate run before/after the line - but it must not
    be interleaved into the base text;
  * no explosion into one-glyph "chapters": <= 8 chapters and <= 15 output pages.
Comparison is on alphabetic characters only (str.isalpha: Latin + kana + kanji),
so whitespace, punctuation, hyphenation, folios and quote styles do not matter.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def norm(text: str) -> str:
    text = text.replace("CZ:", "").replace("š", "")
    return "".join(ch for ch in text if ch.isalpha())


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    truth = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))
    problems = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: run did not succeed: {exc.get('type')} {exc.get('code')} {exc.get('message') or exc.get('detail')}")
        return 1
    pdf_path = report.get("output_pdf")
    if not pdf_path or not Path(pdf_path).exists():
        print("FAIL: no output PDF")
        return 1
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    out = norm("\n".join(pages))

    missing = [p for p in truth["english"] if norm(p) not in out]
    for p in missing:
        problems.append(f"English paragraph lost or corrupted: {p[:70]!r}")

    bad_cjk = []
    for columns in truth["cjk"]:
        # One unit = a horizontal line, or a whole vertical block (columns right to left).
        readings = [r for segs in columns for _, r in segs if r]
        opt = f"(?:{'|'.join(map(re.escape, readings))})*" if readings else ""
        pattern = opt + opt.join("".join(re.escape(norm(b)) + (f"(?:{re.escape(r)})?" if r else "")
                                         for b, r in segs) for segs in columns) + opt
        if not re.search(pattern, out):
            bad_cjk.append("|".join("".join(b for b, _ in segs) for segs in columns))
    for line in bad_cjk:
        problems.append(f"Japanese line/column not in reading order: {line!r}")

    chapters = (report.get("book") or {}).get("chapters", 0)
    if chapters > 8:
        problems.append(f"{chapters} chapters for a 5-page book with 2 real headings (one-glyph headings?)")
    if len(pages) > 15:
        problems.append(f"output has {len(pages)} pages for a 5-page source")

    if problems:
        print(f"FAIL: {len(problems)} problem(s); {len(missing)}/{len(truth['english'])} English units bad, "
              f"{len(bad_cjk)}/{len(truth['cjk'])} Japanese units bad")
        for p in problems:
            print(" -", p)
        return 1
    print("OK: English intact, Japanese lines/columns in reading order, no glyph explosion")
    return 0


if __name__ == "__main__":
    sys.exit(main())
