"""Running headers/footers and a diagonal watermark (corpus 50-headers-watermarks).

Advance reader copies print the book title with the current chapter name on
one header baseline, an "Uncorrected proof" footer whose 8pt line rises a
little above the bottom 6 % of an A5 page, and a large diagonal
"CONFIDENTIAL" drawn as real text over the body. The diagonal letters were
read as horizontal text: lone letters became chapters and others spliced into
body words. The header never matched itself (its chapter name varies) and
the recognised footer was not removed. Fixtures are hand-written PDF bytes.
"""
import math

import pdfplumber
import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.visibility import diagonal, reader_page

WIDTH, HEIGHT = 419.53, 595.28
CHAPTERS = ["Chapter One", "Chapter One", "Chapter Two", "Chapter Two", "Chapter Three", "Chapter Three"]
BODY = [
    [["The ferry left the harbour at seven and the gulls followed it",
      "out past the breakwater into the grey morning water."],
     ["Nora stood at the rail and watched the town grow small",
      "until only the church tower showed above the roofs."]],
    [["Her grandmother had crossed the same water every spring",
      "with a basket of eggs and a letter for her sister."],
     ["Nobody on the island remembered the sister any more",
      "though her name was still cut into the chapel door."]],
    [["The salt road ran along the dunes to the old works",
      "where the pans lay empty under a skin of white crust."],
     ["A boy with a red cap was mending nets by the slipway",
      "and he did not look up when the ferry came in."]],
    [["She asked him the way to the house on the point",
      "and he pointed with his chin towards the lighthouse."],
     ["The path climbed through gorse and sheep tracks",
      "and the wind pushed at her back the whole way up."]],
    [["The house was smaller than the photograph promised",
      "and its blue shutters had faded to the colour of slate."],
     ["Inside it smelled of tar and dry lavender",
      "and a clock on the mantel still kept the right time."]],
    [["That night she read the letters by the lamp",
      "one after another until the wick began to smoke."],
     ["In the last one her grandmother wrote about the salt",
      "and about a promise that nobody had kept since."]],
]


def _text(x, y, size, text, gray=0.0):
    return b"BT %.2f g /F1 %s Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (
        gray, str(size).encode(), x, y, text.encode("ascii"))


def _watermark(word: str, degrees: float) -> bytes:
    cos, sin = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return b"q /GS1 gs BT 0.8 0 0 rg /F1 60 Tf %.4f %.4f %.4f %.4f 90 90 Tm (%s) Tj ET Q\n" % (
        cos, sin, -sin, cos, word.encode("ascii"))


def _page(number: int, paragraphs, watermark=b"") -> bytes:
    ops = _text(50, 565, 8, "The Salt Road - Advance Reader Copy") + _text(320, 565, 8, CHAPTERS[number])
    ops += b"0.5 w 50 560 m 370 560 l S\n"
    y = 520
    for lines in paragraphs:
        for line in lines:
            ops += _text(50, y, 10.5, line)
            y -= 14
        y -= 10
    ops += _text(50, 30, 8, "Uncorrected proof - not for resale") + _text(320, 30, 8, f"Page {number + 1} of 6")
    return ops + watermark


def _pdf(pages: list[bytes]) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> /ExtGState << /GS1 << /ca 0.3 >> >> >> >>"
                       % (WIDTH, HEIGHT, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _book() -> bytes:
    return _pdf([_page(n, paragraphs, _watermark("CONFIDENTIAL", 55)) for n, paragraphs in enumerate(BODY)])


def test_watermark_and_running_furniture_are_not_book_text(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_book())

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    assert len(pages) == len(BODY)
    for page, paragraphs in zip(pages, BODY):
        blocks = [block["text"] for block in page["blocks"]]
        assert blocks == [" ".join(lines) for lines in paragraphs], blocks
        assert not any(block["type"] == "heading" for block in page["blocks"]), page["blocks"]


def test_header_with_varying_chapter_name_is_recognised(tmp_path):
    path = tmp_path / "book.pdf"
    path.write_bytes(_book())
    pdf = pdfium.PdfDocument(str(path))
    try:
        repeated = ingest._running_margins(pdf)
    finally:
        pdf.close()
    assert "the salt road - advance reader copy" in repeated
    assert "uncorrected proof - not for resale" in repeated


def test_only_diagonal_glyphs_are_dropped(tmp_path):
    # A crooked scan's invisible text and sideways table text are read; a
    # diagonal stamp is not.
    content = (b"BT /F1 11 Tf 0.9986 0.0523 -0.0523 0.9986 50 400 Tm (Slightly crooked line) Tj ET\n"
               b"BT /F1 11 Tf 0 1 -1 0 380 100 Tm (Sideways table) Tj ET\n"
               b"BT /F1 11 Tf 1 0 0.25 1 50 300 Tm (Synthetic italic) Tj ET\n"
               + _watermark("DRAFT", 45))
    path = tmp_path / "angles.pdf"
    path.write_bytes(_pdf([content]))
    with pdfplumber.open(path) as pl:
        pdf = pdfium.PdfDocument(str(path))
        try:
            chars = reader_page(pl.pages[0], pdf[0], None).chars
        finally:
            pdf.close()
    text = "".join(c["text"] for c in chars)
    for kept in ("Slightlycrookedline", "Sidewaystable", "Syntheticitalic"):
        assert kept in text.replace(" ", ""), text
    assert not any(ch in text for ch in "DRAFT"), text
    assert diagonal({"matrix": (0.57, 0.82, -0.82, 0.57, 0, 0)})
    assert not diagonal({"matrix": (0, -1, 1, 0, 0, 0)})
