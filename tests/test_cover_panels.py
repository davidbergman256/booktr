"""Word covers and front matter: live text on drawn shapes, centred wraps, ISBN.

A Word-exported novel sets its front cover and back-cover blurb as live text
on a large filled shape. The shape was taken for a partial scan, so both pages
went to OCR and their perfect text was replaced (paid vision calls, invented
text, reported as success). Centred two-line captions and dedications were cut
into per-line fragments, and the copyright page's "ISBN 978-..." line became a
chapter heading.
"""
from __future__ import annotations

from booktr.engine import ingest
from booktr.engine.document import extract_layout
from booktr.engine.segment import build_book, looks_like_heading
from booktr.engine.typeset import compile_typ

BLURB = ("In the winter of 1887, Thomas Hale takes the loneliest post on the Maine coast: a granite "
         "tower on a rock twelve miles from shore, with no company but the gulls and a ledger left "
         "by the keeper before him. When an empty boat washes up below the light, he begins to "
         "suspect that his predecessor did not simply leave.")
PROSE = ("The supply boat came only twice a month, and in November it often did not come at all. "
         "Thomas Hale had learned to measure the season by the coal heap behind the oil house, "
         "which shrank a little every evening while the light above it burned. ") * 3
DEDICATION = "For my father, who kept the lamp burning when the rest of us were asleep."
CAPTION = "The light at Gull Rock as it stood in the winter of 1887, from a drawing by the author."

BOOK = f"""#set page(width: 432pt, height: 648pt, margin: 54pt)
#set text(size: 11pt)
#place(top + left, dx: -24pt, dy: -24pt, rect(width: 372pt, height: 588pt, fill: rgb("#1d2b4f")))
#set align(center)
#v(80pt)
#text(size: 34pt, fill: white)[*THE KEEPER OF GULL ROCK*]
#v(24pt)
#text(fill: white)[_One light. One winter. One secret the sea would not keep._]
#v(140pt)
#text(size: 16pt, fill: white)[MARGARET ELLERY]
#pagebreak()
#v(200pt)
#box(width: 230pt)[_{DEDICATION}_]
#pagebreak()
#set align(left)
#text(size: 18pt)[*Chapter One*]
#v(12pt)
#set par(justify: true, first-line-indent: 1.5em)
{PROSE}

{PROSE}

#v(24pt)
#align(center, rect(width: 200pt, height: 120pt, fill: rgb("#7a9cc6"), stroke: 1pt))
#align(center, text(size: 8pt)[Plate 1])
#pagebreak()
#place(top + left, dx: -24pt, dy: -24pt, rect(width: 372pt, height: 400pt, fill: rgb("#dde4ee")))
#set par(first-line-indent: 0pt)
{BLURB}

{BLURB}
"""


def _book(fake_engine) -> None:
    source = fake_engine.job.dir / "book-source.typ"
    source.write_text(BOOK, encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)


def test_live_text_on_cover_shapes_is_read_natively_not_ocrd(fake_engine):
    _book(fake_engine)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    assert not any(p.get("ocr_image") for p in pages)
    book = build_book(pages, "Book")
    paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
    body = "\n".join(paragraphs)
    assert "One light. One winter. One secret the sea would not keep." in body
    assert body.count("Thomas Hale takes the loneliest post") == 2
    assert "MARGARET ELLERY" in body + "".join(ch["heading"] or "" for ch in book["chapters"])
    # The drawn panels behind the text are not printed again as pictures of
    # English text; the drawing on the chapter page stays an illustration.
    assert [image["source_page"] for page in pages for image in page["images"]] == [3]
    # The centred dedication wraps onto a second line: still one paragraph.
    assert DEDICATION in paragraphs


def _line(text: str, size: float, baseline: float, centre: float) -> list[dict]:
    advance = size * .5
    x0 = centre - len(text) * advance / 2
    return [{"text": c, "size": size, "x0": x0 + k * advance, "x1": x0 + (k + 1) * advance,
             "top": baseline - size * .8, "bottom": baseline + size * .2, "upright": True,
             "fontname": "Serif-Italic"}
            for k, c in enumerate(text)]


def test_centred_wrapped_caption_stays_one_paragraph():
    first, second = CAPTION.rsplit(" ", 1)
    chars = _line(first, 10, 400, 216) + _line(second, 10, 413, 216) + _line("A Novel", 10, 500, 216)
    blocks = [b["text"] for b in extract_layout(chars, 432, 648, 3)["blocks"]]
    assert blocks[0] == CAPTION


def test_isbn_and_price_lines_are_not_headings():
    assert not looks_like_heading("ISBN 978-1-7391-0442-6")
    assert not looks_like_heading("US $16.99")
    assert looks_like_heading("CHAPTER 1")
    assert looks_like_heading("PART TWO")
