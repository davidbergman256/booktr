"""Front matter paged in lowercase roman folios (corpus FA15-roman-folio-front-matter).

A reprint's preface carries running heads that pair a roman folio with the
section name ("viii   PREFACE" on versos, "PREFACE   ix" on rectos), the
folio letterspaced as old typesetting does ("v i i i"). Only arabic folios
were recognised, and the section name heads too few pages to pass the
frequency test, so the heads were read as book text: glued to the paragraph
running over the page turn, or a paragraph of their own that split it.
The preface closes with a signature in capitals set flush right, which
became a chapter of its own. The text is set ragged right, and a page that
turns right after a full stop goes on flush left inside the paragraph.
The fixture is hand-written PDF bytes (Helvetica).
"""
import re

import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.document import folio_number, head_folio, margin_key
from booktr.engine.segment import build_book

WIDTH, HEIGHT = 396.0, 612.0
LEFT, MEASURE, INDENT = 54.0, 288.0, 15.0
SIZE, LEAD, TOP, BOTTOM = 10.5, 13.6, 530.0, 80.0
SIGNATURE = "ROBERT HALLORAN"
# Helvetica advance widths (AFM, 1/1000 em) of the characters used.
_WIDTHS = dict(zip("abcdefghijklmnopqrstuvwxyz", [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
                                                   556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]))
_WIDTHS.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                                                   722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))
_WIDTHS.update({" ": 278, ".": 278, ",": 278, **{d: 556 for d in "0123456789"}})

NAMES = ["Mara", "Tobias", "Elin", "Jonah", "Ruth", "Ansel", "Ilse", "Nell", "Peregrine"]
VERBS = ["watched", "carried", "folded", "mended", "counted", "opened", "lifted", "traced"]
OBJECTS = ["the lantern", "a bundle of letters", "the broken compass", "the brass key", "the harbour charts",
           "the last of the candles", "a pair of mended nets", "the silver locket"]
TAILS = ["slowly", "without a word", "as the tide turned", "while the wind rose", "under the dripping eaves",
         "for the third time that evening", "long after the bells had stopped"]
ROMAN = {7: "vii", 8: "viii", 9: "ix", 10: "x", 11: "xi", 12: "xii", 13: "xiii"}


def _width(text: str, size: float = SIZE) -> float:
    return sum(_WIDTHS[c] for c in text) * size / 1000


def _sentence(n: int) -> str:
    return (f"{NAMES[n % 9]} {VERBS[n * 7 % 8]} {OBJECTS[n * 5 % 8]} {TAILS[n * 3 % 7]}"
            f"{'' if n % 4 else ' and said nothing more about it'}.")


def _paragraphs(start: int, count: int) -> list[str]:
    paragraphs, n = [], start
    for k in range(count):
        size = 3 + (k * 5 + start) % 5
        paragraphs.append(" ".join(_sentence(n + i) for i in range(size)))
        n += size
    return paragraphs


def _text(x: float, y: float, size: float, text: str, tracking: float = 0.0) -> bytes:
    return b"BT /F1 %.2f Tf %.2f Tc 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (
        size, tracking, x, y, text.encode("ascii"))


class _Book:
    """Ragged-right pages; folios run on from the preface's first page (vii)."""

    def __init__(self):
        self.pages: list[bytes] = []
        self.ops, self.lines, self.top = b"", 0, TOP
        self.folio, self.roman, self.section, self.opener = 7, True, "", True
        self.sentence_turns = 0

    def finish(self) -> None:
        folio = ROMAN[self.folio] if self.roman else str(self.folio)
        if self.opener:
            self.ops += _text((WIDTH - _width(folio, 9)) / 2, 24, 9, folio)
        elif self.folio % 2 == 0:  # verso: folio at the outer (left) corner
            tracked = 2.5 if self.roman else 0.0
            self.ops += _text(LEFT, 576, 9, folio, tracked) + _text(
                (WIDTH - _width(self.section, 9)) / 2, 576, 9, self.section)
        else:
            self.ops += _text((WIDTH - _width(self.section, 9)) / 2, 576, 9, self.section) + _text(
                LEFT + MEASURE - _width(folio, 9), 576, 9, folio)
        self.pages.append(self.ops)
        self.ops, self.lines, self.top, self.opener = b"", 0, TOP, False
        self.folio += 1

    def line(self, text: str, x: float) -> None:
        if self.lines == 1 + int((self.top - BOTTOM) / LEAD):
            self.finish()
        self.ops += _text(x, self.top - self.lines * LEAD, SIZE, text)
        self.lines += 1

    def paragraph(self, text: str, indent: bool) -> None:
        line: list[str] = []
        words = text.split()
        first = True
        for n, word in enumerate(words):
            room = MEASURE - (INDENT if first and indent else 0)
            if line and _width(" ".join(line + [word])) > room:
                self.line(" ".join(line), LEFT + (INDENT if first and indent else 0))
                line, first = [], False
            line.append(word)
            # The page's last line may end at a full stop with the next word
            # still to come: the next page goes on flush left.
            capacity = 1 + int((self.top - BOTTOM) / LEAD)
            if (self.lines == capacity - 1 and word.endswith(".") and n + 1 < len(words)
                    and _width(" ".join(line)) >= room - 30):
                self.line(" ".join(line), LEFT + (INDENT if first and indent else 0))
                line, first = [], False
                self.sentence_turns += 1
        self.line(" ".join(line), LEFT + (INDENT if first and indent else 0))

    def section_opener(self, heading: str, section: str, roman: bool) -> None:
        if self.ops:
            self.finish()
        if self.roman and not roman:
            self.folio = 1
        self.roman, self.section, self.opener = roman, section, True
        self.ops = _text((WIDTH - _width(heading, 18)) / 2, 470, 18, heading)
        self.top = 430.0

    def pdf(self) -> bytes:
        self.finish()
        title_page = _text(120, 420, 24, "THE SALT ROADS") + _text(150, 380, 14, "Robert Halloran")
        return _pdf([title_page, *self.pages])


def _pdf(pages: list[bytes]) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (WIDTH, HEIGHT, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _book():
    book = _Book()
    preface, chapter = _paragraphs(3, 22), _paragraphs(304, 12)
    book.section_opener("PREFACE", "PREFACE", roman=True)
    for k, text in enumerate(preface):
        book.paragraph(text, indent=k > 0)
    # The signature: body size, capitals, flush right; then the place, flush left.
    book.line(SIGNATURE, LEFT + MEASURE - _width(SIGNATURE))
    book.line("Mousehole, Cornwall", LEFT)
    book.section_opener("CHAPTER I", "THE HARBOUR WALL", roman=False)
    for k, text in enumerate(chapter):
        book.paragraph(text, indent=k > 0)
    data = book.pdf()
    # The section name heads too few pages to pass as a recurring line.
    assert 3 <= sum(1 for page in book.pages if b"576.00 Tm (PREFACE)" in page) <= 5
    assert book.sentence_turns >= 2
    return data, preface, chapter


def test_roman_folios_and_running_heads():
    assert [folio_number(t) for t in ("vii", "x i v", "12", "civil", "")] == [7, 14, 12, None, None]
    assert [head_folio(t) for t in ("viii PREFACE", "PREFACE ix", "v i i i PREFACE", "12 TITLE", "the civil war")] \
        == [8, 9, 8, 12, None]
    assert {margin_key(t) for t in ("viii PREFACE", "PREFACE  i x", "x PREFACE")} == {"preface"}
    assert margin_key("the civil war") == "the civil war"


def test_front_matter_heads_are_found_by_their_roman_folios(tmp_path):
    path = tmp_path / "book.pdf"
    path.write_bytes(_book()[0])
    pdf = pdfium.PdfDocument(str(path))
    try:
        repeated = ingest._running_margins(pdf)
    finally:
        pdf.close()
    assert {"preface", "the harbour wall"} <= repeated, repeated


def test_front_matter_reads_each_paragraph_once_and_whole(fake_engine):
    data, preface, chapter = _book()
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)
    book = build_book(pages, "The Salt Roads", "en")

    assert fake_engine.api.call_count("OCR") == 0
    headings = [ch["heading"] for ch in book["chapters"] if ch["heading"]]
    assert "PREFACE" in headings and "CHAPTER I" in headings
    assert SIGNATURE not in headings, headings
    by_heading = {ch["heading"]: [re.sub(r"\s+", " ", p["text"]).strip() for p in ch["paragraphs"]]
                  for ch in book["chapters"]}
    assert by_heading["PREFACE"] == [*preface, SIGNATURE, "Mousehole, Cornwall"]
    got = by_heading["CHAPTER I"]
    assert got[:len(chapter)] == chapter, next((g, e) for g, e in zip(got, chapter) if g != e)
