"""Text layers that print fine but are not readable Unicode (Word exports).

The hand-written fixture uses standard Type1 fonts whose /ToUnicode maps
codes the way Word and old fonts do:
* a "symbol-flagged" heading font maps every code to U+F020-U+F07E (code +
  0xF000), so "Chapter" extracts as private-use characters;
* a body font maps its curly quotes and en dash to C1 controls
  U+0093/U+0094/U+0096 (Windows-1252 bytes taken as Unicode), a blank
  no-break-space glyph to NUL and its bullet to the Word Symbol code U+F0B7.
All of it must reach the translator as the printed text; Typst must never
receive private-use or control characters (it prints hex boxes).
"""
from __future__ import annotations

import io
import re

import pdfplumber
import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.codepoints import readable_glyphs
from booktr.engine.document import extract_layout, extract_oriented_layout, undecodable_share
from booktr.engine.typeset import escape_typst

BODY = ["It was a Tuesday in February when the router finally gave up for good,",
        "and for the first time in years the four of us sat in the same room",
        "without a single glowing rectangle between us all evening long."]
UNREADABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufeff\ue000-\uf8ff]")


def _cmap(rows: list[bytes]) -> bytes:
    body = b"%d beginbfchar\n" % len(rows) + b"\n".join(rows) + b"\nendbfchar\n"
    return (b"/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            b"/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            b"1 begincodespacerange\n<00> <FF>\nendcodespacerange\n" + body
            + b"endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n")


def _stream(data: bytes) -> bytes:
    return b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def _descriptor(name: bytes, flags: int) -> bytes:
    return (b"<< /Type /FontDescriptor /FontName /%s /Flags %d /FontBBox [0 -200 1000 900] "
            b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>" % (name, flags))


def _pdf(content: bytes) -> bytes:
    # Symbol-flagged face: ToUnicode echoes the codes at U+F020-U+F07E.
    symbol = _cmap([b"<%02X> <F0%02X>" % (code, code) for code in range(0x20, 0x7f)])
    # Old body face: cp1252 quotes/dash as C1, a blank glyph as NUL, a bullet as U+F0B7.
    legacy = _cmap([b"<%02X> <%04X>" % (code, code) for code in range(0x20, 0x7f)]
                   + [b"<93> <0093>", b"<94> <0094>", b"<96> <0096>", b"<A0> <0000>", b"<95> <F0B7>"])
    # Explicit advances, as embedded Word fonts carry; blanks are narrow.
    widths = b"/FirstChar 32 /LastChar 255 /Widths [%s]" % b" ".join(
        b"250" if code in (0x20, 0xA0) else b"500" for code in range(32, 256))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 432 648] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> >>",
               _stream(content),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /DecoHeading /Encoding /WinAnsiEncoding "
               b"/ToUnicode 8 0 R /FontDescriptor 10 0 R %s >>" % widths,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /OldBody /Encoding /WinAnsiEncoding "
               b"/ToUnicode 9 0 R /FontDescriptor 11 0 R %s >>" % widths,
               _stream(symbol), _stream(legacy), _descriptor(b"DecoHeading", 4),
               _descriptor(b"OldBody", 32)]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(font: bytes, size: float, x: float, y: float, raw: bytes) -> bytes:
    raw = raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
    return b"BT /%s %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (font, size, x, y, raw)


def _page() -> bytes:
    ops = [_text(b"F2", 17, 54, 560, b"Chapter 1. The Night the Wi-Fi Died")]
    for n, line in enumerate(BODY):
        ops.append(_text(b"F1", 11, 54, 520 - 15 * n, line.encode("cp1252")))
    ops.append(_text(b"F3", 11, 54, 460, "\u201cI miss knowing,\u201d Emma said \u2013 our rules\u00a0sheet "
                                         "came back.".encode("cp1252")))
    ops.append(_text(b"F3", 11, 54, 430, "\u2022 No phones at the dinner table.".encode("cp1252")))
    return _pdf(b"".join(ops))


def test_symbol_font_controls_and_word_bullets_read_as_printed():
    with pdfplumber.open(io.BytesIO(_page())) as pdf:
        page = pdf.pages[0]
        raw = "".join(c["text"] for c in page.chars)
        assert "\uf043" in raw and "\x93" in raw and "\x00" in raw and "\uf0b7" in raw  # fixture sanity
        # Readable after repair: the page is not routed to OCR as garbage.
        assert undecodable_share(page.chars) < ingest.UNDECODABLE_SHARE
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    text = layout["text"]
    assert "## Chapter 1. The Night the Wi-Fi Died" in text
    assert "\u201cI miss knowing,\u201d Emma said \u2013 our rules sheet came back." in text
    assert "\u2022 No phones at the dinner table." in text
    assert not UNREADABLE.search(text), text


def test_pdfium_fast_path_leaves_symbol_and_control_text_to_the_glyph_reader():
    document = pdfium.PdfDocument(_page())
    try:
        page = document[0]
        textpage = page.get_textpage()
        text = textpage.get_text_bounded()
        textpage.close()
        assert "\uf043" in text or "\x93" in text
        assert ingest._simple_text(page, text, 432, 648, 1, set()) is None
        page.close()
    finally:
        document.close()


def _glyph(text, x0, x1, top, size=11.0, font="Body"):
    return {"text": text, "x0": x0, "x1": x1, "top": top, "bottom": top + size, "size": size,
            "fontname": font, "upright": True}


def test_emoji_zwj_sequence_keeps_content_order():
    family = "\U0001F468\u200d\U0001F469\u200d\U0001F467"
    chars = [_glyph(c, 54 + 6 * n, 59 + 6 * n, 100) for n, c in enumerate("The ")]
    x = 78.0
    for ch in family:
        if ch == "\u200d":  # zero advance, another font with a lower top
            chars.append(_glyph(ch, x, x, 100.8))
        else:
            chars.append(_glyph(ch, x, x + 11, 100, font="Emoji"))
            x += 11
    chars += [_glyph(c, 92 + x - 78 + 6 * n, 97 + x - 78 + 6 * n, 100) for n, c in enumerate("dog")]
    layout = extract_layout(chars, 432, 648, 1)
    assert family in layout["text"]


def test_picture_fonts_and_unknown_private_use_never_become_letters():
    # Wingdings squares (U+F06E = "n") stand alone: they are bullets, not text.
    chars = [_glyph("\uf06e", 54, 60, 100, font="Wingdings-Regular"),
             _glyph("\uf06e", 54, 60, 120, font="Wingdings-Regular"),
             _glyph("\uf06e", 54, 60, 140, font="Wingdings-Regular"),
             _glyph("\uf06e", 54, 60, 160, font="Wingdings-Regular"),
             _glyph("\ue001", 70, 76, 100, font="Icons"),
             _glyph("\ufeff", 76, 76, 100), _glyph("\ud835", 80, 84, 100)]
    assert [c["text"] for c in readable_glyphs(chars)] == ["\u25a0"] * 4
    # A page printed mostly in unmapped private-use glyphs is read by OCR.
    icons = [_glyph(chr(0xE000 + n), 54 + 6 * n, 60 + 6 * n, 100, font="Icons") for n in range(20)]
    assert undecodable_share(icons) >= ingest.UNDECODABLE_SHARE


def test_typst_never_receives_unprintable_characters():
    assert escape_typst("a\x00b\x93c\uf0b7d\ufeffe#") == "abcde\\#"
