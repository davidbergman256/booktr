"""Hebrew/Arabic quotations inside English prose are read in reading order.

PDF stores right-to-left glyphs as displayed. Word, LibreOffice and Typst
also wrap pointed Hebrew clusters in /ActualText and may map explicit bidi
controls (RLE ... PDF, LRM) to glyphs. PDFium's own line order reversed the
English words around such a quote, pdfminer read the clusters as doubled
letters, and the typeset audit then refused the finished Czech book.
"""
from __future__ import annotations

import unicodedata

import pytest

from booktr.engine import ingest, publication, segment, typeset
from booktr.engine.document import _line_text, _lines, reading_order
from booktr.engine.typeset import compile_typ
from booktr.errors import BookTrError

GENESIS = "בְּרֵאשִׁית בָּרָא אֱלֹהִים"
LEDGER = "סך הכל 2,450 גרושים"


def _glyphs(visual: str, *, zero_width: dict[int, str] | None = None) -> list[dict]:
    """One glyph per character of a line as printed (left to right)."""
    chars = [{"text": c, "x0": 5.0 * n, "x1": 5.0 * n + 5, "top": 100.0, "bottom": 110.0, "size": 10.0}
             for n, c in enumerate(visual)]
    for n, text in (zero_width or {}).items():
        x = 5.0 * n + 2.5
        chars.append({"text": text, "x0": x, "x1": x, "top": 100.0, "bottom": 110.0, "size": 10.0})
    return chars


def _read(chars: list[dict]) -> str:
    return "\n".join(_line_text(line) for line in _lines(chars))


@pytest.mark.parametrize("visual, logical", [
    # Hebrew quote in an English sentence: only the quote is reversed.
    ("Mizrahi said “םכילע םולש” and left.", "Mizrahi said “שלום עליכם” and left."),
    # A number inside the Hebrew phrase keeps its own digit order.
    ("entry reads “םישורג 2,450 לכה ךס”, and", "entry reads “סך הכל 2,450 גרושים”, and"),
    # Brackets around Arabic-Indic digits belong to the Arabic phrase and are
    # mirrored back; digits between English words stay where they are.
    ("the heading “(١٩٠٢) ةمئاق” is", "the heading “قائمة (١٩٠٢)” is"),
    ("the year ١٢٨٥ according to", "the year ١٢٨٥ according to"),
    # A mostly Hebrew line reads from the right; English stays a whole island.
    ("םלוע big world בר םולש", "שלום רב big world עולם"),
])
def test_right_to_left_runs_are_read_in_reading_order(visual, logical):
    assert _read(_glyphs(visual)) == logical


def test_lines_without_right_to_left_letters_are_untouched():
    chars = _glyphs("Plain English line, 1868.")
    assert reading_order(chars, 10.0) is chars


def test_zero_width_point_glyph_joins_its_letter_once():
    # Typst maps a vowel-point glyph to the whole cluster it first served
    # ("שָ"); the glyph has no advance and sits on its letter.
    text = _read(_glyphs("said םולש now", zero_width={8: "\u05e9\u05b8"}))
    assert text == "said \u05e9\u05b8לום now"


def _typst(job, body: str):
    source = job.dir / "rtl.typ"
    source.write_text('#set page(paper: "a5", margin: 18mm)\n'
                      '#set text(size: 11pt, font: "Libertinus Serif", fallback: false)\n'
                      f'#set par(justify: true)\n{body}\n', encoding="utf-8")
    compile_typ(source, job.source_pdf)


@pytest.mark.parametrize("controls", [False, True])
def test_quotes_with_vowel_points_are_extracted_in_reading_order(fake_engine, controls):
    def quote(text):
        # Word users pasting from RTL sources get RLE ... PDF and an LRM.
        return f"“\u202b{text}\u202c”\u200e" if controls else f"“{text}”"

    prose = (f"The scribe copied the opening line of Genesis, {quote(GENESIS)}, into the margin of "
             f"the ledger and then added the price {quote(LEDGER)} beside it, before closing the book.")
    _typst(fake_engine.job, prose)
    pages = ingest.run(fake_engine)
    expected = prose.replace("\u202b", "").replace("\u202c", "").replace("\u200e", "")
    assert [unicodedata.normalize("NFC", b["text"]) for b in pages[0]["blocks"]] == [
        unicodedata.normalize("NFC", expected)]
    assert fake_engine.api.calls == []


def test_czech_book_quoting_pointed_hebrew_passes_the_typeset_audit(fake_engine):
    job = fake_engine.job
    book = segment.build_book(["The scribe copied a line.\n\nAnother paragraph here."], "Scribe", "en")
    final = {"book-title": "Písař",
             "ch01-p001": f"Písař opsal první řádek Genesis, „{GENESIS}“, na okraj účetní knihy "
                          f"a připsal cenu „{LEDGER}“ vedle něj, než knihu zavřel.",
             "ch01-p002": "Další odstavec zde."}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir)
    typeset.run(fake_engine)
    # The audit still notices changed Czech word order and changed letters.
    swapped = final["ch01-p001"].replace("Písař opsal", "Opsal písař")
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(job.dir / "book.pdf", book, {**final, "ch01-p001": swapped})
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(job.dir / "book.pdf", book,
                          {**final, "ch01-p001": final["ch01-p001"].replace("גרושים", "גרושות")})
