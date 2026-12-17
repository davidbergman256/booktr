"""WordArt/Publisher reflections: a heading drawn again mirrored below itself.

Word, Publisher and Canva export a "reflection" effect as one more copy of
the heading's text object with a vertically mirrored text matrix (d < 0),
faded, hanging under the line, on top of glow/shadow/outline copies. A
reader sees the heading once; the upside-down copy is decoration and must
not become a second paragraph, an extra chapter heading, or be merged into
the heading's own line ("Spring Blossoms Spring Blossoms").
"""
from __future__ import annotations

import io

import pdfplumber

from booktr.engine.document import extract_oriented_layout, without_reflections

HEADING = "Spring Blossoms"
BODY = ["Welcome back, friends! After a long and muddy winter the first crocuses",
        "have finally opened along the lane, and the greenhouse is crowded."]


def _pdf(content: bytes) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [6 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 595] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(font: bytes, size: float, x: float, y: float, s: str, *, gray: float = 0.0,
          a: float = 1.0, d: float = 1.0, mode: int = 0) -> bytes:
    escaped = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")
    return (b"%.2f g %.2f G BT %d Tr /%s %.1f Tf %.2f 0 0 %.2f %.2f %.2f Tm (%s) Tj ET\n"
            % (gray, gray, mode, font, size, a, d, x, y, escaped))


def _page(size: float, scale: float, gap: float, mirror: str = "vertical") -> bytes:
    """A WordArt heading (shadow, glow, reflection, fill, outline) over body text."""
    x, y = 60.0, 520.0
    ops = [_text(b"F2", size, x + 3, y - 3, HEADING, gray=.6)]  # shadow
    ops += [_text(b"F2", size, x + dx, y + dy, HEADING, gray=.9, mode=2)
            for dx, dy in ((-4, 1), (4, -1), (-1.5, -4), (1.5, 4))]  # glow
    if mirror == "vertical":  # hangs below the descender line, squashed
        descender = size * .212
        ops.append(_text(b"F2", size, x, y - descender - gap - descender * scale, HEADING, gray=.8, d=-scale))
    else:  # mirrored left-right, printed to the left of the heading's start
        ops.append(_text(b"F2", size, x - gap, y, HEADING, gray=.8, a=-1))
    ops.append(_text(b"F2", size, x, y, HEADING, gray=.2))  # fill
    ops.append(_text(b"F2", size, x, y, HEADING, gray=.1, mode=1))  # outline
    top = y - 2.5 * size - 20
    ops += [_text(b"F1", 11, 48, top - 15 * n, line) for n, line in enumerate(BODY)]
    return _pdf(b"".join(ops))


def _blocks(data: bytes) -> list[dict]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0]
        return extract_oriented_layout(page.chars, [], page.width, page.height, 1)["blocks"]


def test_reflected_heading_is_read_once():
    # 15-18 pt headings with a 60 % reflection 2 or 6 pt below; a 34 pt
    # title whose 1:1 reflection touches its own line box.
    for size, scale, gap in ((18, .6, 2), (15, .6, 6), (34, 1.0, 2)):
        blocks = _blocks(_page(size, scale, gap))
        assert [b["text"] for b in blocks] == [HEADING, " ".join(BODY)], (size, scale, gap)
        assert blocks[0]["type"] == "heading"


def test_left_right_mirrored_copy_is_dropped():
    blocks = _blocks(_page(18, 1.0, 4, mirror="horizontal"))
    assert [b["text"] for b in blocks] == [HEADING, " ".join(BODY)]


def test_mirrored_text_without_an_upright_twin_is_kept():
    def run(text, x0, bottom, d=1.0, size=12.0):
        return [{"text": ch, "x0": x0 + 6 * n, "x1": x0 + 6 * (n + 1), "top": bottom - size, "bottom": bottom,
                 "size": size, "fontname": "F", "matrix": (1, 0, 0, d, x0 + 6 * n, 500 - bottom)}
                for n, ch in enumerate(text)]

    # Mirror writing with nothing upright to reflect, and a reflection of
    # other words, stay; the same words far away (another block) stay too.
    chars = run("AMBULANCE", 10, 100, d=-1) + run("Chorus", 10, 200) + run("Chorus", 10, 230, d=-1)
    chars += run("Refrain", 10, 300) + run("Refrain", 10, 400, d=-1)
    kept = "".join(c["text"] for c in without_reflections(chars))
    assert kept == "AMBULANCEChorusRefrainRefrain"
    plain = run("Chorus", 10, 200)
    assert without_reflections(plain) is plain
