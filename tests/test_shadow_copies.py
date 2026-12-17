"""Text effects exported as extra copies of whole runs (Publisher/Canva).

Office "Offset" shadows draw a grey copy of a heading 3 pt to the right on
the same baseline, or of every call-out line 3.5 pt straight down; Canva
"Echo" draws two fading copies at 1x and 2x a 0.17 em diagonal. Each copy
must be read once ("Spring Salads", not "Spriing  Sallads"), shadow lines
must not interleave with their originals or shift the paragraph margin, and
the plain tinted box behind a call-out is not an illustration.
"""
from __future__ import annotations

import io

import pdfplumber
import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.document import extract_layout, without_overprints

HEADING = "Spring Salads"
BODY = [
    ["Early in the year the market tables fill with tender leaves and the",
     "first thin spears of asparagus, so buy the freshest greens you can."],
    ["Wash the leaves in plenty of cold water and lift them out with your",
     "hands, leaving the grit behind in the bowl before you dry them."],
]
TIP = ["Market tip: ask the stallholder which lettuce was picked this",
       "morning. Most will gladly tell you, and many add herbs for free."]


def _pdf(content: bytes) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [6 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 595] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 7 0 R >> >> >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(font: bytes, size: float, x: float, y: float, s: str, gray: float = 0.0) -> bytes:
    escaped = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")
    return b"%.2f g BT /%s %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (gray, font, size, x, y, escaped)


def _page(effect: str) -> bytes:
    ops = []
    y = 500.0
    if effect == "offset":  # Office "Offset: Right", blur 0
        ops.append(_text(b"F2", 18, 51, y, HEADING, .6))
    else:  # Canva "Echo": copies at 2d and d behind the main text
        d = 18 * .17
        ops += [_text(b"F2", 18, 48 + 2 * d, y - 2 * d, HEADING, .85), _text(b"F2", 18, 48 + d, y - d, HEADING, .7)]
    ops.append(_text(b"F2", 18, 48, y, HEADING, .2))
    y -= 32
    for n, paragraph in enumerate(BODY):
        for m, line in enumerate(paragraph):
            ops.append(_text(b"F1", 11, 48 + (16 if n and not m else 0), y, line))
            y -= 15
        y -= 5
    # The call-out: a tinted box (rounded corners) behind 9 pt tip lines.
    top, bottom = y - 4, y - 14 - 12.5 * len(TIP)
    k = 4.0
    ops.append(b"0.93 0.97 0.95 rg 0.75 0.85 0.8 RG 0.8 w "
               b"%.2f %.2f m %.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c %.2f %.2f l "
               b"%.2f %.2f %.2f %.2f %.2f %.2f c %.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c "
               b"%.2f %.2f l %.2f %.2f %.2f %.2f %.2f %.2f c h B\n"
               % (48 + k, bottom, 372 - k, bottom, 372, bottom, 372, bottom, 372, bottom + k,
                  372, top - k, 372, top, 372, top, 372 - k, top, 48 + k, top,
                  48, top, 48, top, 48, top - k, 48, bottom + k, 48, bottom, 48, bottom, 48 + k, bottom))
    y = top - 16
    for line in TIP:
        if effect == "offset":  # "Offset: Bottom", distance 3.5 pt, drawn first
            ops.append(_text(b"F3", 9, 60, y - 3.5, line, .72))
        ops.append(_text(b"F3", 9, 60, y, line))
        y -= 12.5
    return _pdf(b"".join(ops))


def _blocks(data: bytes) -> list[dict]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0]
        return extract_layout(page.chars, page.width, page.height, 1)["blocks"]


def test_offset_and_echo_copies_are_read_once_and_keep_paragraphs():
    expected = [HEADING, *(" ".join(p) for p in BODY), " ".join(TIP)]
    for effect in ("offset", "echo"):
        blocks = _blocks(_page(effect))
        assert [b["text"] for b in blocks] == expected, effect
        assert blocks[0]["type"] == "heading"


def test_genuine_repeats_close_by_are_kept():
    def run(text, x0, bottom, size=11.0, gray=0.0, advance=5.5):
        return [{"text": ch, "x0": x0 + n * advance, "x1": x0 + (n + 1) * advance, "top": bottom - size,
                 "bottom": bottom, "size": size, "fontname": "F", "non_stroking_color": (gray,)}
                for n, ch in enumerate(text)]

    # The same line repeated one leading lower (13 pt at 11 pt), the same
    # word twice on one line in another colour: real text, both kept.
    chars = run("Chorus", 10, 100) + run("Chorus", 10, 113) + run("No", 10, 140) + run("No", 30, 140, gray=.5)
    assert "".join(c["text"] for c in without_overprints(chars)) == "ChorusChorusNoNo"
    # A lighter copy of a run 3.5 pt below, drawn first, goes.
    chars = run("Market tip", 10, 103.5, gray=.7) + run("Market tip", 10, 100)
    kept = without_overprints(chars)
    assert "".join(c["text"] for c in kept) == "Market tip" and kept[0]["bottom"] == 100


def test_plain_box_behind_a_call_out_is_no_illustration():
    data = _page("offset")
    blocks = _blocks(data)
    tip = blocks[-1]
    box = [47.2, tip["bbox"][1] - 9, 372.8, tip["bbox"][3] + 9]
    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[0]
        assert ingest._text_panel({"bbox": box}, blocks, page)
        # Without the page (or with other drawings in it) the old rule holds:
        # the box carries only a minority of the page's prose.
        assert not ingest._text_panel({"bbox": box}, blocks)
        assert not ingest._bare_box(page, [40, 0, 380, 595])  # a box bigger than the drawing
        page.close()
    finally:
        pdf.close()


def test_chart_frame_with_a_sentence_keeps_its_picture():
    bars = b"".join(b"0.3 g %d 300 12 %d re f\n" % (80 + 30 * n, 20 + 15 * n) for n in range(5))
    content = (b"0.9 g 48 280 324 150 re f\n" + bars
               + _text(b"F1", 11, 60, 410, "Sales rose every year after the market moved to the square."))
    data = _pdf(content)
    blocks = _blocks(data) + [{"type": "paragraph", "bbox": [48, 0, 372, 60],
                               "text": "Body text outside the chart " * 20}]
    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[0]
        assert not ingest._text_panel({"bbox": [47, 164, 373, 316]}, blocks, page)
        page.close()
    finally:
        pdf.close()
