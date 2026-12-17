"""Book typography: drop caps, faux small caps and letter-spaced (tracked) text."""
from __future__ import annotations

import io

import pdfplumber
import pypdfium2

from booktr.engine.document import extract_oriented_layout, without_running_margins
from booktr.engine.ingest import _running_margins

HEADER = "THE KEEPER'S DAUGHTER"
BODY = ["he lamp had been lit at dusk for one hundred and twelve",
        "years, and in all that time nobody in the Hale family",
        "had ever let it go dark. My grandfather wound the",
        "clockwork every four hours before breakfast."]
QUOTE = "Keep the light, whatever else is lost."


def _pdf(pages: list[bytes]) -> bytes:
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages))).encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>"]
    for n, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(x: float, y: float, size: float, s: str, tc: float = 0.0) -> bytes:
    escaped = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")
    return b"BT /F1 %.1f Tf %.2f Tc 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (size, tc, x, y, escaped)


def _page(number: int) -> bytes:
    ops = [_text(230, 742, 8, HEADER, 2.4),           # tracked running header
           _text(226, 620, 13, "CHAPTER ONE", 7.0)]  # tracked chapter label
    # Three-line drop cap: the "T" sits on the third body line's baseline and
    # the first three lines are indented beside it; then a full-width line.
    ops.append(_text(90, 560 - 31, 58.3, "T"))
    for n, line in enumerate(BODY):
        ops.append(_text(130 if n < 3 else 90, 560 - 15.5 * n, 11.5, line))
    ops.append(_text(120, 450, 10.5, QUOTE, 2.2))     # tracked pull quote
    ops.append(_text(303, 40, 10, str(number)))
    return b"".join(ops)


def test_drop_cap_and_tracked_lines_are_read_as_words():
    with pdfplumber.open(io.BytesIO(_pdf([_page(1)]))) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    texts = [block["text"].replace("\u2019", "'") for block in layout["blocks"]]
    assert "T" + " ".join(BODY) in texts, texts
    assert HEADER in texts and "CHAPTER ONE" in texts and QUOTE in texts, texts
    paragraph = next(b for b in layout["blocks"] if b["text"].startswith("The lamp"))
    assert paragraph["type"] == "paragraph"


def test_tracked_running_header_is_dropped_like_an_untracked_one():
    data = _pdf([_page(n) for n in range(1, 5)])
    pdfium = pypdfium2.PdfDocument(data)
    try:
        repeated = _running_margins(pdfium)
    finally:
        pdfium.close()
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[1]
        chars = without_running_margins(page.chars, page.height, repeated)
        layout = extract_oriented_layout(chars, page.lines, page.width, page.height, 2)
    assert "KEEPER" not in layout["text"], layout["text"]
    assert "CHAPTER ONE" in layout["text"]


def test_large_numeral_beside_one_heading_line_and_spaced_digits_stay_apart():
    ops = [_text(90, 600, 48, "1"), _text(130, 620, 20, "Introduction"),
           _text(90, 500, 11, "1"), _text(110, 500, 11, "2"), _text(130, 500, 11, "3"),
           _text(150, 500, 11, "4"), _text(170, 500, 11, "5")]
    with pdfplumber.open(io.BytesIO(_pdf([b"".join(ops)]))) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    assert "1Introduction" not in layout["text"]
    assert "1 2 3 4 5" in layout["text"], layout["text"]
