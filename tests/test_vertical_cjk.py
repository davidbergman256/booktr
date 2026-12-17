"""Vertical (tategaki) Japanese set with an Identity-V font inside an English book.

Its glyphs keep an upright text matrix, so grouping them by page baselines
cut every column block into rows of one glyph per column: each row became a
"heading" and English lines beside the block were interleaved with kana.
"""
from __future__ import annotations

import io

import pdfplumber

from booktr.engine.document import _join_lines, extract_oriented_layout

HEADING = "The Cicada at Yamadera"
SIDE = ["Late in the summer the travellers climbed the long",
        "stone stairway of the mountain temple at Yamadera.",
        "The heat was heavy and the cedars were full of",
        "cicadas, yet the poet recorded perfect stillness."]
BELOW = ["Two features of this passage deserve comment. First, the repetition of the word",
         "for journey turns a statement about time into a statement about a way of living."]
# Columns right to left; (base, ruby printed to the right of it).
POEM = [[("閑", "しずか"), ("さや", None)], [("岩", "いわ"), ("にしみ入る", None)],
        [("蝉", "せみ"), ("の", None), ("声", "こえ")]]
PASSAGE = [[("月日", "つきひ"), ("は百代の過客にして、", None)], [("行", "ゆき"), ("かふ年も又旅人也。", None)]]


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
               b"/Resources << /Font << /F1 3 0 R /F2 6 0 R >> >> >>",
               b"<< /Type /Font /Subtype /Type0 /BaseFont /MSGothic /Encoding /Identity-V "
               b"/DescendantFonts [7 0 R] /ToUnicode 9 0 R >>",
               b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /MSGothic /CIDToGIDMap /Identity "
               b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
               b"/FontDescriptor 8 0 R /DW 1000 /DW2 [880 -1000] >>",
               b"<< /Type /FontDescriptor /FontName /MSGothic /Flags 4 /FontBBox [0 -141 1000 880] "
               b"/ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 880 /StemV 80 >>",
               b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _page() -> bytes:
    chars: list[str] = []

    def column(x: float, y: float, size: float, text: str) -> bytes:
        codes = []
        for ch in text:
            if ch not in chars:
                chars.append(ch)
            codes.append(f"{chars.index(ch) + 1:04X}")
        return b"BT /F2 %.1f Tf 1 0 0 1 %.2f %.2f Tm <%s> Tj ET\n" % (size, x, y, "".join(codes).encode("ascii"))

    def block(right: float, top: float, columns, size: float, pitch: float) -> list[bytes]:
        ops = []
        for n, segments in enumerate(columns):
            x, y = right - n * pitch, top
            ops.append(column(x, y, size, "".join(base for base, _ in segments)))
            for base, reading in segments:
                if reading:  # furigana, centred beside its base characters
                    rsize = size / 2
                    span = len(base) * size
                    ops.append(column(x + size * .5 + rsize * .55, y - (span - len(reading) * rsize) / 2,
                                      rsize, reading))
                y -= len(base) * size
        return ops

    ops = [b"BT /F1 16 Tf 1 0 0 1 72 700 Tm (%s) Tj ET\n" % HEADING.encode("ascii")]
    ops += [b"BT /F1 11 Tf 1 0 0 1 72 %d Tm (%s) Tj ET\n" % (672 - 14 * n, line.encode("ascii"))
            for n, line in enumerate(SIDE)]
    ops += block(520, 700, POEM, 16, 34)  # 16 pt sidebar right of the 11 pt English column
    ops += block(330, 560, PASSAGE, 14, 30)  # set between two English paragraphs
    ops += [b"BT /F1 11 Tf 1 0 0 1 72 %d Tm (%s) Tj ET\n" % (250 - 14 * n, line.encode("ascii"))
            for n, line in enumerate(BELOW)]
    return _pdf(b"".join(ops), "".join(chars))


def test_vertical_cjk_reads_in_columns_beside_intact_english():
    with pdfplumber.open(io.BytesIO(_page())) as pdf:
        page = pdf.pages[0]
        chars = page.chars
        assert any(c["text"] == "閑" and c["adv"] < 0 for c in chars)  # pdfminer's vertical advance
        layout = extract_oriented_layout(chars, page.lines, page.width, page.height, 1)
    blocks = [(block["type"], block["text"]) for block in layout["blocks"]]
    assert blocks == [
        ("heading", HEADING),
        ("paragraph", " ".join(SIDE)),
        ("paragraph", "閑さや岩にしみ入る蝉の声"),  # right to left, ruby dropped
        ("paragraph", "月日は百代の過客にして、行かふ年も又旅人也。"),
        ("paragraph", " ".join(BELOW)),
    ]
    for block in layout["blocks"]:  # boxes stay in page coordinates
        x0, top, x1, bottom = block["bbox"]
        assert 0 <= x0 < x1 <= 612 and 0 <= top < bottom <= 792
    poem = layout["blocks"][2]["bbox"]
    assert 440 < poem[0] < poem[2] < 545 and 85 < poem[1] < poem[3] < 300


def test_wrapped_cjk_lines_join_without_spaces():
    assert _join_lines(["月日は百代の過客にして、", "行かふ年も又旅人也。"]) == "月日は百代の過客にして、行かふ年も又旅人也。"
    assert _join_lines(["the journal 奥の細道", "is short"]) == "the journal 奥の細道 is short"
