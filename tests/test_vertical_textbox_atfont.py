"""A Word/LibreOffice vertical text box set in an @-font beside English prose.

Such a box is exported glyph by glyph: every CJK character upright with its
own text matrix one em below the last, two-digit numbers (tate-chu-yoko)
upright side by side in one em cell, and Latin words turned on their side.
A GDI printer driver turns the CJK too and keeps only the numbers upright.
Grouped by page baselines, each row of the box became a line of one glyph per
column spliced into the English lines beside it, the turned words became
stray paragraphs, the numbers were glued into the English text, and the
plain frame round the box was reprinted as an "illustration".
"""
from __future__ import annotations

import io

import pdfplumber
import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.document import _column_glyphs, extract_oriented_layout

HEADING = "Numbers and Names in Vertical Text"
BODY = ["Japanese can be written in horizontal lines or in vertical columns.",
        "Newspapers and novels still prefer columns, which are read from the",
        "top of the page downwards, beginning with the column on the far",
        "right and moving to the left. Numbers of two digits are set upright",
        "inside one character cell, while Latin words are turned on their side."]
# Columns right to left: ("cjk", upright), ("tcy", upright digits), ("lat", sideways).
BOX = [[("cjk", "東京タワーは昭和"), ("tcy", "33"), ("cjk", "年に完成した。")],
       [("cjk", "正式名称は「"), ("lat", "Tokyo Tower"), ("cjk", "」ではなく")],
       [("cjk", "日本電波塔で、高さは"), ("lat", "333"), ("cjk", "メートル。")],
       [("cjk", "開業は"), ("tcy", "12"), ("cjk", "月"), ("tcy", "23"), ("cjk", "日である。")]]
READING = "東京タワーは昭和33年に完成した。正式名称は「TokyoTower」ではなく日本電波塔で、高さは333メートル。開業は12月23日である。"
FRAME = (452, 370, 98, 335)  # x, y, width, height in PDF user space
HELVETICA_DIGIT = .556


def _pdf(content: bytes, chars: str) -> bytes:
    cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
            "/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
            "1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
            f"{len(chars)} beginbfchar\n"
            + "".join(f"<{n + 1:04X}> <{ord(ch):04X}>\n" for n, ch in enumerate(chars))
            + "endbfchar endcmap CMapName currentdict /CMap defineresource pop end end").encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 3 0 R /F2 6 0 R /F3 10 0 R >> >> >>",
               b"<< /Type /Font /Subtype /Type0 /BaseFont /@MS-Mincho /Encoding /Identity-H "
               b"/DescendantFonts [7 0 R] /ToUnicode 9 0 R >>",
               b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /@MS-Mincho /CIDToGIDMap /Identity "
               b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
               b"/FontDescriptor 8 0 R /DW 1000 >>",
               b"<< /Type /FontDescriptor /FontName /@MS-Mincho /Flags 4 /FontBBox [0 -141 1000 880] "
               b"/ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 880 /StemV 80 >>",
               b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _page(mode: str, *, frame: bool = True, extra: bytes = b"") -> bytes:
    chars: list[str] = []

    def cjk(text: str) -> bytes:
        codes = []
        for ch in text:
            if ch not in chars:
                chars.append(ch)
            codes.append(f"{chars.index(ch) + 1:04X}")
        return b"<%s>" % "".join(codes).encode("ascii")

    def run(matrix, font: bytes, size: float, shown: bytes, scale: int = 100) -> bytes:
        return (b"BT /%s %.1f Tf %d Tz %.2f %.2f %.2f %.2f %.2f %.2f Tm %s Tj ET\n"
                % ((font, size, scale) + tuple(matrix) + (shown,)))

    ops = [b"BT /F3 16 Tf 1 0 0 1 72 700 Tm (%s) Tj ET\n" % HEADING.encode("ascii")]
    ops += [b"BT /F1 11 Tf 1 0 0 1 72 %.1f Tm (%s) Tj ET\n" % (668 - 14.5 * n, line.encode("ascii"))
            for n, line in enumerate(BODY)]
    if frame:
        ops.append(b"0.75 w %d %d %d %d re S\n" % FRAME)
    size, pitch = 13.0, 23.0
    for n, column in enumerate(BOX):
        xc, y = 536 - n * pitch, 690.0
        for kind, token in column:
            if kind == "cjk" and mode == "gdi":
                # One sideways run: the @-font's turned outlines stand upright.
                ops.append(run((0, -1, 1, 0, xc - size * .35, y), b"F2", size, cjk(token)))
                y -= size * len(token)
            elif kind == "cjk":
                for ch in token:
                    ops.append(run((1, 0, 0, 1, xc - size / 2, y - size * .88), b"F2", size, cjk(ch)))
                    y -= size
            elif kind == "tcy":
                width = HELVETICA_DIGIT * size * len(token)
                scale = min(100, round(100 * size / width))
                ops.append(run((1, 0, 0, 1, xc - width * scale / 200, y - size * .88), b"F1", size,
                               b"(%s)" % token.encode("ascii"), scale))
                y -= size
            else:  # turned a quarter clockwise, read top to bottom
                ops.append(run((0, -1, 1, 0, xc - size * .35, y - size * .1), b"F1", size,
                               b"(%s)" % token.encode("ascii")))
                y -= len(token) * size * .6 + size * .2
    return _pdf(b"".join(ops) + extra, "".join(chars))


def _layout(data: bytes) -> dict:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0]
        return extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)


def test_vertical_box_reads_in_columns_beside_intact_english():
    for mode in ("word", "gdi"):
        blocks = _layout(_page(mode))["blocks"]
        assert [(b["type"], b["text"]) for b in blocks[:2]] == [("heading", HEADING),
                                                                ("paragraph", " ".join(BODY))], mode
        assert len(blocks) == 3, (mode, [b["text"] for b in blocks])
        box = blocks[2]
        # Right to left, top to bottom, with the turned words and the upright
        # numbers read in their place.
        assert box["type"] == "paragraph" and box.get("vertical"), mode
        assert box["text"].replace(" ", "") == READING, (mode, box["text"])
        assert "Tokyo Tower" in box["text"], mode
        x0, top, x1, bottom = box["bbox"]
        assert 452 <= x0 < x1 <= 550 and 792 - 705 <= top < bottom <= 792 - 370, (mode, box["bbox"])


def test_frame_round_a_vertical_box_is_no_illustration():
    data = _page("word")
    blocks = _layout(data)["blocks"]
    x, y, w, h = FRAME
    frame = [x - .5, 792 - y - h - .5, x + w + .5, 792 - y + .5]
    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[0]
        assert ingest._text_panel({"bbox": frame}, blocks, page)
        # A frame round ordinary short text keeps the old rule.
        other = [{"type": "paragraph", "bbox": [460, 100, 540, 140], "text": "Notes"}]
        assert not ingest._text_panel({"bbox": frame}, other, page)
        page.close()
    finally:
        pdf.close()


def test_horizontal_cjk_and_kanji_tables_are_not_columns():
    chars: list[dict] = []

    def glyph(text, x0, top, size=12.0):
        chars.append({"text": text, "x0": x0, "x1": x0 + size, "top": top, "bottom": top + size,
                      "size": size, "adv": size, "matrix": (1, 0, 0, 1, x0, 0), "fontname": "F"})

    # Horizontal Japanese lines set solid with 1.5 em leading.
    for row, line in enumerate(["日本語の文章です", "縦書きではない", "横書きの段落"]):
        for n, ch in enumerate(line):
            glyph(ch, 72 + 12 * n, 100 + 18 * row)
    # A table of single kanji, drawn row by row, rows 1.3 em apart.
    for row, cells in enumerate([("月", "火"), ("水", "木"), ("金", "土")]):
        for n, ch in enumerate(cells):
            glyph(ch, 300 + 40 * n, 300 + 16 * row)
    assert _column_glyphs(chars) == ([], set())
