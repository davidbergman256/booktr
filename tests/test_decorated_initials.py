"""Decorated (historiated) initials drawn as pictures or vector art.

Library e-books (Gutenberg HTML printed to PDF, Word, InDesign, LaTeX
lettrine) open each chapter with a picture of the first letter on an
ornamental ground; the text layer starts with the rest ("he lamp ...", or
"had never ..." when the initial is the word "I"). The letter is in the
tagged /Figure's /Alt or in an /ActualText span around the picture. BookTr
must read it as the paragraph's first letter (keeping "I" and "A" words of
their own) and must not reprint the English letter as an illustration.
"""
from __future__ import annotations

from booktr.engine import ingest

SIZE, LEAD = 11.0, 15.0
SIDE = 2 * LEAD + SIZE * .66  # beside three lines, top at the first cap height
PAGES = [
    ("T", "figure-alt", [
        "he lamp had been lit every evening for forty-one years, and in",
        "all that time the keeper had never once let the flame go out.",
        "He climbed the iron stair at dusk with a can of oil in one hand",
        "and a rag in the other, counting the steps aloud as his father had",
        "taught him, and he did not stop until the great lens turned.",
    ]),
    ("I", "actual-text", [
        "had never seen the sea before that winter, and I confess that my",
        "first sight of it frightened me more than anything I had read in",
        "books. It was not blue at all but the colour of slate, and it",
        "moved as if something enormous were breathing underneath it. We",
        "had supper by the fire and the keeper had nothing more to say.",
    ]),
    ("A", "vector-alt", [
        "storm came out of the north on the third night of my stay, and by",
        "midnight the whole island seemed to shake. Spray burst over the",
        "gallery rail and ran down the tower windows in sheets, and the",
        "keeper said that such a storm came only once in a long while,",
        "so we sat up together and listened to the wind in the chimney.",
    ]),
]
EXPECTED = ["The lamp had been lit", "I had never seen the sea", "A storm came out of the north"]


def _text(x: float, y: float, s: str) -> bytes:
    escaped = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")
    return b"BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (SIZE, x, y, escaped)


def _pdf() -> bytes:
    """Three tagged pages: a /Figure /Alt raster, an /ActualText raster, a /Figure /Alt drawing."""
    # Objects: 1 catalog, 2 pages, 3 font, 4 struct root, 5 document elem,
    # 6 initial picture (4x4 red), 7 plate picture (2x2 grey), 8 parent tree,
    # then per page: page, contents, figure elem, paragraph elem.
    objects: dict[int, bytes] = {}
    red = b"\xb0\x18\x20" * 16
    objects[6] = (b"<< /Type /XObject /Subtype /Image /Width 4 /Height 4 /ColorSpace /DeviceRGB "
                  b"/BitsPerComponent 8 /Length %d >>\nstream\n" % len(red) + red + b"\nendstream")
    grey = b"\x60\x90\xc0\x30"
    objects[7] = (b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray "
                  b"/BitsPerComponent 8 /Length %d >>\nstream\n" % len(grey) + grey + b"\nendstream")
    kids, elements, parents = [], [], []
    for n, (letter, kind, lines) in enumerate(PAGES):
        page, contents, figure, paragraph = 9 + 4 * n, 10 + 4 * n, 11 + 4 * n, 12 + 4 * n
        y = 520.0
        top = y + SIZE * .66
        ops = []
        if kind == "actual-text":
            ops.append(b"/Span <</ActualText (%s)>> BDC\n" % letter.encode())
        else:
            ops.append(b"/Figure <</MCID 0>> BDC\n")
        if kind == "vector-alt":
            # A parchment square, a border and a crude letter outline.
            ops.append(b"0.93 0.88 0.77 rg 0.27 0.2 0.12 RG 1.2 w %.2f %.2f %.2f %.2f re B\n"
                       % (48, top - SIDE, SIDE, SIDE))
            ops.append(b"0.67 0.1 0.12 rg %.2f %.2f m %.2f %.2f l %.2f %.2f l h f\n"
                       % (48 + 8, top - SIDE + 6, 48 + SIDE / 2, top - 6, 48 + SIDE - 8, top - SIDE + 6))
        else:
            ops.append(b"q %.2f 0 0 %.2f %.2f %.2f cm /Im1 Do Q\n" % (SIDE, SIDE, 48, top - SIDE))
        ops.append(b"EMC\n")
        ops.append(b"/P <</MCID 1>> BDC\n")
        for m, line in enumerate(lines):
            ops.append(_text(48 + (SIDE + 6 if m < 3 else 0), y, line))
            y -= LEAD
        ops.append(b"EMC\n")
        if kind == "actual-text":
            # A labelled plate ("B") is a picture, not an initial.
            ops.append(b"/Span <</ActualText (B)>> BDC q 200 0 0 120 110 %.2f cm /Im2 Do Q EMC\n" % (y - 140))
        stream = b"".join(ops)
        objects[contents] = b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
        objects[page] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 595] /Contents %d 0 R "
                         b"/StructParents %d /Resources << /Font << /F1 3 0 R >> "
                         b"/XObject << /Im1 6 0 R /Im2 7 0 R >> >> >>" % (contents, n))
        alt = b"" if kind == "actual-text" else b" /Alt (%s)" % letter.encode()
        objects[figure] = b"<< /Type /StructElem /S /Figure /P 5 0 R /Pg %d 0 R /K 0%s >>" % (page, alt)
        objects[paragraph] = b"<< /Type /StructElem /S /P /P 5 0 R /Pg %d 0 R /K 1 >>" % page
        kids.append(b"%d 0 R" % page)
        elements += [b"%d 0 R" % figure, b"%d 0 R" % paragraph]
        parents.append(b"%d [%d 0 R %d 0 R]" % (n, figure, paragraph))
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R /StructTreeRoot 4 0 R /MarkInfo << /Marked true >> >>"
    objects[2] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>"
    objects[4] = b"<< /Type /StructTreeRoot /K 5 0 R /ParentTree 8 0 R /ParentTreeNextKey %d >>" % len(PAGES)
    objects[5] = b"<< /Type /StructElem /S /Document /P 4 0 R /K [%s] >>" % b" ".join(elements)
    objects[8] = b"<< /Nums [%s] >>" % b" ".join(parents)
    out, offsets = bytearray(b"%PDF-1.7\n"), []
    for number in range(1, max(objects) + 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(offsets) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(offsets) + 1, xref)
    return bytes(out)


def test_decorated_initials_are_read_as_letters_and_not_reprinted(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    assert len(pages) == len(PAGES)
    for page, expected, (_, _, lines) in zip(pages, EXPECTED, PAGES):
        texts = [b["text"] for b in page["blocks"] if b["type"] == "paragraph"]
        assert len(texts) == 1 and texts[0].startswith(expected), texts
        assert texts[0].endswith(lines[-1]), texts
    # Only the labelled plate is still a picture; no English initial is.
    images = [image for page in pages for image in page["images"]]
    assert [(image["source_page"], round(image["bbox"][2] - image["bbox"][0])) for image in images] == [(2, 200)]
    for image in images:
        assert (fake_engine.job.dir / image["path"]).is_file()


def test_only_letters_count_as_an_initial():
    assert ingest._initial_letters(" T ") == "T"
    assert ingest._initial_letters("\u201cT") == "\u201cT"
    for text in ("", "Map", "3", "A1", "Figure 2", "*", "T H"):
        assert ingest._initial_letters(text) is None, text
