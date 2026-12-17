"""Glyph-id text layers of symbol TrueType fonts read through the font's cmap.

xdvipdfmx and some print drivers embed a TrueType font whose only cmap is a
Windows symbol (3,0) table (codes U+F020-U+F0FF) as an Identity-H CID font,
with an "identity" /ToUnicode (each glyph id maps to the same number) or no
/ToUnicode at all. Every extractor then reads glyph ids as characters:
"7KH WLGH" for "The tide", C0 controls for digits and NKo letters for curly
quotes. That text was translated and reported as success. A viewer finds
the glyphs through the embedded cmap, and so must the reader.
"""
from __future__ import annotations

import struct

import pytest

from booktr.engine import ingest
from booktr.engine.codepoints import readable_glyphs
from booktr.engine.fontsubst import _font_cmap, open_layout_pdf
from booktr.engine.segment import build_book

PROSE = [
    "The tide had gone out before dawn, leaving the marsh a maze of silver",
    "channels. In the winter of 1963 the creeks froze solid and his grandfather",
    "walked across the ice to feed the geese. \u201cYou will never finish it,\u201d his",
    "sister had told him \u2014 nobody finishes a ledger like that. At the caf\u00e9 by",
    "the harbour the owner had already lit the stove and poured him a mug of",
    "tea without asking, nodding at the ledger under his arm as if expected.",
]
SIZE = 11.0
BYTES = sorted({b for line in PROSE for b in line.encode("cp1252")} | {0x20})
# Glyph ids of a renumbered subset: ASCII shifted down by 29 (so digits and
# punctuation fall on C0 controls), other characters far above.
GID = {b: b - 29 if b < 0x7F else 2000 + n for n, b in enumerate(BYTES)}


def _symbol_cmap(gids: dict[int, int]) -> bytes:
    """A format 4 (3,0) cmap whose glyph ids come from its glyph id array."""
    ids = [gids.get(code, 0) for code in range(0x20, 0x100)]
    segments = [(0xF020, 0xF0FF), (0xFFFF, 0xFFFF)]
    count = len(segments)
    ends = struct.pack(f">{count}H", *(end for _, end in segments))
    starts = struct.pack(f">{count}H", *(start for start, _ in segments))
    deltas = struct.pack(f">{count}h", 0, 1)
    # The first segment's array starts right after the range offsets.
    ranges = struct.pack(f">{count}H", 2 * count, 0)
    body = (struct.pack(">HHHH", 2 * count, 2, 0, 0) + ends + b"\0\0" + starts + deltas + ranges
            + struct.pack(f">{len(ids)}H", *ids))
    table = struct.pack(">HHH", 4, 6 + len(body), 0) + body
    return struct.pack(">HHHHL", 0, 1, 3, 0, 12) + table


def _font_program(gids: dict[int, int] = GID) -> bytes:
    glyphs = max(gids.values()) + 1
    head = struct.pack(">IIIIHH", 0x00010000, 0x00010000, 0, 0x5F0F3CF5, 0, 1000).ljust(54, b"\0")
    hhea = struct.pack(">I", 0x00010000).ljust(34, b"\0") + struct.pack(">H", 1)
    hmtx = struct.pack(">Hh", 500, 0)
    maxp = struct.pack(">IH", 0x00005000, glyphs)
    tables = sorted({b"cmap": _symbol_cmap(gids), b"head": head, b"hhea": hhea, b"hmtx": hmtx,
                     b"maxp": maxp}.items())
    out = struct.pack(">IHHHH", 0x00010000, len(tables), 64, 2, 16)
    offset = 12 + 16 * len(tables)
    data = b""
    for tag, body in tables:
        out += struct.pack(">4sLLL", tag, 0, offset + len(data), len(body))
        data += body.ljust((len(body) + 3) // 4 * 4, b"\0")
    return out + data


def _identity_to_unicode() -> bytes:
    """Each glyph id maps to the same number, as some drivers write it."""
    return (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            b"/CMapName /Adobe-Identity-UCS def /CMapType 2 def\n"
            b"1 begincodespacerange <0000> <ffff> endcodespacerange\n"
            b"1 beginbfrange\n<0000> <ffff> <0000>\nendbfrange\nendcmap\n"
            b"CMapName currentdict /CMap defineresource pop end end")


def _stream(data: bytes, extra: bytes = b"") -> bytes:
    return b"<< /Length %d %s>>\nstream\n" % (len(data), extra) + data + b"\nendstream"


def _advance(byte: int) -> int:
    return 250 if byte == 0x20 else 300 if chr(byte) in "iljtf.,'" else 500


def _line(text: str, gids: dict[int, int]) -> bytes:
    """xdvipdfmx style: no space glyphs, word gaps are TJ offsets."""
    parts = []
    for n, word in enumerate(text.split(" ")):
        if n:
            parts.append(b"-250")
        parts.append(b"<" + b"".join(b"%04x" % gids[b] for b in word.encode("cp1252")) + b">")
    return b"[" + b" ".join(parts) + b"] TJ"


def _symbol_font_pdf(to_unicode: bool, gids: dict[int, int] = GID) -> bytes:
    content = b"BT /F0 11 Tf 15.5 TL 56 740 Td\n" + b"\nT*\n".join(_line(line, gids) for line in PROSE) + b"\nET"
    widths = b" ".join(b"%d [%d]" % (gids[b], _advance(b)) for b in BYTES)
    font_file = _font_program(gids)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 800] /Contents 4 0 R "
        b"/Resources << /Font << /F0 5 0 R >> >> >>",
        _stream(content),
        b"<< /Type /Font /Subtype /Type0 /BaseFont /QXRKBF+MarshSerifSym /Encoding /Identity-H "
        b"/DescendantFonts [6 0 R]" + (b" /ToUnicode 8 0 R" if to_unicode else b"") + b" >>",
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /QXRKBF+MarshSerifSym "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        b"/FontDescriptor 7 0 R /CIDToGIDMap /Identity /DW 500 /W [" + widths + b"] >>",
        b"<< /Type /FontDescriptor /FontName /QXRKBF+MarshSerifSym /Flags 4 /FontBBox [0 -250 1000 900] "
        b"/ItalicAngle 0 /Ascent 900 /Descent -250 /CapHeight 700 /StemV 80 /FontFile2 9 0 R >>",
        _stream(_identity_to_unicode()),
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


def test_symbol_cmap_glyph_array_is_read():
    """pdfminer's own format 4 reader loses glyphs held in the id array."""
    cmap = _font_cmap(_font_program())
    assert cmap[GID[0x93]] == 0xF093 and cmap[GID[ord("T")]] == 0xF054 and cmap[GID[ord("1")]] == 0xF031


@pytest.mark.parametrize("to_unicode", [True, False])
def test_glyph_id_text_layer_reads_through_embedded_cmap(tmp_path, to_unicode):
    path = tmp_path / "book.pdf"
    path.write_bytes(_symbol_font_pdf(to_unicode))
    with open_layout_pdf(path) as pdf:
        page = pdf.pages[0]
        text = "".join(c["text"] for c in readable_glyphs(page.chars))
        assert pdf.rsrcmgr.glyph_id_fonts == {"QXRKBF+MarshSerifSym"}
    assert text == "".join(PROSE).replace(" ", "")


@pytest.mark.parametrize("to_unicode", [True, False])
def test_glyph_id_book_is_read_natively_not_as_shifted_letters(fake_engine, to_unicode):
    fake_engine.job.source_pdf.write_bytes(_symbol_font_pdf(to_unicode))
    pages = ingest.run(fake_engine)
    book = build_book(pages, "Book")
    body = " ".join(p["text"] for ch in book["chapters"] for p in ch["paragraphs"])
    assert fake_engine.api.call_count("OCR") == 0
    assert body == " ".join(PROSE)
    assert "7KH" not in body and not any("\u07c0" <= ch <= "\u07ff" for ch in body)


def test_font_numbered_by_its_characters_keeps_identity_reading(tmp_path):
    """An identity /ToUnicode is right when the cmap agrees with it."""
    path = tmp_path / "book.pdf"
    path.write_bytes(_symbol_font_pdf(True, {b: b for b in BYTES}))
    with open_layout_pdf(path) as pdf:
        text = "".join(c["text"] for c in pdf.pages[0].chars)
        assert not pdf.rsrcmgr.glyph_id_fonts
    assert text.startswith("Thetidehad")
