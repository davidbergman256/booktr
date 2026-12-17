"""A long novel's running heads and page turns (corpus 32-very-long-book).

A trade paperback prints the author with the folio on verso pages and the
current chapter title with the folio on recto pages. In a long book each
chapter title heads only a few pages, far below the share of pages that
marks a line as recurring furniture, so the heads were read as book text:
stand-alone paragraphs, or glued into the paragraph crossing the page.
Pages also turn right after a full stop; the next page goes on flush left,
although every paragraph of the book is indented, and that paragraph was
split in two. The fixture is hand-written PDF bytes (Helvetica, justified).
"""
import re

import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.segment import build_book

WIDTH, HEIGHT = 396.0, 612.0
LEFT, MEASURE, INDENT = 54.0, 288.0, 15.0
SIZE, LEAD, TOP, BOTTOM = 10.5, 13.6, 530.0, 80.0
AUTHOR = "Margaret Ashby"
TITLES = ["The Salt Road", "A Letter from Corran Head", "The Ferryman's Debt", "Low Water",
          "The Ropewalk", "What the Gulls Saw"]
# Helvetica advance widths (AFM, 1/1000 em) of the characters used.
_WIDTHS = dict(zip("abcdefghijklmnopqrstuvwxyz", [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
                                                   556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]))
_WIDTHS.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                                                   722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))
_WIDTHS.update({" ": 278, ".": 278, ",": 278, "'": 191, "0": 556, **{d: 556 for d in "123456789"}})

NAMES = ["Mara", "Tobias", "Elin", "Jonah", "Ruth", "Ansel", "Ilse", "Nell", "Peregrine"]
VERBS = ["watched", "carried", "folded", "mended", "counted", "opened", "lifted", "traced"]
OBJECTS = ["the lantern", "a bundle of letters", "the broken compass", "the brass key", "the harbour charts",
           "the last of the candles", "a pair of mended nets", "the silver locket"]
TAILS = ["slowly", "without a word", "as the tide turned", "while the wind rose", "under the dripping eaves",
         "for the third time that evening", "long after the bells had stopped"]


def _width(text: str, size: float = SIZE) -> float:
    return sum(_WIDTHS[c] for c in text) * size / 1000


def _sentence(n: int) -> str:
    return (f"{NAMES[n % 9]} {VERBS[n * 7 % 8]} {OBJECTS[n * 5 % 8]} {TAILS[n * 3 % 7]}"
            f"{'' if n % 4 else ' and said nothing more about it'}.")


def _paragraphs(chapter: int) -> list[list[str]]:
    """Paragraphs of 3 to 7 sentences each, as lists of sentences."""
    paragraphs, n = [], chapter * 211
    for k in range(18):
        count = 3 + (k * 5 + chapter) % 5
        paragraphs.append([_sentence(n + i) for i in range(count)])
        n += count
    return paragraphs


def _text(x: float, y: float, size: float, text: str, spacing: float = 0.0) -> bytes:
    return b"BT /F1 %.2f Tf %.3f Tw 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (
        size, spacing, x, y, text.encode("ascii"))


class _Book:
    def __init__(self):
        self.pages: list[bytes] = []
        self.ops = b""
        self.lines = 0
        self.title = ""
        self.opener, self.top = True, TOP
        self.sentence_turns = 0  # page turns right after a full stop inside a paragraph

    def finish(self, opener: bool) -> None:
        folio = len(self.pages) + 1
        if opener:
            self.ops += _text((WIDTH - _width(str(folio), 9)) / 2, 24, 9, str(folio))
        elif folio % 2 == 0:
            self.ops += _text(LEFT, 576, 9, f"{folio}") + _text(150, 576, 9, AUTHOR.upper())
        else:
            self.ops += (_text((WIDTH - _width(self.title, 9)) / 2, 576, 9, self.title)
                         + _text(LEFT + MEASURE - _width(str(folio), 9), 576, 9, str(folio)))
        self.pages.append(self.ops)
        self.ops, self.lines = b"", 0

    def capacity(self) -> int:
        return 1 + int((self.top - BOTTOM) / LEAD)

    def line(self, words: list[str], indent: bool, justify: bool) -> None:
        if self.lines == self.capacity():
            self.finish(opener=self.opener)
            self.opener, self.top = False, TOP
        text = " ".join(words)
        x = LEFT + (INDENT if indent else 0)
        spacing = (LEFT + MEASURE - x - _width(text)) / (len(words) - 1) if justify and len(words) > 1 else 0
        self.ops += _text(x, self.top - self.lines * LEAD, SIZE, text, spacing)
        self.lines += 1

    def paragraph(self, sentences: list[str], indent: bool) -> None:
        words = " ".join(sentences).split()
        line: list[str] = []
        first = True
        for n, word in enumerate(words):
            room = MEASURE - (INDENT if first and indent else 0)
            if line and _width(" ".join(line + [word])) > room:
                self.line(line, first and indent, justify=True)
                line, first = [], False
            line.append(word)
            # The page's last line may break after a full stop when it is
            # already nearly full: the next page goes on flush left.
            if (self.lines == self.capacity() - 1 and word.endswith(".") and n + 1 < len(words)
                    and _width(" ".join(line)) >= room * .85):
                self.line(line, first and indent, justify=True)
                line, first = [], False
                self.sentence_turns += 1
        self.line(line, first and indent, justify=False)

    def chapter(self, title: str, paragraphs: list[list[str]]) -> None:
        if self.ops:
            self.finish(opener=self.opener)
        self.title, self.opener = title, True
        self.ops = _text((WIDTH - _width(title, 18)) / 2, 470, 18, title)
        self.top = 430.0
        for k, sentences in enumerate(paragraphs):
            self.paragraph(sentences, indent=k > 0)

    def pdf(self) -> bytes:
        self.finish(opener=self.opener)
        title_page = _text(120, 420, 24, "THE SALT ROAD") + _text(150, 380, 14, AUTHOR)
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


def _novel():
    book = _Book()
    chapters = {title: _paragraphs(n) for n, title in enumerate(TITLES)}
    for title, paragraphs in chapters.items():
        book.chapter(title, paragraphs)
    data = book.pdf()
    pages = len(book.pages) + 1
    # Each chapter title heads too few pages to pass as a recurring line.
    assert pages >= 20
    assert book.sentence_turns >= 2
    return data, chapters


def test_chapter_running_heads_are_found_by_their_folios(tmp_path):
    path = tmp_path / "novel.pdf"
    path.write_bytes(_novel()[0])
    pdf = pdfium.PdfDocument(str(path))
    try:
        repeated = ingest._running_margins(pdf)
    finally:
        pdf.close()
    assert {title.casefold() for title in TITLES} | {AUTHOR.casefold()} <= repeated, repeated
    # Body lines and the chapter openings' centred folios are not furniture.
    assert not any(len(key.split()) > 6 for key in repeated), repeated


def test_long_novel_reads_each_paragraph_once_and_whole(fake_engine):
    data, chapters = _novel()
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)
    book = build_book(pages, "The Salt Road", "en")

    assert fake_engine.api.call_count("OCR") == 0
    assert fake_engine.reports[:2] == [("ingest", 1, len(pages)), ("ingest", 2, len(pages))]
    read = [ch for ch in book["chapters"] if ch["heading"] in TITLES]
    assert [ch["heading"] for ch in read] == TITLES
    for chapter in read:
        got = [re.sub(r"\s+", " ", p["text"]).strip() for p in chapter["paragraphs"]]
        expected = [" ".join(sentences) for sentences in chapters[chapter["heading"]]]
        assert got == expected, next((g, e) for g, e in zip(got, expected) if g != e)
    text = " ".join(p["text"] for ch in book["chapters"] for p in ch["paragraphs"])
    assert AUTHOR.upper() not in text

