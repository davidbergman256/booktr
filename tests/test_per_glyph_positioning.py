"""Print-to-PDF text: every glyph placed by its own text matrix, no space glyphs.

Word spaces exist only as gaps between glyph positions. Two traps follow:
a CIDFont without /W (every glyph 1 em wide by default, though viewers draw
the embedded glyphs at their own positions) and synthetic italic (a sheared
per-glyph matrix, whose slanted box is a quarter em wider than the glyph).
Either closed every word gap and dropped the second of "ll"/"tt" as a
fake-bold overprint. Justified block quotes inset from both margins must also
read as paragraphs, not one paragraph per line.
"""
from __future__ import annotations

import io
import struct

import pdfplumber

from booktr.engine.document import extract_layout, extract_oriented_layout
from booktr.engine.visibility import reader_page

UPRIGHT = "Still the hills keep the small grass green,"
ITALIC = "and the old wall holds what the fallen apples will not."
LAST = "Tell the little ones the speckled hen follows me."
GLYPHS = sorted(set(UPRIGHT + ITALIC + LAST) - {" "})
NARROW, WIDE = set("iljtf.,'"), set("mwMW")
SIZE = 11.0


def _advance(ch: str) -> int:
    return 260 if ch in NARROW else 820 if ch in WIDE else 640 if ch.isupper() else 520


def _font_program() -> bytes:
    """A TrueType program reduced to the tables that hold glyph metrics."""
    widths = [500] + [_advance(ch) for ch in GLYPHS]
    head = struct.pack(">IIIIHH", 0x00010000, 0x00010000, 0, 0x5F0F3CF5, 0, 1000).ljust(54, b"\0")
    hhea = struct.pack(">I", 0x00010000).ljust(34, b"\0") + struct.pack(">H", len(widths))
    hmtx = b"".join(struct.pack(">Hh", w, 0) for w in widths)
    tables = sorted({b"head": head, b"hhea": hhea, b"hmtx": hmtx}.items())
    out = struct.pack(">IHHHH", 0x00010000, len(tables), 32, 1, 16)
    offset = 12 + 16 * len(tables)
    data = b""
    for tag, body in tables:
        out += struct.pack(">4sLLL", tag, 0, offset + len(data), len(body))
        data += body.ljust((len(body) + 3) // 4 * 4, b"\0")
    return out + data


def _to_unicode() -> bytes:
    pairs = b"".join(b"<%04x> <%04x>\n" % (gid, ord(ch)) for gid, ch in enumerate(GLYPHS, start=1))
    return (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            b"/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
            b"1 begincodespacerange <0000> <ffff> endcodespacerange\n"
            b"%d beginbfchar\n" % len(GLYPHS) + pairs + b"endbfchar\nendcmap\n"
            b"CMapName currentdict /CMap defineresource pop end end")


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d %s>>\nstream\n" % (len(data), extra) + data + b"\nendstream"


def _line(text: str, x: float, y: float, shear: float) -> bytes:
    ops = []
    for word in text.split():
        for ch in word:
            ops.append(b"1 0 %.2f 1 %.2f %.2f Tm <%04x> Tj" % (shear, x, y, GLYPHS.index(ch) + 1))
            x += _advance(ch) / 1000 * SIZE
        x += .25 * SIZE
    return b"\n".join(ops) + b"\n"


def _widthless_pdf() -> bytes:
    content = (b"BT /F0 11 Tf\n" + _line(UPRIGHT, 72, 700, 0) + _line(ITALIC, 72, 685, .25)
               + _line(LAST, 72, 670, 0) + b"ET")
    font_file = _font_program()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 800] /Contents 4 0 R "
        b"/Resources << /Font << /F0 5 0 R >> >> >>",
        _stream(content),
        # No /W: every glyph defaults to 1000 units.
        b"<< /Type /Font /Subtype /Type0 /BaseFont /Sample-Regular /Encoding /Identity-H "
        b"/DescendantFonts [6 0 R] /ToUnicode 8 0 R >>",
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Sample-Regular "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        b"/FontDescriptor 7 0 R >>",
        b"<< /Type /FontDescriptor /FontName /Sample-Regular /Flags 32 /FontBBox [0 -250 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -250 /CapHeight 700 /StemV 80 /FontFile2 9 0 R >>",
        _stream(_to_unicode()),
        _stream(font_file, b"/Length1 %d " % len(font_file)),
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_widthless_font_and_synthetic_italic_keep_word_gaps_and_doubled_letters():
    with pdfplumber.open(io.BytesIO(_widthless_pdf())) as pdf:
        page = reader_page(pdf.pages[0], None, None)
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    text = " ".join(layout["text"].split())
    for line in (UPRIGHT, ITALIC, LAST):
        assert line in text, text


def _row(text: str, x0: float, x1: float, baseline: float, size: float = 10.5) -> dict:
    return {"text": text, "x0": x0, "x1": x1, "size": size, "top": baseline - .8 * size,
            "bottom": baseline + .2 * size}


def _intro() -> list[dict]:
    """An ordinary justified paragraph: the page's own text margins."""
    lines = ["The farm sat at the bottom of a valley so narrow that the morning sun",
             "did not reach the kitchen until well after breakfast, and the cold",
             "stayed in the stones of the yard until noon on every day of the year",
             "we spent there, so that nobody went out before the second bell, and",
             "nobody minded, because the bell was rung by whoever woke first and",
             "that was never the same person twice, which made the mornings long",
             "and the afternoons short, and the evenings longest of all in the end",
             "for everyone."]
    return [_row(text, 54, 365.5 if n < 7 else 120, 10 + 14 * n) for n, text in enumerate(lines)]


INTRO = ("The farm sat at the bottom of a valley so narrow that the morning sun did not reach the "
         "kitchen until well after breakfast, and the cold stayed in the stones of the yard until noon "
         "on every day of the year we spent there, so that nobody went out before the second bell, and "
         "nobody minded, because the bell was rung by whoever woke first and that was never the same "
         "person twice, which made the mornings long and the afternoons short, and the evenings longest "
         "of all in the end for everyone.")


def test_justified_inset_block_quote_paragraphs_are_not_split_per_line():
    rows = _intro() + [
            _row("Inside, wrapped in oilcloth, was a bundle of letters. The top one", 68, 365.5, 180),
            _row("began:", 54, 82.5, 194),
            _row("My dear Annie, the apples are in and the cellar smells of", 86.7, 348.2, 210),
            _row("them already. Father says the bridge will not last another", 72.7, 348.2, 224),
            _row("winter, and I believe him, though he has said the same thing", 72.7, 348.2, 238),
            _row("every autumn since I was small.", 72.7, 209.4, 252),
            _row("Tell the little ones that the speckled hen still follows me to", 86.7, 348.2, 268),
            _row("the well. I miss all of you terribly, and I will come down by the", 72.7, 348.2, 282),
            _row("Tuesday coach if the weather holds.", 72.7, 225.3, 296),
            _row("Grandfather read the letters aloud that night by the stove, and", 68, 365.5, 312),
            _row("nobody said a word.", 54, 140, 326)]
    paragraphs = [b["text"] for b in extract_layout(rows, 420, 595, 3)["blocks"]]
    assert paragraphs == [
        INTRO,
        "Inside, wrapped in oilcloth, was a bundle of letters. The top one began:",
        "My dear Annie, the apples are in and the cellar smells of them already. Father says the "
        "bridge will not last another winter, and I believe him, though he has said the same thing "
        "every autumn since I was small.",
        "Tell the little ones that the speckled hen still follows me to the well. I miss all of you "
        "terribly, and I will come down by the Tuesday coach if the weather holds.",
        "Grandfather read the letters aloud that night by the stove, and nobody said a word.",
    ]


def test_indented_one_line_dialogue_paragraphs_stay_separate():
    rows = _intro() + [
            _row("\u201cIs it locked?\u201d she asked.", 68, 190, 178),
            _row("\u201cOf course it is.\u201d", 68, 150, 192),
            _row("\u201cThen where is the key?\u201d", 68, 190, 206),
            _row("\u201cOn the nail, where anyone could see it.\u201d", 68, 260, 220)]
    paragraphs = [b["text"] for b in extract_layout(rows, 420, 595, 3)["blocks"]]
    assert paragraphs[0] == INTRO and len(paragraphs) == 5, paragraphs
