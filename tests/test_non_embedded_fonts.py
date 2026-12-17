"""Text in fonts the PDF only names (corpus 47-non-embedded-fonts).

Print drivers set to "do not embed fonts" and report writers refer to system
fonts by name ("Times New Roman", "Arial,Bold", a Japanese font name in UTF-8)
and often leave out /Widths. Viewers take the advances from the substituted
system font; pdfminer gave every glyph zero width, so each string was stacked
on one x position and the line reader dropped "overprinted" letters ("mills"
-> "mils", "Severn" -> "Svern") while success was reported. The standard-14
Symbol and ZapfDingbats fonts were decoded as Latin letters ("P = a m g Q h",
check marks as the digit 4). An indented two-line block quote was split in two.
Fixtures are hand-written PDF bytes.
"""
from __future__ import annotations

import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.fontsubst import open_layout_pdf
from booktr.engine.visibility import reader_page

BODY = [
    "Tidal mills once ground corn along both banks of the Severn estuary. This paper",
    "gathers the surviving leases, estate maps and a single photograph to describe four",
    "of them, and argues that their decline owed more to the railway than to silting.",
    "Few visitors to the estuary today notice the low banks of stone that once enclosed",
    "the mill ponds at Lydney, Purton and Awre, which filled through a flap gate.",
]
QUOTE = [
    "\u201cThe old mill pond was full of eels, and we children were told never to go near the gate when the",
    "tide was making.\u201d \u2014 Mrs. E. Harper, recorded at Purton in 1978.",
]


def _esc(text: str) -> bytes:
    raw = text.encode("cp1252")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _content() -> bytes:
    out = []
    y = 760
    for line in BODY:
        out.append(b"BT /F1 11 Tf 72 %d Td (%s) Tj ET" % (y, _esc(line)))
        y -= 14
    y -= 10
    # Greek letters and the approx sign in the standard Symbol font.
    out.append(b"BT /F1 11 Tf 72 %d Td (Using the simple relation P = ) Tj /F2 11 Tf (a m) Tj "
               b"/F1 11 Tf ( g Q h, with an efficiency ) Tj /F2 11 Tf (a) Tj "
               b"/F1 11 Tf ( of about 0.6, the head fell by ) Tj /F2 11 Tf (\\273) Tj "
               b"/F1 11 Tf ( 1.8 metres.) Tj ET" % y)
    y -= 24
    out.append(b"BT /F1 11 Tf 72 %d Td (Checklist for field recording, as used by the volunteers:) Tj ET" % y)
    for item in ("photograph the dam and the gate opening from both sides;",
                 "measure the pond area from the current survey map."):
        y -= 14
        # ZapfDingbats code 0x34 (a20) is a heavy check mark.
        out.append(b"BT /F3 11 Tf 86 %d Td (4) Tj /F1 11 Tf ( %s) Tj ET" % (y, _esc(item)))
    y -= 24
    for line in QUOTE:  # an indented block quote in a font named in UTF-8
        out.append(b"BT /F4 10 Tf 102 %d Td (%s) Tj ET" % (y, _esc(line)))
        y -= 13
    y -= 11
    out.append(b"BT /F5 11 Tf 72 %d Td (Silting followed abandonment; it did not cause it.) Tj ET" % y)
    return b"\n".join(out) + b"\n"


def _pdf() -> bytes:
    content = _content()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << "
        b"/F1 5 0 R /F2 7 0 R /F3 8 0 R /F4 9 0 R /F5 11 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /TrueType /BaseFont /Times#20New#20Roman /FontDescriptor 6 0 R >>",
        b"<< /Type /FontDescriptor /FontName /Times#20New#20Roman /Flags 34 /FontBBox [-568 -216 2000 891] "
        b"/ItalicAngle 0 /Ascent 891 /Descent -216 /CapHeight 662 /StemV 80 >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Symbol >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /ZapfDingbats >>",
        b"<< /Type /Font /Subtype /TrueType /BaseFont /#E6#B8#B8#E6#98#8E#E6#9C#9D /FontDescriptor 10 0 R >>",
        b"<< /Type /FontDescriptor /FontName /#E6#B8#B8#E6#98#8E#E6#9C#9D /Flags 34 "
        b"/FontBBox [-500 -300 1300 900] /ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 700 /StemV 80 >>",
        b"<< /Type /Font /Subtype /TrueType /BaseFont /Arial,Bold >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_glyphs_of_fonts_without_widths_advance_like_a_viewer(tmp_path):
    path = tmp_path / "paper.pdf"
    path.write_bytes(_pdf())
    pdf = pdfium.PdfDocument(str(path))
    layout = open_layout_pdf(str(path))
    try:
        page = reader_page(layout.pages[0], pdf[0], None)
        chars = [c for c in page.chars if c["text"].strip()]
        assert all(c["x1"] - c["x0"] > 1 for c in chars), "every visible glyph has an advance"
        text = page.extract_text()
    finally:
        layout.close()
        pdf.close()
    for line in BODY + QUOTE:
        assert line in text
    assert "P = α μ g Q h" in text and "efficiency α of" in text and "≈ 1.8" in text
    assert "✔ photograph the dam" in text and "4 photograph" not in text
    assert "Silting followed abandonment; it did not cause it." in text


def test_paper_in_non_embedded_fonts_reads_word_for_word(fake_engine, monkeypatch):
    # The glyph reader, not PDFium's line fast path, must get it right.
    monkeypatch.setattr(ingest, "_simple_text", lambda *args, **kwargs: None)
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    blocks = [b["text"] for b in pages[0]["blocks"]]
    text = "\n".join(blocks)
    assert " ".join(BODY[:3]) in text and " ".join(BODY[3:]) in text
    assert "P = α μ g Q h, with an efficiency α of about 0.6, the head fell by ≈ 1.8 metres." in text
    assert "✔ photograph the dam" in text and "✔ measure the pond" in text
    assert " ".join(QUOTE) in blocks, "the block quote is one paragraph"
    assert "Silting followed abandonment; it did not cause it." in blocks
