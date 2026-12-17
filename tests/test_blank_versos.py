"""Duplex reports with "intentionally left blank" versos (corpus FA16).

A Word report whose chapters start on rectos leaves near-blank versos that
carry only the verso running head (the book title), the folio and a notice
such as "This page intentionally left blank". Rectos carry the current
chapter title as a right-aligned running head on the same baseline. The
notices used to be translated (and, set in capitals, opened empty chapters),
each short chapter's recto head repeated its title as an extra chapter or
paragraph, and a sentence cut by a blank verso was split in two. The fixture
is hand-written PDF bytes (Helvetica).
"""
import re

import pypdfium2 as pdfium
import pytest

from booktr.engine import ingest
from booktr.engine.document import margin_key
from booktr.engine.segment import build_book, is_blank_page_notice

WIDTH, HEIGHT = 612.0, 792.0
LEFT, SIZE, LEAD = 90.0, 11.0, 15.0
BOOK = "Harbor Basin Water Quality Study"
_WIDTHS = dict(zip("abcdefghijklmnopqrstuvwxyz", [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
                                                   556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]))
_WIDTHS.update(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                                                   722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]))
_WIDTHS.update({" ": 278, ".": 278, ",": 278, ":": 278, "[": 278, "]": 278, **{d: 556 for d in "0123456789"}})

CHAPTERS = {
    "Executive Summary": [
        "This report presents the results of a two year monitoring program in the harbor basin.",
        "Sampling crews collected more than nine hundred water samples at eighteen stations.",
    ],
    "Chapter 1: Introduction": [
        "The harbor basin covers roughly six square kilometres and is shallow at low tide.",
        "Concerns about water quality are not new to the anglers who fish from the pier.",
    ],
    "Chapter 2: Sampling Methods": [
        "Eighteen sampling stations were chosen to represent the main sources of runoff.",
        "Station locations and the dates of every rain event sampled are shown in",
    ],
    "Chapter 3: Results": [
        "Bacterial counts at the open water stations stayed well below the standard.",
        "The drain at Willow Street was the largest single source of the bacteria.",
    ],
}
TAIL = "the tables of the appendix, together with the laboratory detection limits."


def _width(text: str, size: float) -> float:
    return sum(_WIDTHS[c] for c in text) * size / 1000


def _text(x: float, y: float, size: float, text: str) -> bytes:
    return b"BT /F1 %.2f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (size, x, y, text.encode("ascii"))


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


def _report(notice: str) -> bytes:
    pages: list[bytes] = []

    def furniture(chapter: str) -> bytes:
        folio = len(pages) + 1
        head = (_text(LEFT, HEIGHT - 46, 8.5, BOOK) if folio % 2 == 0
                else _text(WIDTH - LEFT - _width(chapter, 8.5), HEIGHT - 46, 8.5, chapter))
        number = str(folio)
        return (head + b"0.4 w %.2f %.2f m %.2f %.2f l S\n" % (LEFT, HEIGHT - 51, WIDTH - LEFT, HEIGHT - 51)
                + _text((WIDTH - _width(number, 9)) / 2, 40, 9, number))

    def blank(chapter: str) -> None:
        pages.append(furniture(chapter) + _text((WIDTH - _width(notice, 11)) / 2, HEIGHT / 2, 11, notice))

    pages.append(_text(150, 530, 24, BOOK) + _text(220, 490, 14, "Final Report"))
    pages.append(_text((WIDTH - _width(notice, 11)) / 2, HEIGHT / 2, 11, notice))  # no furniture yet
    for title, paragraphs in CHAPTERS.items():
        ops = furniture(title) + _text(LEFT, HEIGHT - 120, 18, title)
        y = HEIGHT - 160
        for paragraph in paragraphs:
            ops += _text(LEFT, y, SIZE, paragraph)
            y -= 2 * LEAD
        pages.append(ops)
        blank(title)
        if title.startswith("Chapter 2"):
            # A removed foldout: the sentence goes on after the blank verso.
            pages.append(furniture(title) + _text(LEFT, HEIGHT - 160, SIZE, TAIL))
            blank(title)
    return _pdf(pages)


@pytest.mark.parametrize("notice", ["This page intentionally left blank.", "THIS PAGE INTENTIONALLY LEFT BLANK",
                                    "[This page is intentionally blank]"])
def test_blank_versos_and_recto_heads_are_furniture(fake_engine, notice):
    fake_engine.job.source_pdf.write_bytes(_report(notice))

    pages = ingest.run(fake_engine)
    book = build_book(pages, BOOK, "en")

    assert fake_engine.api.call_count("OCR") == 0
    headings = [ch["heading"] for ch in book["chapters"] if ch["heading"]]
    assert [h for h in headings if h in CHAPTERS] == list(CHAPTERS), headings
    assert len(headings) <= len(CHAPTERS) + 1, headings
    texts = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
    assert not any(re.search("intentionally", t, re.I) for t in texts + headings), texts
    assert not any(t in CHAPTERS for t in texts), texts
    expected = [p for ps in CHAPTERS.values() for p in ps]
    expected[expected.index(CHAPTERS["Chapter 2: Sampling Methods"][-1])] += " " + TAIL
    body = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"] if p["source_page"] > 1]
    assert [re.sub(r"\s+", " ", t).strip() for t in body] == expected


def test_recto_head_in_the_verso_head_slot_is_a_running_margin(tmp_path):
    path = tmp_path / "report.pdf"
    path.write_bytes(_report("This page intentionally left blank."))
    pdf = pdfium.PdfDocument(str(path))
    try:
        repeated = ingest._running_margins(pdf)
    finally:
        pdf.close()
    assert {margin_key(BOOK)} | {margin_key(title) for title in CHAPTERS} <= repeated, repeated
    # Body text and the notice are not furniture.
    assert not any("intentionally" in key or len(key.split()) > 6 for key in repeated), repeated


@pytest.mark.parametrize("text, notice", [
    ("This page intentionally left blank.", True),
    ("[This page is intentionally blank]", True),
    ("Page left blank intentionally", True),
    ("- Intentionally Blank -", True),
    ("Left blank", False),
    ("This page is blank", False),
    ("He left blank pages in the ledger on purpose.", False),
])
def test_blank_page_notice(text, notice):
    assert is_blank_page_notice(text) is notice
