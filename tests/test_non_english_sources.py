"""Non-English source books: legacy Cyrillic fonts, TeX accents, Fraktur hyphens.

Fixtures are hand-written A5 PDFs with the standard Times-Roman font in
WinAnsiEncoding:
* Russian text stored as Windows-1251 bytes, as legacy "Times Cyr" fonts do.
  Every extractor reads it as Western mojibake ("Ãëàâà ïåðâàÿ").
* Greek text stored as Windows-1253 bytes (a code page that cannot be safely
  guessed), which must be read from the rendered page instead.
* French typeset TeX-OT1 style: each accent is a separate spacing glyph
  moved back over its letter with TJ kerning.
Each page has a folio 12 mm above the bottom edge, as A5 books print it.
"""
from __future__ import annotations

import io

import pdfplumber

from booktr.engine import ingest
from booktr.engine.document import _join_lines, extract_oriented_layout

W, H = 419.53, 595.28  # A5
RUSSIAN = [
    "Маяк на Чайачьем мысу стоял тёмным уже одиннадцать лет,",
    "когда Маргарита впервые поднялась по его винтовой лестнице.",
    "Ржавчина съела перила, а большая линза лежала под брезентом,",
    "который пахнул солью, дёгтем и долгим забвением.",
]
GREEK = [
    "Ο φάρος στο ακρωτήριο έμενε σκοτεινός έντεκα χρόνια,",
    "όταν η Μαργαρίτα ανέβηκε για πρώτη φορά τη στριφογυριστή",
    "σκάλα του. Η σκουριά είχε φάει τα κάγκελα και ο μεγάλος",
    "φακός κειτόταν κάτω από έναν μουσαμά που μύριζε αλάτι.",
]
# Times-Roman advance widths (1/1000 em) of the letters and accents used.
WIDTHS = {"e": 444, "E": 611, "c": 444, "o": 500, "a": 444}
ACCENTS = {"´": b"\\264", "`": b"`", "ˆ": b"\\210", "¸": b"\\270", "¨": b"\\250"}


def _pdf(pages: list[bytes]) -> bytes:
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages))).encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>"]
    for n, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (W, H, 5 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _escape(raw: bytes) -> bytes:
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _text(x: float, y: float, size: float, raw: bytes) -> bytes:
    return b"BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (size, x, y, _escape(raw))


def _page(lines: list[str], codec: str, folio: int) -> bytes:
    ops = b""
    for n, line in enumerate(lines):
        ops += _text(52, 520 - 14.6 * n, 11, line.encode(codec))
    # Folio bottom at ~0.946 of the page height: inside the A5 bottom margin,
    # above the 5% band that Letter/A4 folios fall into.
    return ops + _text(207, 34, 9, str(folio).encode())


def _tex_word(word: str) -> bytes:
    """A TJ array drawing 'é' as 'e', then '´' moved back over its centre."""
    parts, n = [], 0
    while n < len(word):
        if n + 1 < len(word) and word[n + 1] in ACCENTS:
            letter, accent = word[n], word[n + 1]
            width, back = WIDTHS[letter], (WIDTHS[letter] + 333) / 2
            parts.append(b"(%s) %.1f (%s) %.1f" % (letter.encode(), back, ACCENTS[accent],
                                                   -(width - 333) / 2))
            n += 2
        else:  # "~" is an acute typed beside the letters, not over one
            parts.append(b"(%s)" % _escape(word[n].replace("~", "´").encode("cp1252")))
            n += 1
    return b" ".join(parts)


def _book_text(pages: list[dict]) -> str:
    return "\n".join(block["text"] for page in pages for block in page["blocks"])


def test_legacy_cyrillic_font_is_decoded_and_a5_folios_dropped(fake_engine):
    fake_engine.job.source_pdf.write_bytes(
        _pdf([_page(RUSSIAN[:2], "cp1251", 1), _page(RUSSIAN[2:], "cp1251", 2)]))

    pages = ingest.run(fake_engine)

    text = _book_text(pages)
    assert fake_engine.api.call_count("OCR") == 0
    assert " ".join(RUSSIAN[:2]) in text and " ".join(RUSSIAN[2:]) in text, text
    assert "Ì" not in text and "à" not in text, text
    assert not [b for page in pages for b in page["blocks"] if b["text"].strip() in {"1", "2"}]


def test_undecodable_legacy_font_is_read_from_the_rendered_page(fake_engine):
    fake_engine.job.source_pdf.write_bytes(
        _pdf([_page(GREEK[:2], "cp1253", 1), _page(GREEK[2:], "cp1253", 2)]))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 2
    text = _book_text(pages)
    assert "ï" not in text and "á" not in text, text  # no Windows-1253 mojibake


def test_western_accented_prose_is_never_recoded():
    lines = ["Éléonore Dvořák, née à Göteborg, déjà âgée, préféra",
             "l'été à Zürich où l'on mange crème brûlée et smørrebrød."]
    data = _pdf([b"".join(_text(52, 520 - 14.6 * n, 11, line.encode("cp1252", "replace"))
                          for n, line in enumerate(lines))])
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    assert "Éléonore" in layout["text"] and "smørrebrød" in layout["text"], layout["text"]


def test_tex_spacing_accents_compose_with_their_letters():
    words = [["E´tude", "de", "Franc¸ois", "et", "son", "ro^le"],
             ["a`", "Lyon,", "l'e´pouse", "Noe¨l", "don~t", "change"]]
    words = [[w.replace("^", "ˆ") for w in line] for line in words]
    ops = b""
    for n, line in enumerate(words):
        ops += b"BT /F1 11 Tf 1 0 0 1 52 %.2f Tm [%s] TJ ET\n" % (
            520 - 14.6 * n, b" ( ) ".join(_tex_word(w) for w in line))
    with pdfplumber.open(io.BytesIO(_pdf([ops]))) as pdf:
        page = pdf.pages[0]
        layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, 1)
    assert layout["text"] == ("Étude de François et son rôle à Lyon, l'épouse Noël don´t change"), layout["text"]


def test_fraktur_and_unicode_hyphens_rejoin_broken_words():
    assert _join_lines(["die gleichmä\u2e17", "ßige Schritte"]) == "die gleichmäßige Schritte"
    assert _join_lines(["alte Geſchi\u2010", "chten"]) == "alte Geſchichten"
    assert _join_lines(["Hans\u2e17", "Peter"]) == "Hans\u2e17 Peter"
