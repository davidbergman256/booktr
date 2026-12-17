"""Oracle for 22-boxes-offsets (run with --mock pseudo).

Input (d_mixed.pdf, built by make_pdfs.py; a/b/c are single-property variants of the same
book): a 4-page English short story "The Orchard at Hartwell" (title page with cover art that
bleeds past the trim, three chapters, one 3:2 illustration in Chapter Two, running header and
page numbers). Every page RENDERS IDENTICALLY in Acrobat/Edge/Chrome/MuPDF, but the page
geometry is unusual:
  * page 1: printer's file -- MediaBox 0.75in larger than the page on every side, BleedBox,
    TrimBox, CropBox = TrimBox. Crop marks and an InDesign slug line
    ("Hartwell_Orchard_interior_v3.indd 1 14/03/2019 10:22:41", "PRINTER PROOF ... Do not
    distribute") are printed OUTSIDE the CropBox, i.e. invisible to every reader;
  * pages 2 and 4: MediaBox centred on the origin, [-198 -306 198 306] (negative coordinates);
  * page 3: both -- printer's file whose MediaBox/CropBox lie in negative coordinates.
A correct app translates exactly what the reader sees:

  * success, job done, output PDF exists, no exception; no OCR call (complete native text layer);
  * every body paragraph present ONCE, pseudo-translated, in reading order; the three chapter
    headings, the title and the author are present;
  * nothing outside the CropBox leaks (slug line, file name, date, "PRINTER PROOF");
  * the running header "The Orchard at Hartwell" is not translated as body text on every page
    (title may appear at most twice: title page + optional metadata title page);
  * the 3:2 illustration appears exactly once, intact, in Chapter Two (between the Chapter Two
    heading and the Chapter Three heading); no other picture except the cover art (once).
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

CHAPTERS = [
    ("Chapter One: The Frost", [
        "The first frost came to Hartwell in the second week of October, earlier than anyone in the valley could remember, and it silvered every branch in the old orchard before dawn.",
        "Thomas Avery walked between the rows with his lantern held low, counting the apples that still hung from the late trees and trying not to think about what the cold would do to them.",
        "His grandmother had planted the orchard in the year the railway reached the village, and every one of her trees still bore fruit, though some of them leaned now like tired old men.",
    ]),
    ("Chapter Two: The Visitor", [
        "On Saturday a woman in a grey coat arrived on the noon train and asked the stationmaster the way to the Avery farm, which caused a good deal of talk in the post office that afternoon.",
        "She introduced herself as Miss Clara Bell from the county agricultural society, and she said that she had come to see the oldest Bramley trees in the whole district with her own eyes.",
        "Thomas showed her the crooked tree by the stone wall, and she stood beneath it for a long while, writing in a small green notebook and sketching the shape of every branch.",
    ]),
    ("Chapter Three: The Harvest", [
        "By the end of the month the whole village had come to help with the picking, children on the low branches and the men on ladders, and the baskets filled faster than anyone expected.",
        "Miss Bell wrote to say that cuttings from the crooked tree would be grafted at the society nursery, so that the old Hartwell apple would grow in a hundred new orchards across the county.",
        "That winter Thomas pruned the trees as his grandmother had taught him, and in the spring the blossom was so thick that from the hill the orchard looked as though it were covered in snow.",
    ]),
]
TITLE, AUTHOR = "The Orchard at Hartwell", "Eleanor Whitcombe"
LEAKS = ["PRINTER PROOF", "Black plate", "Do not distribute", "indd", "14/03/2019", "10:22"]


def letters(text):
    text = text.replace("\u00ad", "").replace("CZ:", " ").replace("š", "").replace("Š", "")
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKC", text).lower())


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    problems = []
    exc = report.get("exception") or {}
    if not report.get("success"):
        print(f"FAIL: a normal digital book (only its page boxes are unusual) was not translated: "
              f"{exc.get('type')} code={exc.get('code')!r} detail={exc.get('detail')!r}")
        sys.exit(1)
    if exc:
        problems.append(f"success reported together with an exception: {exc}")
    status = (report.get("job_status") or {}).get("status")
    if status != "done":
        problems.append(f"job status {status!r}, expected 'done'")
    ocr = (report.get("api_calls") or {}).get("OCR", 0)
    if ocr:
        problems.append(f"{ocr} OCR request(s) for a digital PDF whose every page has a complete visible text "
                        f"layer (native text was judged missing/off-page)")
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        print(f"FAIL: success reported but no output PDF ({out!r})")
        sys.exit(1)

    import pymupdf
    doc = pymupdf.open(out)
    pages = [page.get_text() for page in doc]
    flat_pages = [letters(t) for t in pages]
    full = "\n".join(pages)
    flat = letters(full)

    order = []
    for head, paras in CHAPTERS:
        for unit in [head, *paras]:
            key = letters(unit)
            count = flat.count(key)
            if count == 0:
                # Show what survived, to tell a cut-off paragraph from a missing one.
                state = "only fragments survive" if any(letters(w) in flat for w in unit.split()[3:6]) else "absent"
                problems.append(f"{'heading' if unit == head else 'paragraph'} missing or mangled ({state}): "
                                f"{unit[:70]!r}")
            elif count > 1:
                problems.append(f"duplicated {count}x: {unit[:60]!r}")
            else:
                order.append(flat.index(key))
    if order != sorted(order):
        problems.append("chapters/paragraphs are out of reading order")
    for unit in (TITLE, AUTHOR):
        if letters(unit) not in flat:
            problems.append(f"title page text missing: {unit!r}")
    title_count = flat.count(letters(TITLE))
    if title_count > 2:
        problems.append(f"'{TITLE}' printed {title_count}x: the running header became body text on every page")
    plain = full.replace("š", "").replace("Š", "").replace("\u00ad", "").lower()
    for leak in LEAKS:
        if leak.lower() in plain:
            problems.append(f"text from OUTSIDE the CropBox (printer's slug, invisible in every viewer) was "
                            f"translated: {leak!r}")
            break
    units = [u for u in re.split(r"CZ:", full)[1:] if u.strip()]
    words = re.findall(r"[A-Za-z]{4,}\S*", full)
    marked = sum(1 for w in words if "š" in w)
    if words and marked / len(words) < 0.8:
        problems.append(f"only {marked}/{len(words)} English words carry the pseudo-translation mark")
    if len(units) < 12:
        problems.append(f"only {len(units)} translated ('CZ:') units, expected >= 12")

    # Pictures: illustration (600x400 px, drawn 240x160pt, 3:2) once and in Chapter Two;
    # the cover art (900x500 px, about 1.8:1) at most once; nothing else.
    def first_page(text):
        key = letters(text)
        return next((i for i, t in enumerate(flat_pages) if key in t), None)

    # Locate chapters by the end of their headings (survives a cut-off "Chapter Two:" prefix).
    two = first_page("The Visitor")
    three = first_page("The Harvest")
    ill, cover, other = [], [], []
    for index, page in enumerate(doc):
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            w, h = x1 - x0, y1 - y0
            px = (info.get("width"), info.get("height"))
            if px == (600, 400) or (px[0] and abs(px[0] / px[1] - 1.5) < .08 and px[0] >= 300):
                ill.append((index, w, h))
            elif px[0] and px[1] and 1.6 < px[0] / px[1] < 2.1 and px[0] >= 400:
                cover.append((index, w, h))
            else:
                other.append((index, px, round(w), round(h)))
    if len(ill) != 1:
        problems.append(f"expected the Chapter Two illustration exactly once, found {len(ill)}")
    for index, w, h in ill:
        if min(w, h) < 60 or not 1.3 < w / max(h, 1e-6) < 1.7:
            problems.append(f"illustration not intact: drawn {w:.0f}x{h:.0f}pt (expected about 3:2)")
        if two is not None and three is not None and not two <= index <= three:
            problems.append(f"illustration printed on output page {index + 1}, outside Chapter Two "
                            f"(pages {two + 1}-{three + 1}): picture moved to the wrong chapter")
    if len(cover) > 1:
        problems.append(f"cover art printed {len(cover)}x")
    if other:
        problems.append(f"unexpected pictures (strips/crop marks/fragments?): {other[:4]}")

    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print(f"OK: title page, 3 chapters, 9 paragraphs, illustration in Chapter Two, no slug leak, {doc.page_count} pages")


if __name__ == "__main__":
    main()
