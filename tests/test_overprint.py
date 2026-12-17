"""Overprinted text: fake bold (a copy 0.3 pt along) and grey drop shadows."""
from __future__ import annotations

import io

import pdfplumber

from booktr.engine.document import extract_oriented_layout, without_overprints

TITLE = "The Lighthouse Keeper and His Garden"
QUOTE = "Shelter comes before seed, all summer."
BODY = ["Arrival. I came to the island in a small boat, the keeper", "full of letters and good coffee."]


def _pdf(content: bytes) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(x: float, y: float, size: float, s: str, gray: float = 0.0) -> bytes:
    escaped = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")
    return b"%.2f g BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (gray, size, x, y, escaped)


def _overprinted_page() -> bytes:
    ops = [
        # Title: grey drop shadow first, then black text, then a 0.3 pt fake-bold copy.
        _text(73.5, 698.5, 24, TITLE, .62), _text(72, 700, 24, TITLE), _text(72.3, 700, 24, TITLE),
    ]
    for n, line in enumerate(BODY):
        ops.append(_text(72, 640 - 14 * n, 11, line))
    # Fake-bold lead-in inside the first body line only.
    ops.append(_text(72.3, 640, 11, "Arrival."))
    # A pull quote with a 2.2 pt shadow right and down.
    ops.append(_text(102.2, 577.8, 13, QUOTE, .62))
    ops.append(_text(100, 580, 13, QUOTE))
    return _pdf(b"".join(ops))


def test_fake_bold_and_drop_shadows_are_read_once():
    with pdfplumber.open(io.BytesIO(_overprinted_page())) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    text = layout["text"]
    assert TITLE in text
    assert QUOTE in text
    assert " ".join(BODY) in text or all(line in text for line in BODY)
    assert "TT" not in text and "AArr" not in text and "SShh" not in text


def test_repeated_letters_and_lines_are_not_mistaken_for_overprint():
    def glyph(text, x0, bottom, size=10.0, width=5.0):
        return {"text": text, "x0": x0, "x1": x0 + width, "top": bottom - size, "bottom": bottom,
                "size": size}

    # "ll" and "ee" one advance apart, a narrow "i" pair with tight tracking,
    # and the same letter on the next line stay; a 0.3 pt copy goes.
    chars = [glyph("l", 10, 100, width=2.2), glyph("l", 12.2, 100, width=2.2),
             glyph("e", 20, 100), glyph("e", 24.6, 100),
             glyph("e", 20, 112), glyph("x", 40, 100), glyph("x", 40.3, 100)]
    kept = without_overprints(chars)
    assert [c["text"] for c in kept] == ["l", "l", "e", "e", "e", "x"]
