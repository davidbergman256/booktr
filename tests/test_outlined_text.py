"""Text converted to vector outlines: print without fonts or a text layer.

"Create Outlines" print-shop proofs and ``gs -dNoOutputFonts`` draw every
letter as its own small filled path. Such a page looks like an ordinary
typeset article but has no text layer, so only OCR can read it. Its
paragraphs must never be reprinted as English pictures, while a vector bar
chart on the same page stays one illustration. A text-less outlined page in
an otherwise digital PDF is OCR'd too instead of being published as pictures.
"""
from __future__ import annotations

import pypdfium2 as pdfium

from booktr.engine import ingest
from test_pictures_under_text import PROSE, _pdf, _text

ARTICLE = ("Historians of the medieval economy have long treated the granary as a symbol of lordship. "
           "The great barns of monastic estates dominate the literature, and the humbler storehouses of "
           "towns are rarely mentioned. Yet town councils kept careful records of every cart that passed "
           "their gates, and these records show that grain moved in small quantities at short notice.")
ROUND, TALL, DEEP = set("abcdegopqs086"), set("bdfhklt"), set("gjpqy")
WIDE, NARROW = set("mwMW"), set("iljtf.,;:'1")


def _glyph(char: str, x: float, y: float, size: float) -> tuple[bytes, float]:
    """One filled outline per letter, shaped and sized roughly like a serif face."""
    advance = size * (.8 if char in WIDE else .28 if char in NARROW else .5)
    if char == " ":
        return b"", size * .25
    w = advance * .85
    top = y + size * (.7 if char.isupper() or char.isdigit() or char in TALL else .48)
    bottom = y - size * (.22 if char in DEEP else 0)
    if char in ROUND:
        # A bowl with its counter: two closed Bézier subpaths, filled even-odd.
        ops = []
        for inset in (0, .25):
            x0, x1 = x + w * inset, x + w * (1 - inset)
            y0, y1 = y + (top - y) * inset, top - (top - y) * inset
            mx, my, k = (x0 + x1) / 2, (y0 + y1) / 2, .55
            ops.append(b"%.2f %.2f m %.2f %.2f %.2f %.2f %.2f %.2f c %.2f %.2f %.2f %.2f %.2f %.2f c "
                       b"%.2f %.2f %.2f %.2f %.2f %.2f c %.2f %.2f %.2f %.2f %.2f %.2f c h"
                       % (x0, my, x0, my + (y1 - my) * k, mx - (mx - x0) * k, y1, mx, y1,
                          mx + (x1 - mx) * k, y1, x1, my + (y1 - my) * k, x1, my,
                          x1, my - (my - y0) * k, mx + (x1 - mx) * k, y0, mx, y0,
                          mx - (mx - x0) * k, y0, x0, my - (my - y0) * k, x0, my))
        if char in DEEP or char in TALL:
            stem = x1 if char in "dgq" else x0
            ops.append(b"%.2f %.2f m %.2f %.2f l %.2f %.2f l %.2f %.2f l h"
                       % (stem, bottom, stem + size * .08, bottom, stem + size * .08, top, stem, top))
        return b" ".join(ops) + b" f*\n", advance
    # Straight letters: a stem with a serif foot, as polygon outlines.
    return (b"%.2f %.2f m %.2f %.2f l %.2f %.2f l %.2f %.2f l %.2f %.2f l %.2f %.2f l h f\n"
            % (x, bottom, x + w, bottom, x + w, bottom + size * .06, x + w * .6, top,
               x + w * .3, top, x, bottom + size * .06), advance)


def _outlined(lines: list[str], x: float, top: float, size: float = 10.5, lead: float = 13.5) -> bytes:
    out = [b"0 g\n"]
    for n, line in enumerate(lines):
        cursor = x
        for char in line:
            ops, advance = _glyph(char, cursor, top - n * lead, size)
            out.append(ops)
            cursor += advance
    return b"".join(out)


def _wrap(text: str, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def _chart(x: float, y: float) -> bytes:
    """A vector bar chart: axes, blue bars and outlined tick labels."""
    ops = [b"0 G 0.8 w %d %d m %d %d l S %d %d m %d %d l S\n" % (x, y, x + 330, y, x, y, x, y + 150)]
    for n, value in enumerate((610, 720, 655, 540, 210, 330, 590, 700)):
        left = x + 12 + n * 40
        ops.append(b"0.35 0.45 0.6 rg %.1f %d 28 %.1f re f\n" % (left, y, value * .18, ))
        ops.append(_outlined([f"{1380 + 10 * n}s"], left, y - 11, size=7.5))
    for n, tick in enumerate((0, 200, 400, 600, 800)):
        ops.append(_outlined([str(tick)], x - 18, y + n * 36 - 2, size=7.5))
    return b"".join(ops)


def _article_page(paragraphs: list[str], chart: bool = False) -> bytes:
    content, top = [], 720
    for n, paragraph in enumerate(paragraphs):
        lines = _wrap(paragraph, 88)
        content.append(_outlined(lines, 72, top))
        top -= 13.5 * len(lines) + 8
        if chart and n == 0:
            content.append(_chart(150, top - 190))
            top -= 210
    return b"".join(content)


def _page(source: bytes):
    pdf = pdfium.PdfDocument(source)
    return pdf, pdf[0]


def test_outlined_paragraphs_are_lettering_and_charts_are_art():
    paragraph = _outlined(_wrap(ARTICLE, 88), 72, 720)
    heading = _outlined(["2. The evidence of the registers"], 72, 720, size=12)
    squares = b"".join(b"%d %d 6 6 re f\n" % (72 + 9 * column, 700 - 9 * row)
                       for row in range(4) for column in range(30))
    dots = b"".join(_glyph("o", 72 + 8 * n, 700, 10)[0] for n in range(30))
    pdf, page = _page(_pdf([paragraph], {}))
    assert ingest._outlined_text(page, [70, 60, 545, 160])[0] >= 200
    pdf, page = _page(_pdf([heading], {}))
    assert ingest._outlined_text(page, [70, 60, 545, 80])[0] >= 20
    pdf, page = _page(_pdf([_chart(150, 400)], {}))
    assert ingest._outlined_text(page, [120, 230, 490, 405])[0] == 0  # bars and tick labels
    pdf, page = _page(_pdf([squares], {}))
    assert ingest._outlined_text(page, [70, 80, 345, 130])[0] == 0  # a waffle chart
    pdf, page = _page(_pdf([dots], {}))
    assert ingest._outlined_text(page, [70, 80, 315, 100])[0] == 0  # a row of equal rings


def test_outlined_article_is_ocrd_without_english_pictures(fake_engine):
    first = [ARTICLE, ARTICLE[:180]]
    pages = [_article_page(first), _article_page([ARTICLE[:200], ARTICLE], chart=True), _article_page(first)]
    fake_engine.job.source_pdf.write_bytes(_pdf(pages, {}))

    result = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 3
    assert all(page.get("ocr_image") for page in result)
    kept = [a for page in result for a in page["images"] if a["role"] != "scan_background"]
    # Only the bar chart is printed, once and whole.
    assert len(kept) == 1 and kept[0]["source_page"] == 2
    box = kept[0]["bbox"]
    assert box[2] - box[0] >= 300 and box[3] - box[1] >= 150


def test_outlined_page_in_a_digital_book_is_ocrd(fake_engine):
    native = _text(["The Mills of Linden Creek"], 160, 700, size=20) + _text(PROSE * 4, 72, 640)
    pages = [native, _article_page([ARTICLE[:200], ARTICLE], chart=True), native]
    fake_engine.job.source_pdf.write_bytes(_pdf(pages, {}))

    result = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 1
    assert not result[0].get("ocr_image") and not result[2].get("ocr_image")
    assert result[1]["ocr_image"]
    assert [a["role"] for a in result[1]["images"]].count("illustration") == 1
    assert "calmer summer" in " ".join(b["text"] for b in result[2]["blocks"])
