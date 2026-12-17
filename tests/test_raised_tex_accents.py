"""TeX (OT1) háčky raised over ascenders and capitals compose into their letters.

plain TeX's \\accent draws a spacing caron as its own glyph and raises it by
the letter's height above the x-height, so over d, t, l and capitals
(ď, ť, ľ, Ž, Š) it stands higher above the baseline than line grouping
tolerates. Read apart, the carons became a line of their own ("ˇˇ") that
split the paragraph and left "Zdár", and the two carons of "Šť", one letter
apart at different heights, were taken for a drop shadow of each other.

The fixture is a hand-written PDF: one font with fixed 0.5 em letters and
0.6 em wide accents (as wide as Charter's caron, so two neighbouring carons
overlap), each accent drawn separately, centred over its letter.
"""
from __future__ import annotations

import io
import unicodedata

import pdfplumber

from booktr.engine.document import extract_oriented_layout

W, H = 419.53, 595.28  # A5
SIZE, LEADING, LEFT, TOP = 11.0, 13.6, 52.0, 520.0
ADVANCE, ACCENT = .5 * SIZE, .6 * SIZE
CODES = {"\u030c": b"\\200", "\u0301": b"\\264"}  # caron (Differences), acute
FIRST = ["Water managers in Žďár nad Sázavou asked",
         "Pavla Šťastná and Ľubomír Ďurčo to measure",
         "the springs near Loďenice again after the",
         "dry summer of 2015 had emptied them."]
SECOND = ["The ponds of Velké Dářko filled again."]


def _font() -> bytes:
    widths = " ".join("600" if code in (0x80, 0xB4) else "500" for code in range(32, 256))
    return (b"<< /Type /Font /Subtype /Type1 /BaseFont /CSTeXMono /FirstChar 32 /LastChar 255 "
            b"/Widths [%s] /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding "
            b"/Differences [128 /caron] >> >>" % widths.encode())


def _pdf(content: bytes) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>", _font(),
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>" % (W, H),
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _line(text: str, y: float) -> bytes:
    """Base letters in one run; each accent centred over its letter, raised as TeX does."""
    letters, accents = b"", b""
    for n, char in enumerate(text):
        base, *marks = unicodedata.normalize("NFD", char)
        letters += base.encode("ascii")
        for mark in marks:
            # \\accent raises by the letter's height minus the x-height.
            rise = .25 * SIZE if base in "dtl" else .19 * SIZE if base.isupper() else 0
            x = LEFT + n * ADVANCE + (ADVANCE - ACCENT) / 2
            accents += b"BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (SIZE, x, y + rise, CODES[mark])
    return b"BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (SIZE, LEFT, y, letters) + accents


def test_raised_tex_carons_compose_and_never_split_the_paragraph():
    ops = b"".join(_line(text, TOP - LEADING * n) for n, text in enumerate(FIRST))
    ops += _line(SECOND[0], TOP - LEADING * (len(FIRST) + 1.5))
    with pdfplumber.open(io.BytesIO(_pdf(ops))) as pdf:
        page = pdf.pages[0]
        assert "ˇ" in "".join(c["text"] for c in page.chars)  # really drawn apart
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)

    blocks = [block["text"] for block in layout["blocks"]]
    assert blocks == [" ".join(FIRST), SECOND[0]], blocks
    assert "ˇ" not in layout["text"] and "´" not in layout["text"], layout["text"]
