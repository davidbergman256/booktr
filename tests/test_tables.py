"""Financial tables in a single-column report: rows stay whole, grids are no art.

A Word-style report chapter sets an income statement as a ruled, zebra-striped
table with right-aligned number columns. Right-aligned numbers leave a clear
vertical strip between two columns on every row, which was taken for a
two-column gutter: the left columns were read as one "column" and the right
ones moved after them, tearing every value from its row label. The 0.5 pt cell
grid and row shading joined into one vector drawing exported as a picture, so
the English table was printed again as an image. All rows and the caption ran
together into one paragraph.
"""
from __future__ import annotations

from booktr.engine import ingest
from booktr.engine.document import extract_layout
from booktr.engine.segment import build_book

PROSE = [
    "The income statement below summarises the main lines of the cooperative over five fiscal years, and",
    "negative amounts are shown in parentheses as is usual in accounting practice. The totals may not add",
    "up exactly because of rounding. Revenue grew in every year except one, when the closure of the coastal",
    "warehouses interrupted deliveries for most of the spring and the operating margin fell sharply.",
]
HEAD = ["Item", "2019", "2020", "2021", "2022", "2023"]
ROWS = [
    ["Net sales", "41,207", "37,954", "44,820", "49,316", "53,088"],
    ["Cost of goods sold", "(28,415)", "(27,102)", "(30,377)", "(33,010)", "(35,264)"],
    ["Gross profit", "12,792", "10,852", "14,443", "16,306", "17,824"],
    ["Operating expenses", "(8,930)", "(9,618)", "(9,875)", "(10,442)", "(11,067)"],
    ["Operating income", "3,862", "1,234", "4,568", "5,864", "6,757"],
    ["Interest and other items", "(412)", "(1,087)", "(390)", "(275)", "(198)"],
    ["Income before taxes", "3,450", "147", "4,178", "5,589", "6,559"],
    ["Income taxes", "(862)", "(37)", "(1,045)", "(1,397)", "(1,640)"],
    ["Net income", "2,588", "110", "3,133", "4,192", "4,919"],
    ["Dividends paid", "(900)", "(450)", "(950)", "(1,100)", "(1,250)"],
    ["Retained earnings", "1,688", "(340)", "2,183", "3,092", "3,669"],
]
# Right edges of the five number columns; the label column starts at 72.
RIGHT_EDGES = [272, 342, 412, 482, 540]
# Helvetica advance widths (per 1000 em) of the characters in number cells.
WIDTHS = {**{d: 556 for d in "0123456789"}, ",": 278, ".": 278, "(": 333, ")": 333}


def _pdf(content: bytes) -> bytes:
    """Hand-written one-page Letter PDF using the standard Helvetica font."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(x: float, y: float, text: str, size: float) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"0 g BT /F1 %g Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (size, x, y, escaped.encode("ascii"))


def _right(edge: float, y: float, text: str, size: float) -> bytes:
    return _text(edge - sum(WIDTHS[c] for c in text) * size / 1000, y, text, size)


def _page(ruled: bool, chart: bool) -> bytes:
    out = bytearray()
    y = 720.0
    for line in PROSE:
        out += _text(72, y, line, 10.5)
        y -= 14
    y -= 14
    out += _text(72, y, "Table 4.1 Consolidated income statement (USD thousands)", 10.5)
    y -= 22
    pitch = 15.0
    top = y + 11
    table = [HEAD, *ROWS]
    if ruled:
        # Shaded header and zebra rows, then a full 0.5 pt cell grid.
        for n in range(len(table)):
            shade = b"0.85 0.89 0.95" if n == 0 else b"0.95 0.95 0.95" if n % 2 == 0 else None
            if shade:
                out += b"%s rg 66 %.2f 480 %.2f re f\n" % (shade, top - (n + 1) * pitch, pitch)
        out += b"0 G 0.5 w\n"
        for n in range(len(table) + 1):
            out += b"66 %.2f m 546 %.2f l S\n" % (top - n * pitch, top - n * pitch)
        for x in [66, 206, *(edge + 4 for edge in RIGHT_EDGES[:-1]), 546]:
            out += b"%.2f %.2f m %.2f %.2f l S\n" % (x, top, x, top - len(table) * pitch)
    for n, row in enumerate(table):
        baseline = top - (n + 1) * pitch + 4.5
        out += _text(72, baseline, row[0], 9)
        for edge, cell in zip(RIGHT_EDGES, row[1:]):
            if cell.isdigit() or set(cell) <= set(WIDTHS):
                out += _right(edge, baseline, cell, 9)
            else:
                out += _text(edge - len(cell) * 5, baseline, cell, 9)
    y = top - len(table) * pitch - 30
    out += _text(72, y, "The board expects growth to slow as the remaining districts are connected.", 10.5)
    if chart:
        # A bar chart below the table is a real illustration and stays one.
        base = y - 150
        out += b"0 G 1 w 120 %.2f m 120 %.2f l S 120 %.2f m 480 %.2f l S\n" % (base, base + 110, base, base)
        for n, h in enumerate([40, 70, 55, 95, 80]):
            out += b"0.2 0.4 0.7 rg %d %.2f 40 %d re f\n" % (140 + n * 66, base, h)
            out += _text(150 + n * 66, base - 12, str(2019 + n), 8)
    return bytes(out)


def _layout(pages, number):
    return next(p for p in pages if p["index"] == number)


def test_ruled_income_statement_keeps_rows_whole_and_prints_no_table_picture(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf(_page(ruled=True, chart=True)))
    pages = ingest.run(fake_engine)
    page = _layout(pages, 1)
    texts = [block["text"] for block in page["blocks"]]
    # Each row is its own line of text, label first, values in column order.
    assert " ".join(HEAD) in texts
    for row in ROWS:
        assert " ".join(row) in texts, texts
    # The caption is not run together with the table.
    assert "Table 4.1 Consolidated income statement (USD thousands)" in texts
    assert any(text.startswith("The income statement below") and text.endswith("fell sharply.") for text in texts)
    # The cell grid and zebra shading are no picture; the bar chart is.
    images = page["images"]
    assert len(images) == 1, images
    assert images[0]["bbox"][1] > 340  # the chart, below the table (y 153-333)
    book = build_book(pages, "Report")
    paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
    assert paragraphs.index(" ".join(ROWS[0])) + 1 == paragraphs.index(" ".join(ROWS[1]))


def test_unruled_table_is_not_a_two_column_page(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf(_page(ruled=False, chart=False)))
    pages = ingest.run(fake_engine)
    texts = [block["text"] for block in _layout(pages, 1)["blocks"]]
    for row in ROWS:
        assert " ".join(row) in texts, texts
    assert not _layout(pages, 1)["images"]


def test_loose_justified_prose_is_not_a_table():
    """Wide word spaces in a few justified lines do not split a paragraph."""
    chars = []
    for n, words in enumerate([["The", "river", "moved", "its", "gravel"], ["bars", "far", "downstream"],
                               ["again", "after", "every", "flood", "of"], ["the", "late", "spring."]]):
        x, top = 72.0, 100 + n * 14
        gap = 6.0 if n % 2 == 0 else 16.0
        for word in words:
            for letter in word:
                chars.append({"text": letter, "x0": x, "x1": x + 5, "top": top, "bottom": top + 10,
                              "size": 10.0, "fontname": "Helvetica"})
                x += 5
            x += gap
    layout = extract_layout(chars, 612, 792, 1)
    assert len(layout["blocks"]) == 1
