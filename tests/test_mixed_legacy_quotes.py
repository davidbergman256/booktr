"""English prose with short Russian/Greek quotations in legacy 8-bit fonts.

Fixtures are hand-written A5 PDFs. Body text is Times-Roman; the quotations
use non-embedded fonts whose text layers read as Western mojibake:
* "TimesNewRomanCyr": Cyrillic at Windows-1251 positions ("Íåò" = "Нет"),
  including a page set entirely in that face (English ASCII + Russian);
* "TimesNewRomanGreek-Italic": Greek at Windows-1253 positions;
* Word's "Symbol": Greek at U+F020-U+F0FF (Adobe Symbol encoding).
A few quoted words never make a page look garbled, so they must be decoded
per word (or the page read by OCR), never printed as mojibake or bullets.
"""
from __future__ import annotations

import io

import pdfplumber

from booktr.engine import ingest
from booktr.engine.document import extract_oriented_layout

W, H = 419.53, 595.28  # A5
_SYMBOL_LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_SYMBOL_GREEK = "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖαβχδεφγηιϕκλμνοπθρστυϖωξψζ"
_TO_SYMBOL = dict(zip(_SYMBOL_GREEK, _SYMBOL_LATIN))
FONTS = {"F1": "Times-Roman", "F2": "TimesNewRomanCyr", "F3": "TimesNewRomanGreek-Italic",
         "F4": "ABCDEF+Symbol", "F5": "TimesNewRomanCyr-Italic", "F6": "Times-Italic"}
CODECS = {"F1": "cp1252", "F2": "cp1251", "F3": "cp1253", "F5": "cp1251", "F6": "cp1253"}


def _font(name: str, tag: str) -> bytes:
    widths = b"[" + b" ".join([b"500"] * 224) + b"]"
    descriptor = (b"<< /Type /FontDescriptor /FontName /%s /Flags %d /FontBBox [0 -200 1000 900] "
                  b"/ItalicAngle 0 /Ascent 900 /Descent -200 /CapHeight 700 /StemV 80 >>"
                  % (name.encode(), 4 if tag == "F4" else 34))
    if tag == "F4":
        return (b"<< /Type /Font /Subtype /TrueType /BaseFont /%s /FirstChar 32 /LastChar 255 "
                b"/Widths %s /FontDescriptor %s /ToUnicode 99 0 R >>" % (name.encode(), widths, descriptor))
    return (b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding "
            b"/FirstChar 32 /LastChar 255 /Widths %s /FontDescriptor %s >>" % (name.encode(), widths, descriptor))


def _pdf(pages: list[bytes]) -> bytes:
    """Objects: 1 catalog, 2 pages, 3.. fonts, then page/content pairs; 99 is the CMap."""
    tags = list(FONTS)
    first_page = 3 + len(tags)
    kids = " ".join(f"{first_page + 2 * n} 0 R" for n in range(len(pages))).encode()
    fonts = b" ".join(b"/%s %d 0 R" % (tag.encode(), 3 + n) for n, tag in enumerate(tags))
    objects = {1: b"<< /Type /Catalog /Pages 2 0 R >>",
               2: b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages))}
    for n, tag in enumerate(tags):
        objects[3 + n] = _font(FONTS[tag], tag)
    for n, content in enumerate(pages):
        objects[first_page + 2 * n] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
            b"/Resources << /Font << %s >> >> >>" % (W, H, first_page + 2 * n + 1, fonts))
        objects[first_page + 2 * n + 1] = b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"
    cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /SymbolPUA def "
            b"1 begincodespacerange <00> <FF> endcodespacerange "
            b"1 beginbfrange <20> <FF> <F020> endbfrange endcmap "
            b"CMapName currentdict /CMap defineresource pop end end")
    objects[99] = b"<< /Length %d >>\nstream\n" % len(cmap) + cmap + b"\nendstream"
    out, offsets = bytearray(b"%PDF-1.4\n"), {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 100\n0000000000 65535 f \n"
    out += b"".join(b"%010d 00000 n \n" % offsets[n] if n in offsets else b"0000000000 65535 f \n"
                    for n in range(1, 100))
    out += b"trailer\n<< /Size 100 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def _encode(tag: str, text: str) -> bytes:
    if tag == "F4":
        return "".join(_TO_SYMBOL.get(ch, ch) for ch in text).encode("latin-1")
    return text.encode(CODECS[tag])


def _escape(raw: bytes) -> bytes:
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _page(lines: list[list[tuple[str, str]]], folio: int) -> bytes:
    """Each line is one text object of (font tag, text) runs, as Word writes it."""
    ops = b""
    for n, runs in enumerate(lines):
        ops += b"BT 1 0 0 1 52 %.2f Tm " % (520 - 14.6 * n)
        for tag, text in runs:
            ops += b"/%s 10.5 Tf (%s) Tj " % (tag.encode(), _escape(_encode(tag, text)))
        ops += b"ET\n"
    return ops + b"BT /F1 9 Tf 1 0 0 1 207 34 Tm (%d) Tj ET\n" % folio


QUOTES_PAGE = [
    [("F1", "The Greeks were no easier. Above the temple stood the command «"),
     ("F3", "Γνώθι σεαυτόν"), ("F1", "»,")],
    [("F1", "which my teacher translated as a warning rather than an invitation.")],
    [("F1", "The Gospel of John opens with «"), ("F4", "Εν αρχη ην ο λογος"), ("F1", "», and")],
    [("F1", "Bulgakov answered all of them with «"), ("F5", "Рукописи не горят"), ("F1", "».")],
    [("F1", "Nobody in our seminar ever managed to improve on any of these lines.")],
]
CYR_PAGE = [
    [("F2", "In the winter of 1993 I worked in a small office on Arbat Street,")],
    [("F2", "where the sign on the door said «Бюро переводов», and every")],
    [("F2", "visitor who asked for help was told «так не говорят» by Natasha.")],
    [("F2", "When I asked whether I could keep the dictionary, she smiled")],
    [("F2", "and said «"), ("F5", "Нет"), ("F2", "», which needs no translation at all.")],
]


def _book_text(pages: list[dict]) -> str:
    return "\n".join(block["text"] for page in pages for block in page["blocks"])


def test_legacy_quotations_inside_english_prose_are_decoded(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf([_page(QUOTES_PAGE, 1), _page(CYR_PAGE, 2)]))

    pages = ingest.run(fake_engine)

    text = " ".join(_book_text(pages).split())
    assert fake_engine.api.call_count("OCR") == 0
    for quote in ["Γνώθι σεαυτόν", "Εν αρχη ην ο λογος", "Рукописи не горят", "Бюро переводов",
                  "так не говорят", "«Нет»"]:
        assert quote in text, (quote, text)
    for english in ["The Greeks were no easier", "In the winter of 1993 I worked", "Arbat Street",
                    "which needs no translation at all"]:
        assert english in text, (english, text)
    assert not set(text) & set("ÃíþÜÝïßÁÍåò■□●\uf06e\uf06c"), text


def test_unnamed_font_greek_quotation_goes_to_ocr_not_mojibake(fake_engine):
    page = [[("F1", "Above the temple at Delphi stood the famous old command «"),
             ("F6", "Γνώθι σεαυτόν"), ("F1", "»,")]] + [
        [("F1", "and the students of every later century kept repeating it to us.")]] * 4
    fake_engine.job.source_pdf.write_bytes(_pdf([_page(page, 1), _page(CYR_PAGE[:1] + CYR_PAGE[3:4] * 3, 2)]))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 1  # the Greek code page of Times-Italic is unknown
    assert not set(_book_text(pages)) & set("Ãíþèéóåáõôüí"), _book_text(pages)


def test_western_accents_and_isolated_symbol_bullets_are_kept():
    lines = [[("F1", "Ça et là, déjà âgée, née à Göteborg, préféra l'été à Zürich.")],
             [("F4", "·"), ("F1", " first item of a list in Word")],
             [("F4", "·"), ("F1", " second item of a list in Word")]]
    with pdfplumber.open(io.BytesIO(_pdf([_page(lines, 1)]))) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    assert "Ça et là, déjà âgée, née à Göteborg" in layout["text"], layout["text"]
    assert "•" in layout["text"] and not set(layout["text"]) & set("ЧчаЖ"), layout["text"]
