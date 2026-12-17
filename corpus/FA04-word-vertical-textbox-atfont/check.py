"""Oracle for FA04-word-vertical-textbox-atfont.

usage: toolsvenv/bin/python check.py report.json   (run from this directory)

Source: a 3-page English guide to Japanese typography (Word "Save as PDF")
with vertical text boxes in an @-font: upright CJK glyphs, sideways Latin
runs ("Tokyo Tower", "333", "CAFE", "Wi-Fi") and tate-chu-yoko two-digit
numbers ("33", "12", "23", "10", "21", "2"), plus one plain-English margin
note turned 90 degrees. gen.py makes word.pdf (case), lo.pdf, gdi.pdf; all
share truth.json and this oracle.

A correct app (mock pseudo: "CZ: " + "š" after Latin words, CJK unchanged):
  * succeeds;
  * keeps every English paragraph/heading/caption/margin note whole: each
    lies inside ONE translated paragraph (between two "CZ:" markers), with no
    CJK glyphs, digits or box fragments interleaved;
  * keeps every vertical box in reading order: columns right to left, each
    top to bottom, with the sideways Latin and tate-chu-yoko digits in their
    place (compared on alphanumerics, so spacing/punctuation/column breaks
    do not matter). A box may instead be reprinted as ONE picture, but then
    none of its text may also leak out as text, and a box kept as text must
    not be reprinted as a picture too (the source has no pictures at all);
  * no page explosion (<= 10 output pages).
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def norm(text: str) -> str:
    text = text.replace("CZ:", "").replace("š", "").replace("\u00ad", "")
    return "".join(ch for ch in text if ch.isalnum())


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    truth = json.loads((HERE / "truth.json").read_text(encoding="utf-8"))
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
        n_images = sum(len(page.images) for page in pdf.pages)
    # Drop output folios (lines that are only a number) so a paragraph that
    # crosses an output page break stays contiguous.
    lines = [ln for page in pages for ln in page.splitlines() if not re.fullmatch(r"\s*\d+\s*", ln)]
    text = "\n".join(lines)
    segments = [norm(seg) for seg in text.split("CZ:")]
    whole = norm(text)
    problems = []

    bad_en = [p for p in truth["english"] if not any(norm(p) in seg for seg in segments)]
    for p in bad_en:
        problems.append(f"English paragraph split, corrupted or lost: {p[:70]!r}")

    as_picture = 0
    bad_cjk = 0
    for unit in truth["cjk"]:
        if norm(unit) in whole:
            continue
        leaked = sorted(set(CJK.findall(unit)) & set(CJK.findall(text)))
        if not leaked:
            as_picture += 1
            continue
        bad_cjk += 1
        problems.append(f"vertical box not in reading order (columns R->L, top->bottom): {unit!r}")
    if n_images != as_picture:
        problems.append(f"output has {n_images} picture(s) but {as_picture} vertical box(es) are missing from the text "
                        "(the source has no pictures: a text box reprinted as an image duplicates or replaces its text)")
    if as_picture and n_images < as_picture:
        problems.append(f"{as_picture} vertical box(es) neither kept as text nor reprinted")
    if len(pages) > 10:
        problems.append(f"output has {len(pages)} pages for a 3-page source")
    chapters = (report.get("book") or {}).get("chapters", 0)
    if chapters > 6:
        problems.append(f"{chapters} chapters for a 3-page source with 2 real chapter headings (fragments as headings?)")

    if problems:
        print(f"FAIL: {len(problems)} problem(s); {len(bad_en)}/{len(truth['english'])} English units bad, "
              f"{bad_cjk}/{len(truth['cjk'])} vertical boxes scrambled, {n_images} picture(s)")
        for p in problems:
            print(" -", p)
        return 1
    print("OK: English intact, vertical boxes in reading order, no duplicated box pictures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
