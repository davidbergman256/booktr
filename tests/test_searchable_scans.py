"""Searchable scans: a page raster with an aligned invisible (Tr 3) OCR layer."""
from __future__ import annotations

import zlib

from booktr.engine import ingest

LETTER = (612, 792)
SCAN_BOX = (0, 297, 306, 495)  # x, y (PDF bottom-up), width, height: 31% of Letter


def _pdf(pages: list[bytes], image: tuple[int, int, bytes], box=SCAN_BOX) -> bytes:
    """Hand-written PDF: each page draws the image at box (SCAN_BOX) plus its text stream."""
    iw, ih, pixels = image
    data = zlib.compress(pixels)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
               b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (iw, ih, len(data))
               + data + b"\nendstream"]
    kids = []
    x, y, w, h = box
    for text in pages:
        content = b"q %d 0 0 %d %d %d cm /Im1 Do Q\n" % (w, h, x, y) + text
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> >>"
                       % (*LETTER, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _lines(lines, x, top, mode):
    ops = [b"BT /F1 9 Tf %d Tr" % mode]
    for n, line in enumerate(lines):
        ops.append(b"1 0 0 1 %d %d Tm (%s) Tj" % (x, top - 14 * n, line.encode("ascii")))
    ops.append(b"ET\n")
    return b" ".join(ops)


def _scan_image():
    iw, ih = 153, 248
    pixels = bytearray(b"\xf0" * iw * ih)
    for row in range(20, 200, 7):  # dark "print" rows
        pixels[row * iw + 20: row * iw + 130] = b"\x30" * 110
    return iw, ih, bytes(pixels)


PROSE = ["The letter came on a Tuesday morning.", "Who is it from, Marta asked him.",
         "The mainland office, said the keeper.", "She waited while he kept reading it.",
         "Outside, the gulls were quarrelling."]


def test_small_searchable_scan_is_ocred_not_reproduced_as_illustration(fake_engine):
    # A pocket paperback scanned at actual size onto Letter: the raster covers
    # only 31% of the page, under an invisible OCR layer with its own folio.
    hidden = _lines(PROSE, 30, 760, 3) + _lines(["4"], 150, 330, 3)
    fake_engine.job.source_pdf.write_bytes(_pdf([hidden, hidden], _scan_image()))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 2
    for page in pages:
        rasters = [a for a in page["images"] if a["id"].startswith("img-")]
        assert rasters and all(a["role"] == "scan_background" for a in rasters)
        assert "4" not in [b["text"] for b in page["blocks"]]


def test_native_page_keeps_small_picture_with_ocr_labels(fake_engine):
    # A digital page whose small picture had its few labels OCR'd invisibly:
    # the visible prose dominates, so the picture stays an illustration.
    visible = _lines(PROSE * 3, 330, 760, 0) + _lines(["Fig"], 60, 600, 3)
    fake_engine.job.source_pdf.write_bytes(_pdf([visible, visible], _scan_image()))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    for page in pages:
        assert [a["role"] for a in page["images"] if a["id"].startswith("img-")] == ["illustration"]


GARBAGE = ["Tbc 1lqbfhoii5c kceper rcad f0r", "%CHAPTERONE^ 0ricl bc0vy tbe",
           "wb0 .kcc10 sbc a5kcd hinn", "Ouf5idc tbc gu1|5 wcre", "q,10fbc qnarre11ing ~^%"]
FIT_BOX = (106, 87, 400, 618)  # 'fit to page' scan of a small book: 51% of Letter


def test_misaligned_garbage_ocr_layer_is_ignored_and_scan_is_ocred(fake_engine):
    # A copier's searchable PDF: readable scans placed fit-to-page, with an
    # invisible OCR layer that is garbage and, through a DPI bug, shrunk into
    # the bottom-left margin where it overlaps no picture at all.
    hidden = _lines(GARBAGE, 10, 80, 3)
    fake_engine.job.source_pdf.write_bytes(_pdf([hidden, hidden, hidden], _scan_image(), FIT_BOX))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 3
    for page in pages:
        rasters = [a for a in page["images"] if a["id"].startswith("img-")]
        assert rasters and all(a["role"] == "scan_background" for a in rasters)
        text = " ".join(b["text"] for b in page["blocks"])
        assert "kceper" not in text and "0ricl" not in text


def test_visible_prose_beside_large_picture_is_not_a_scan(fake_engine):
    # The same page-sized picture with ordinary visible text in the margin and
    # only a stray invisible word: a native page, so no OCR and the picture
    # stays an illustration.
    text = _lines(PROSE, 10, 80, 0) + _lines(["Fig"], 10, 10, 3)
    fake_engine.job.source_pdf.write_bytes(_pdf([text, text], _scan_image(), FIT_BOX))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    for page in pages:
        assert [a["role"] for a in page["images"] if a["id"].startswith("img-")] == ["illustration"]
