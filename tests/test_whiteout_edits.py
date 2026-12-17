"""Text an editor whited out in a later revision is not read (corpus 46-incremental-updates).

Online PDF editors and Acrobat comments "delete" or "replace" text by painting an
opaque box over it (appended content streams, an incremental save) and typing the
correction on top. Viewers show only the box and the new text, but the glyph reader
kept the old glyphs too: old and new letters on the same baselines interleaved into
salad ("EEaacchh"), struck paragraphs were translated, the white boxes became
"illustrations" with English text baked in, and freed xref-stream entries of a deleted
page were reported as damaged cross-reference data. Fixtures are hand-written PDF bytes.
"""
import re

import pdfplumber
import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.visibility import reader_page

ORIGINAL = (
    b"q 0.9 0.9 0.9 rg 70 456 400 16 re f Q\n"  # shading painted before its text
    b"BT /F1 16 Tf 72 740 Td (Chapter Three: The Fruit Store) Tj ET\n"
    b"BT /F1 11 Tf 72 700 Td (Each quince was wrapped in tissue and laid on the slate.) Tj ET\n"
    b"BT /F1 11 Tf 72 660 Td (This struck paragraph was deleted by the author.) Tj ET\n"
    b"BT /F1 11 Tf 72 620 Td (Highlighted words stay readable under a translucent marker.) Tj ET\n"
    b"BT /F1 11 Tf 72 580 Td (Multiplied words stay readable too.) Tj ET\n"
    b"BT /F1 11 Tf 72 540 Td (Hidden under a white comment box.) Tj ET\n"
    b"BT /F1 11 Tf 72 500 Td (Visible beside a translucent comment box.) Tj ET\n"
    b"BT /F1 11 Tf 72 460 Td (Shaded box text stays.) Tj ET\n"
)
EDIT = (  # appended by the editor's incremental save
    b"q 1 1 1 rg 70 734 400 24 re h f Q\n"
    b"BT /F1 14 Tf 72 740 Td (Chapter Three: The Apple Loft) Tj ET\n"
    b"q 1 1 1 rg 70 696 400 16 re f Q\n"
    b"BT /F1 11 Tf 72 700 Td (Each quince was wrapped in brown paper.) Tj ET\n"
    b"q 1 1 1 rg 70 640 400 34 re f Q\n"
    b"q /GSa gs 1 1 0 rg 70 616 400 16 re f Q\n"
    b"q /GSm gs 1 1 0 rg 70 576 400 16 re f Q\n"
)
BOXES = b"q 1 1 1 rg 72 600 300 60 re f Q\nq 0.4 0.5 0.6 rg 72 300 300 60 re f Q\n"


def _pdf(pages: list[tuple[list[bytes], bytes]]) -> bytes:
    """pages: (content streams, extra page dictionary entries)."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               b"<< /GSa << /ca 0.4 >> /GSm << /BM /Multiply >> >>"]
    kids = []
    for streams, extra in pages:
        refs = []
        for content in streams:
            objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
            refs.append(b"%d 0 R" % len(objects))
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents [" + b" ".join(refs)
                       + b"] /Resources << /Font << /F1 3 0 R >> /ExtGState 4 0 R >> " + extra + b">>")
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"] /Count %d >>" % len(kids)
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


SQUARES = (b"/Annots [<< /Type /Annot /Subtype /Square /Rect [70 536 470 552] /F 4 /IC [1 1 1] /C [1 1 1] "
           b"/Contents (delete this) >> << /Type /Annot /Subtype /Square /Rect [70 496 470 512] /F 4 "
           b"/IC [1 1 1] /CA 0.5 >>] ")


def _read(path, index=0) -> str:
    with pdfplumber.open(path) as pl:
        pdf = pdfium.PdfDocument(str(path))
        try:
            page = reader_page(pl.pages[index], pdf[index], None)
            return page.extract_text()
        finally:
            pdf.close()


def test_whited_out_text_is_dropped_and_corrections_read_once(tmp_path):
    path = tmp_path / "edited.pdf"
    path.write_bytes(_pdf([([ORIGINAL, EDIT], SQUARES)]))
    text = _read(path)
    lines = text.splitlines()
    assert "Chapter Three: The Apple Loft" in lines
    assert "Each quince was wrapped in brown paper." in lines
    for gone in ("Fruit Store", "tissue", "struck paragraph", "Hidden under"):
        assert gone not in text
    assert not re.search(r"([a-z])\1([a-z])\2([a-z])\3", text.casefold())  # no letter salad
    # Translucent and blended fills (highlights), translucent comments and fills
    # painted before the text hide nothing.
    for kept in ("Highlighted words stay readable under a translucent marker.",
                 "Multiplied words stay readable too.", "Visible beside a translucent comment box.",
                 "Shaded box text stays."):
        assert kept in lines


def test_paper_white_boxes_are_not_illustrations(tmp_path):
    path = tmp_path / "boxes.pdf"
    path.write_bytes(_pdf([([ORIGINAL, EDIT], b""), ([BOXES], b"")]))
    (tmp_path / "assets").mkdir()
    pdf = pdfium.PdfDocument(str(path))
    try:
        assert ingest._vector_images(pdf[0], 1, tmp_path, 1, []) == []
        images = ingest._vector_images(pdf[1], 2, tmp_path, 1, [])
    finally:
        pdf.close()
    assert [[round(v) for v in image["bbox"]] for image in images] == [[72, 432, 372, 492]]


def test_freed_xref_stream_entries_are_not_damage(tmp_path):
    """An Acrobat save freeing a deleted page's objects in a multi-range xref stream."""
    content = b"BT /F1 12 Tf 72 720 Td (A page that survived the edit.) Tj ET"
    bodies = {1: b"<< /Type /Catalog /Pages 2 0 R >>",
              2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
              3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
                 b"/Resources << /Font << /F1 5 0 R >> >> >>",
              4: b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
              5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    out = bytearray(b"%PDF-2.0\n")
    offsets = {}
    for number, body in bodies.items():
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    offsets[6] = len(out)

    def entry(kind, field2, field3):
        return bytes([kind]) + field2.to_bytes(4, "big") + field3.to_bytes(2, "big")

    # Ranges 0-5 and 6-7: object 6 is this xref stream, object 7 the freed page (type 0).
    data = (entry(0, 0, 65535) + b"".join(entry(1, offsets[n], 0) for n in range(1, 6))
            + entry(1, offsets[6], 0) + entry(0, 0, 1))
    out += (b"6 0 obj\n<< /Type /XRef /Size 8 /Index [0 6 6 2] /W [1 4 2] /Root 1 0 R /Length %d >>\nstream\n"
            % len(data) + data + b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % offsets[6])
    path = tmp_path / "freed.pdf"
    path.write_bytes(bytes(out))
    with pdfplumber.open(path) as pl:
        assert "survived" in pl.pages[0].extract_text()
        assert ingest._xref_damaged(pl, path, 1) is False
