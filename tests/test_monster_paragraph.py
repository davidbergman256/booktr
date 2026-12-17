"""One huge paragraph full of URLs, digests and a giant "word" (corpus 31-monster-paragraph).

A Word document justified one paragraph over many pages and wrapped every
token too long for a line by characters, with no space and no hyphen. The
lines were rejoined with a space (broken links and checksums), the paragraph
was cut into new indented paragraphs at page turns that fell inside a token
or before a capital, and Typst printed the unbreakable runs past the paper
edge, so the publication audit refused the whole, already paid, book.
"""
from __future__ import annotations

import re
from pathlib import Path

import pdfplumber
from pdfminer.fontmetrics import FONT_METRICS

from booktr.engine import ingest
from booktr.engine.document import token_break
from booktr.engine.publication import audit
from booktr.engine.segment import build_book
from booktr.engine.typeset import compile_typ, escape_typst, render_typ

WIDTH, HEIGHT, LEFT, TOP, SIZE, LEADING = 595.0, 842.0, 72.0, 770.0, 11.0, 13.4
MEASURE = WIDTH - 2 * LEFT
INDENT = 36.0
URL = ("https://web.archive.org/web/20211113137300/http://www.harbour-library-catalogue.example.org/"
       "ledger_vol_IV/scans/customs/record.aspx?session=8b8ad379e2ae79f&highlight=522d1e3d436bdbe4"
       "&token=b8ff1501d")
DIGEST = ("fe91ea66d423f4dd3a47357289feb1d8000701d911b2d08b0830935aa108be53"
          "a3580b1510d86eaafab10c3777a2a34241895825ae9a878b7454dda1b020b25a")
MONSTER = "".join(f"{(n * 2654435761) % 4294967296:08x}" for n in range(1, 76))  # 600 hex digits
PATH = r"C:\Users\archive\AppData\Roaming\HarbourCatalogue\exports\00024_manifest_d3f922b7b273b26e.xml"
SENTENCES = [
    "The archivist copied the shipping manifests of 1887 while the radiators knocked like distant hammers.",
    "Her sister in Leeds found the night timetable for the third time that night.",
    "Nobody carried the damp box of letters upstairs, because nothing else would keep her awake.",
    "The rain on the skylight forgave the customs records and the fog pressed its grey face to the glass.",
]


def _prose(n: int) -> str:
    return " ".join(SENTENCES[i % len(SENTENCES)] for i in range(n))


PARAGRAPH = " ".join([
    _prose(9), f"The checksum read {DIGEST} and the address was {URL} for the record.",
    _prose(7), f"The export lay at {PATH} under the stairs.",
    _prose(6), f"The whole fingerprint of the last reel was {MONSTER} and she wrote it down.",
    _prose(30),
])
WIDTHS = FONT_METRICS["Times-Roman"][1]


def _width(text: str) -> float:
    return sum(WIDTHS.get(c, 500) for c in text) * SIZE / 1000


def _lines() -> list[tuple[str, bool]]:
    """Greedy justified lines; a word longer than a line is split by characters."""
    lines, line, room = [], "", MEASURE - INDENT
    for word in PARAGRAPH.split():
        sep = " " if line else ""
        if _width(line + sep + word) <= room:
            line += sep + word
            continue
        if _width(word) <= MEASURE:
            lines.append((line, False))
            line, room = word, MEASURE
            continue
        line += sep  # too long for any line: fill this one by characters
        for c in word:
            if _width(line + c) > room:
                lines.append((line, True))
                line, room = "", MEASURE
            line += c
    return lines + [(line, False)]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _page(lines: list[str], last: bool, number: int, heading: bool) -> bytes:
    ops, y = [], TOP
    if heading:
        ops.append(b"BT /F2 16 Tf %.2f %.2f Td (Eleven: The Night Shift) Tj ET" % (LEFT, y))
        y -= 34
    for n, text in enumerate(lines):
        x = LEFT + (INDENT if heading and n == 0 else 0)
        spaces = text.count(" ")
        stretch = 0.0
        if spaces and not (last and n == len(lines) - 1):
            stretch = (LEFT + MEASURE - x - _width(text)) / spaces
        ops.append(b"BT /F1 11 Tf %.3f Tw %.2f %.2f Td (" % (stretch, x, y) + _escape(text) + b") Tj ET")
        y -= LEADING
    ops.append(b"BT /F1 10 Tf 295 40 Td (%d) Tj ET" % number)
    return b"\n".join(ops)


def _pdf() -> tuple[bytes, list[int]]:
    lines = _lines()
    texts = [text for text, _ in lines]
    # Page turns: inside a URL or digest, inside the giant word, and at a
    # sentence end before a capital (the next page opens flush left).
    split = [n for n, (_, cut) in enumerate(lines) if cut]
    first = next(n for n in split if n >= 6 and "://" in "".join(texts[n - 1:n + 2]))
    second = next(n for n in split if n > first + 6 and texts[n][-8:] in MONSTER)
    third = next(n for n in range(second + 6, len(lines) - 6)
                 if texts[n].endswith(".") and texts[n + 1][:1].isupper() and not lines[n][1])
    bounds = [0, first + 1, second + 1, third + 1, len(lines)]
    pages = [_page(texts[a:b], b == len(lines), k + 1, k == 0) for k, (a, b) in enumerate(zip(bounds, bounds[1:]))]
    kids = " ".join(f"{5 + 2 * n} 0 R" for n in range(len(pages))).encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % len(pages),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    for n, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (6 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out), bounds


def _book(fake_engine):
    data, bounds = _pdf()
    fake_engine.job.source_pdf.write_bytes(data)
    pages = ingest.run(fake_engine)
    return build_book(pages, "The Long Night", "en"), pages, bounds


def test_monster_paragraph_stays_one_paragraph_with_tokens_verbatim(fake_engine):
    book, pages, bounds = _book(fake_engine)
    assert len(pages) == len(bounds) - 1 == 4
    assert [ch["heading"] for ch in book["chapters"]] == ["Eleven: The Night Shift"]
    paragraphs = book["chapters"][0]["paragraphs"]
    # One paragraph across every page turn, mid-token or before a capital.
    assert len(paragraphs) == 1, [p["text"][:40] for p in paragraphs]
    assert paragraphs[0]["source_pages"] == [1, 2, 3, 4]
    # Wrapped by characters, the tokens come back without inserted spaces.
    assert paragraphs[0]["text"] == PARAGRAPH


def test_token_break_needs_token_pieces_on_both_sides():
    assert token_break("the address was htt", "ps://web.archive.org/web/2")
    assert token_break("the checksum read a3580", "b1510d86eaafab10.")
    assert token_break("the checksum read 1", "f1fe5a18f73114c3796840c948b8 and")
    assert token_break("ledger_vol_IV/record.aspx", "?session=8b8a")
    assert token_break("the export lay at C", r":\Users\archive")
    assert token_break("8242da3f1fa34e32237d3401f17a10c57", "Then", whole_line=True)
    # A token after an ordinary word, or ordinary words, keep their space.
    assert not token_break("the checksum read", "fe91ea66d423f4dd3a47")
    assert not token_break("in the 1980s", "2nd edition")
    assert not token_break("what is http://x.org?", "Then she left")
    assert not token_break("on page 12", "of the book")
    assert not token_break("see the list,", "/usr/bin/python")


def test_long_tokens_wrap_inside_the_page_and_print_verbatim(fake_engine, tmp_path):
    book, _, _ = _book(fake_engine)
    final = {"book-title": "Dlouhá noc", "ch01-h000": "Jedenáct: Noční směna"}
    for p in book["chapters"][0]["paragraphs"]:
        final[p["id"]] = "CZ: " + p["text"]
    preamble = (Path(ingest.__file__).resolve().parent.parent / "assets" / "book.typ").read_text(encoding="utf-8")
    source = tmp_path / "book.typ"
    # The narrowest measure: A5 at the largest type size.
    source.write_text(render_typ(book, final, preamble.replace("{{PAPER}}", "a5").replace("{{FONT_SIZE}}", "24")),
                      encoding="utf-8")
    pdf = tmp_path / "book.pdf"
    compile_typ(source, pdf)
    audit(pdf, book, final)  # the reviewed text is printed, nothing clipped
    printed = []
    with pdfplumber.open(pdf) as document:
        for page in document.pages:
            # Nothing is set into the paper edge (the A5 margin is 14.5 mm).
            assert all(c["x0"] >= 30 and c["x1"] <= page.width - 30 for c in page.chars)
            printed.append("".join(c["text"] for c in page.chars if c["top"] < page.height * .93))
    # Typst maps the one hyphen glyph to U+00AD when a word was hyphenated
    # before the first literal hyphen (document.py reads it back the same).
    text = "".join(printed).replace("\u00ad", "-")
    # Copied from the PDF, the tokens read as printed: no spaces, zero-width
    # characters, ligatures or hyphens were added inside them.
    for token in (URL, DIGEST, MONSTER, PATH):
        assert token in text


def test_ordinary_text_is_escaped_as_before():
    assert escape_typst("Mr. Halloran's #1 [draft] at 9:30_am") == "Mr. Halloran's \\#1 \\[draft\\] at 9:30\\_am"
    assert escape_typst("Rechtsschutzversicherungsgesellschaften") == "Rechtsschutzversicherungsgesellschaften"
    boxed = escape_typst("see " + DIGEST[:24] + ".")
    assert boxed.startswith("see #text(ligatures: false, hyphenate: false)[#box[fe91ea66]#box[")
    assert re.sub(r"#box\[|\];?|#text\([^)]*\)\[", "", boxed) == "see " + DIGEST[:24] + "."
