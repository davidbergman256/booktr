"""Prose in FreeText annotations and filled form fields is read like page text.

Acrobat Reader stores typewriter/FreeText notes and filled form fields outside
the page content stream. The reader sees them printed on the page, so they
must be translated, never silently dropped (or the page called empty).
"""
from __future__ import annotations

import zlib

import pypdfium2 as pdfium

from booktr.engine import ingest

NATIVE = ("My grandfather kept the lighthouse on Gannet Point for thirty-one winters, and every "
          "evening he climbed the iron stairs with a can of paraffin and a rag.")
FREETEXT = "Editor's addition: Grandfather Tobias sailed the schooner Wren before he kept the light."
ANSWER = "I would keep the brass barometer that Grandmother Philippa tapped every morning."
CONTINUED = "Mother sealed the windows with candle wax and sang hymns until the shutters stopped rattling."
STICKY = "Please check this date with Aunt Mabel"


def _text_stream(lines, x, y, size=11, font="Helv", border=None):
    ops = []
    if border:
        ops.append(f"0.5 w 0 0 0 RG {border} re S")
    ops.append(f"BT /{font} {size} Tf {size + 3} TL {x} {y} Td")
    for n, line in enumerate(lines):
        ops.append(("" if n == 0 else "T* ") + "(" + line.replace("(", r"\(").replace(")", r"\)") + ") Tj")
    ops.append("ET")
    return "\n".join(ops).encode("latin-1")


def _wrap(text, width=70):
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def _annotated_pdf() -> bytes:
    """Two Letter pages written by hand; field and note text only in annotations."""
    objects: dict[int, bytes] = {}

    def stream(number, data, extra=b""):
        packed = zlib.compress(data)
        objects[number] = (b"<< " + extra + b" /Filter /FlateDecode /Length %d >>\nstream\n" % len(packed)
                           + packed + b"\nendstream")

    helv = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R /AcroForm 30 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>"
    objects[5] = helv
    objects[6] = b"<< /Type /Font /Subtype /Type1 /BaseFont /ZapfDingbats >>"
    resources = b"/Resources << /Font << /Helv 5 0 R >> >>"
    objects[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] " + resources
                  + b" /Contents 10 0 R /Annots [20 0 R 21 0 R 22 0 R 23 0 R] >>")
    objects[4] = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Annots [24 0 R] >>"
    stream(10, _text_stream(["Chapter One"], 72, 700, size=20) + b"\n"
           + _text_stream(_wrap(NATIVE), 72, 660))
    # FreeText (typewriter) note under the native paragraph.
    stream(11, _text_stream(_wrap(FREETEXT), 2, 40), b"/Type /XObject /Subtype /Form /BBox [0 0 468 56] "
           b"/Resources << /Font << /Helv 5 0 R >> >>")
    objects[20] = (b"<< /Type /Annot /Subtype /FreeText /Rect [72 520 540 576] /F 4 /Contents ("
                   + FREETEXT.encode("latin-1") + b") /DA (0 g /Helv 11 Tf) "
                   b"/AP << /N 11 0 R >> >>")
    # Sticky note: review markup, not book prose.
    stream(12, b"1 1 0 rg 0 0 16 16 re f", b"/Type /XObject /Subtype /Form /BBox [0 0 16 16]")
    objects[21] = (b"<< /Type /Annot /Subtype /Text /Rect [560 700 576 716] /F 28 /Contents ("
                   + STICKY.encode("latin-1") + b") /AP << /N 12 0 R >> >>")
    # Filled multi-line text field with a border, and a ticked check box.
    stream(13, _text_stream(_wrap(ANSWER), 4, 46, border="0.5 0.5 467 69"),
           b"/Type /XObject /Subtype /Form /BBox [0 0 468 70] /Resources << /Font << /Helv 5 0 R >> >>")
    objects[22] = (b"<< /Type /Annot /Subtype /Widget /FT /Tx /Ff 4096 /T (answer) /V (" + ANSWER.encode("latin-1")
                   + b") /DA (0 g /Helv 11 Tf) /Rect [72 400 540 470] /F 4 /P 3 0 R /AP << /N 13 0 R >> >>")
    stream(14, b"BT /ZaDb 12 Tf 2 3 Td (4) Tj ET", b"/Type /XObject /Subtype /Form /BBox [0 0 16 16] "
           b"/Resources << /Font << /ZaDb 6 0 R >> >>")
    objects[23] = (b"<< /Type /Annot /Subtype /Widget /FT /Btn /T (agree) /V /Yes /AS /Yes /Rect [72 360 88 376] "
                   b"/F 4 /P 3 0 R /AP << /N << /Yes 14 0 R >> >> >>")
    # Page 2 has no content stream at all: only a FreeText paragraph.
    stream(15, _text_stream(_wrap(CONTINUED), 2, 40), b"/Type /XObject /Subtype /Form /BBox [0 0 468 56] "
           b"/Resources << /Font << /Helv 5 0 R >> >>")
    objects[24] = (b"<< /Type /Annot /Subtype /FreeText /Rect [72 600 540 656] /F 4 /Contents ("
                   + CONTINUED.encode("latin-1") + b") /DA (0 g /Helv 11 Tf) /AP << /N 15 0 R >> >>")
    # A LiveCycle static form also carries an XFA packet; PDFium may lack XFA.
    stream(31, b"<template xmlns='http://www.xfa.org/schema/xfa-template/2.8/'/>")
    objects[30] = (b"<< /Fields [22 0 R 23 0 R] /NeedAppearances false /DA (/Helv 0 Tf 0 g) "
                   b"/DR << /Font << /Helv 5 0 R /ZaDb 6 0 R >> >> /XFA [(template) 31 0 R] >>")

    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    size = max(objects) + 1
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for number in range(1, size):
        out += (b"%010d 00000 n \n" % offsets[number]) if number in offsets else b"0000000000 65535 f \n"
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref)
    return bytes(out)


def _texts(page):
    return [" ".join(block["text"].split()) for block in page["blocks"]]


def test_freetext_and_filled_field_prose_is_extracted_as_page_text(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_annotated_pdf())
    # The fixture really hides this prose from the content stream.
    with pdfium.PdfDocument(str(fake_engine.job.source_pdf)) as pdf:
        textpage = pdf[0].get_textpage()
        assert "Tobias" not in textpage.get_text_bounded() and "barometer" not in textpage.get_text_bounded()
        assert not pdf[1].get_textpage().get_text_bounded().strip()

    pages = ingest.run(fake_engine)

    first = _texts(pages[0])
    assert "Chapter One" in first
    assert NATIVE in first
    assert FREETEXT in first
    assert ANSWER in first
    # Review markup and check-box glyphs are not book prose.
    joined = " ".join(first)
    assert "Mabel" not in joined and "4" not in joined
    # A field border around its answer is not an illustration.
    assert pages[0]["images"] == []
    # A page whose only prose is a FreeText note is read, not called empty.
    assert _texts(pages[1]) == [CONTINUED]
    assert pages[1]["images"] == [] and not pages[1].get("ocr_image")
    assert fake_engine.api.calls == []


def test_plain_pdf_is_not_rewritten(fake_engine):
    data = _annotated_pdf()
    # Without text-bearing annotations the original file is read unchanged.
    assert ingest._flatten_text_annotations(pdfium, fake_engine.job.source_pdf, {0: [], 1: []}) is None
    fake_engine.job.source_pdf.write_bytes(data)
    flattened = ingest._flatten_text_annotations(
        pdfium, fake_engine.job.source_pdf, {0: [{"data": {"Subtype": "Link"}}]})
    assert flattened is None
