"""Justified lines drawn glyph by glyph from right to left.

Some report engines and print drivers write a left-to-right line backwards:
one TJ array per line, last letter first, each glyph followed by a kerning
number that steps back to the previous letter, with Tc/Tw justification.
Viewers show an ordinary page, but PDFium's text is in stream order, so the
PDFium fast path translated mirrored prose ("ehT sub morf") and the running
header key ("ruobrah teiuq eht") never matched the glyph parser's line, which
turned the header into a chapter heading on every page.
"""
from __future__ import annotations

import pypdfium2 as pdfium

from booktr.engine import ingest

W, H = 420.0, 595.0
SIZE, LEAD, LEFT = 10.5, 14.0, 56.0
HEADER = "THE QUIET HARBOUR"
PARAGRAPHS = [
    ["The bus from the county town stops at the top", "of the hill, and the rest of the way is on foot",
     "down a lane between two stone walls."],
    ["Within an hour I had been introduced to the", "harbour master, the baker and a dog that", "followed me home."],
    ["By the second month I had stopped wearing a", "watch and learned the tides from the boats",
     "that went out before dawn each day."],
    ["On the last morning the water was flat and", "grey, and nobody came down to the quay to", "see the ferry leave."],
]


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _line(text: str, x: float, y: float, size: float, tc: float, tw: float, backward: bool) -> str:
    if not backward:
        return f"BT /F1 {size:g} Tf {tc:.3f} Tc {tw:.3f} Tw 1 0 0 1 {x:.3f} {y:.3f} Tm ({_esc(text)}) Tj ET\n"
    advance = [.6 * size + tc + (tw if ch == " " else 0) for ch in text]  # Courier: 600 units
    pos = [x + sum(advance[:n]) for n in range(len(text))]
    items, pen = [], None
    for n in reversed(range(len(text))):
        if pen is not None:
            items.append(f"{(pen - pos[n]) * 1000 / size:.2f}")  # TJ number k moves by -k/1000 em
        items.append(f"({_esc(text[n])})")
        pen = pos[n] + advance[n]
    return (f"BT /F1 {size:g} Tf {tc:.3f} Tc {tw:.3f} Tw 1 0 0 1 {pos[-1]:.3f} {y:.3f} Tm "
            f"[{' '.join(items)}] TJ ET\n")


def _pdf(backward: bool) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in PARAGRAPHS:
        content = _line(HEADER, 150, H - 40, SIZE, 1.5, 0, backward)
        y = H - 90
        for number, line in enumerate(lines):
            indent = 18 if number == 0 else 0
            slack = 300 - indent - .6 * SIZE * len(line)
            tw = 0 if number == len(lines) - 1 else max(0.0, slack * .65 / max(1, line.count(" ")))
            content += _line(line, LEFT + indent, y, SIZE, .2, tw, backward)
            y -= LEAD
        data = content.encode("latin-1")
        objects.append(b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %g %g] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (W, H, len(objects)))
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


def test_fixture_stream_order_is_mirrored_in_pdfium():
    pdf = pdfium.PdfDocument(_pdf(backward=True))
    try:
        text_page = pdf[0].get_textpage()
        assert "ruobrah teiuq eht".upper() in text_page.get_text_bounded().upper().replace("\r", "")
        text_page.close()
        assert ingest._backward_glyphs(pdf[0])
    finally:
        pdf.close()
    pdf = pdfium.PdfDocument(_pdf(backward=False))
    try:
        assert not ingest._backward_glyphs(pdf[0])
    finally:
        pdf.close()


def _check(pages):
    assert len(pages) == len(PARAGRAPHS)
    for page, lines in zip(pages, PARAGRAPHS):
        assert HEADER not in page["text"] and "RUOBRAH" not in page["text"].upper(), page["text"]
        texts = [b["text"] for b in page["blocks"] if b["type"] == "paragraph"]
        assert texts == [" ".join(lines)], texts
        assert not any(b["type"] == "heading" for b in page["blocks"]), page["blocks"]


def test_backward_drawn_justified_lines_read_in_visual_order(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf(backward=True))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    _check(pages)


def test_forward_drawn_lines_read_the_same(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf(backward=False))

    _check(ingest.run(fake_engine))
