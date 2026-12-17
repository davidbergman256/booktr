"""Filled form fields without appearance streams print their exact values.

Browsers, macOS Preview and XFA data-merge tools save filled answers as field
values only: the AcroForm says /NeedAppearances true, no widget has an /AP
stream, and a static XFA form may even keep an answer only in its datasets
packet with an empty /V. Adobe Reader still prints every answer in its box.
The book must translate each answer once, keep every character (polytonic
Greek, U+2011) and must not reprint the printed answer frames as pictures.
"""
from __future__ import annotations

import zlib

import pypdfium2 as pdfium

from booktr.engine import ingest

NATIVE = ("The novel opens in a narrow stone cottage where Agnes Morrow tends a garden of salt-tolerant "
          "herbs beneath the lighthouse her father keeps.")
QUESTION_1 = "1. Which small object would you keep, and why?"
QUESTION_2 = "2. Would you have opened the letters? Why or why not?"
ANSWER_1 = ("The brass key on the faded ribbon. My father called it his \u1f00\u03b3\u03ac\u03c0\u03b7 key, "
            "and the copper\u2011coloured fog reminds me of pan Dvo\u0159\u00e1k.")
ANSWER_2 = "Yes, but only after supper with the curtains drawn, and I would keep the envelopes in the bread tin."


def _utf16(text: str) -> bytes:
    return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode("ascii") + b">"


def _form_pdf() -> bytes:
    """One Letter page written by hand; the answers live only in field values / XFA datasets."""
    objects: dict[int, bytes] = {}

    def stream(number, data, extra=b""):
        packed = zlib.compress(data)
        objects[number] = (b"<< " + extra + b" /Filter /FlateDecode /Length %d >>\nstream\n" % len(packed)
                           + packed + b"\nendstream")

    objects[1] = b"<< /Type /Catalog /Pages 2 0 R /AcroForm 30 0 R >>"
    objects[2] = b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>"
    objects[3] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                  b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> /Contents 10 0 R /Annots [20 0 R 21 0 R] >>")
    objects[5] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>"
    objects[6] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold /Encoding /WinAnsiEncoding >>"
    content = [b"BT /F2 18 Tf 72 700 Td (Chapter One) Tj ET",
               b"BT /F1 12 Tf 16 TL 72 660 Td (The novel opens in a narrow stone cottage where Agnes Morrow "
               b"tends a garden of salt-tolerant) Tj T* (herbs beneath the lighthouse her father keeps.) Tj ET",
               b"BT /F2 12 Tf 72 600 Td (" + QUESTION_1.encode("latin-1") + b") Tj ET",
               b"BT /F2 12 Tf 72 460 Td (" + QUESTION_2.encode("latin-1") + b") Tj ET",
               # Printed answer frames, drawn just outside the (inset) widgets.
               b"0.6 w 0.55 0.6 0.7 RG 72 512 468 80 re S 72 372 468 80 re S"]
    stream(10, b"\n".join(content))
    widget = (b"<< /Type /Annot /Subtype /Widget /FT /Tx /Ff 4096 /F 4 /P 3 0 R /DA (/Helv 0 Tf 0 g) /MK << >> ")
    objects[20] = widget + b"/T (q4_answer) /V " + _utf16(ANSWER_1) + b" /Rect [73 513 539 591] >>"
    objects[21] = widget + b"/T (q3_answer) /V () /Rect [73 373 539 451] >>"
    xdp = ("<?xml version='1.0' encoding='UTF-8'?><xdp:xdp xmlns:xdp='http://ns.adobe.com/xdp/'>"
           "<template xmlns='http://www.xfa.org/schema/xfa-template/3.3/'><subform name='journal'>"
           "<field name='q4_answer'/><field name='q3_answer'/></subform></template>"
           "<xfa:datasets xmlns:xfa='http://www.xfa.org/schema/xfa-data/1.0/'><xfa:data><journal>"
           f"<q4_answer>{ANSWER_1}</q4_answer><q3_answer>{ANSWER_2}</q3_answer>"
           "</journal></xfa:data></xfa:datasets></xdp:xdp>")
    stream(31, xdp.encode("utf-8"))
    objects[30] = (b"<< /Fields [20 0 R 21 0 R] /NeedAppearances true /DA (/Helv 0 Tf 0 g) /XFA 31 0 R >>")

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


def test_field_values_without_appearances_are_read_exactly_once(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_form_pdf())
    with pdfium.PdfDocument(str(fake_engine.job.source_pdf)) as pdf:
        assert "Agnes" in pdf[0].get_textpage().get_text_bounded()
        assert "brass" not in pdf[0].get_textpage().get_text_bounded()

    pages = ingest.run(fake_engine)

    texts = [" ".join(block["text"].split()) for block in pages[0]["blocks"]]
    joined = " ".join(texts)
    assert NATIVE in joined and QUESTION_1 in joined and QUESTION_2 in joined
    # The /V answer keeps polytonic Greek and the non-breaking hyphen.
    assert ANSWER_1 in texts
    # The answer kept only in the XFA datasets (empty /V) is read too.
    assert ANSWER_2 in texts
    assert joined.count("brass key") == 1 and joined.count("envelopes") == 1
    # The printed frames around the answers are not illustrations.
    assert pages[0]["images"] == []
    assert fake_engine.api.calls == []


def test_xfa_datasets_value_matches_acroform_field_names():
    values = [([("form1", 0), ("page", 0), ("name", 0)], "Ada"),
              ([("form1", 0), ("row", 0), ("cell", 0)], "first"),
              ([("form1", 0), ("row", 1), ("cell", 0)], "second")]
    assert ingest._xfa_value(values, "form1[0].#subform[0].name[0]") == "Ada"
    assert ingest._xfa_value(values, "name") == "Ada"
    assert ingest._xfa_value(values, "form1[0].row[1].cell[0]") == "second"
    assert ingest._xfa_value(values, "form1[0].row[0].cell[0]") == "first"
    assert ingest._xfa_value(values, "missing[0]") == ""
