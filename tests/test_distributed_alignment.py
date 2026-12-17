"""Word's "Distributed" alignment: every line, the last one too, is stretched
to the measure by extra space after each character (TJ kerning, no space
glyphs). Letters must read as words and one-line paragraphs stay separate."""
from __future__ import annotations

import io

import pdfplumber
import pypdfium2
from pdfminer.fontmetrics import FONT_METRICS

from booktr.engine.document import extract_oriented_layout
from booktr.engine.ingest import _running_margins, _simple_text, _spaced_letters

WIDTHS = FONT_METRICS["Helvetica"][1]
LEFT, MEASURE, SIZE, LEADING, SPACE_AFTER = 72.0, 451.3, 11.0, 13.4, 8.0
STORY = [["The orchard above the village was planted in the spring after the",
          "great flood, when the river had taken the lower fields and the",
          "families needed something that would grow on the slope. It is now",
          "gone."],
         ["For many years the trees were tended by whoever had the time and",
          "the rest of the fruit was pressed for cider in the barn behind the",
          "chapel, where the shop in town would not sell them cheaply to",
          "us."]]
DECISIONS = ["The ditch along the quarry track will be cleared before the end of March.",
             "The Morgan family will repair the north wall with stone from the old barn.",
             "Each member who is able will adopt one row and visit it once a month.",
             "The three newly found varieties will be grafted onto young rootstock.",
             "Fallen timber will be cut, stacked and given to the hall for the winter.",
             "The harvest festival will return to the upper field next September."]


def _pdf(pages: list[bytes]) -> bytes:
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages))).encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(pages)),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for n, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * n))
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


def _distributed(y: float, line: str) -> bytes:
    """One TJ per line, one glyph per string, the same extra after every
    character; spaces are not drawn (only their advance plus the extra)."""
    natural = sum(WIDTHS[ch] for ch in line) * SIZE / 1000
    extra = (MEASURE - natural) / (len(line) - 1)
    parts = []
    for n, ch in enumerate(line):
        if ch == " ":
            continue
        parts.append(b"(%s)" % ch.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1"))
        if n + 1 < len(line):
            shift = extra + (WIDTHS[" "] * SIZE / 1000 + extra if line[n + 1] == " " else 0)
            parts.append(b"%.3f" % (-shift * 1000 / SIZE))
    return b"BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm [%s] TJ ET\n" % (SIZE, LEFT, y, b" ".join(parts))


def _page(paragraphs: list[list[str]]) -> bytes:
    ops, y = [], 760.0
    for paragraph in paragraphs:
        for line in paragraph:
            ops.append(_distributed(y, line))
            y -= LEADING
        y -= SPACE_AFTER
    return b"".join(ops)


def _layouts(data: bytes) -> list[dict]:
    layouts, leadings = [], []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            layout = extract_oriented_layout(page.chars, page.lines, page.width, page.height, number,
                                             page_leadings=leadings)
            if layout.get("leading"):
                leadings.append(layout["leading"])
            layouts.append(layout)
    return layouts


def test_distributed_lines_read_as_words_short_last_lines_included():
    layout = _layouts(_pdf([_page(STORY)]))[0]
    texts = [block["text"] for block in layout["blocks"]]
    assert texts == [" ".join(paragraph) for paragraph in STORY], texts


def test_pdfium_fast_path_hands_spaced_letters_to_the_glyph_reader():
    assert _spaced_letters("T h e d i t c h a l o n g")
    assert not _spaced_letters("He saw a U.S. ship, a b-side, I a k so.")
    data = _pdf([_page(STORY)])
    pdf = pypdfium2.PdfDocument(data)
    try:
        page = pdf[0]
        text_page = page.get_textpage()
        text = text_page.get_text_bounded()
        text_page.close()
        width, height = page.get_size()
        assert _simple_text(page, text, width, height, 1, _running_margins(pdf)) is None
    finally:
        pdf.close()


def test_one_line_paragraphs_with_space_after_stay_separate():
    # Pages 1-2 show the leading (13.4 pt); page 3 steps every baseline by
    # the paragraph gap (21.4 pt) and must not read that as its leading.
    layouts = _layouts(_pdf([_page(STORY), _page(STORY), _page([[d] for d in DECISIONS])]))
    assert [block["text"] for block in layouts[2]["blocks"]] == DECISIONS
    alone = _layouts(_pdf([_page([[d] for d in DECISIONS])]))[0]
    assert len(alone["blocks"]) < len(DECISIONS)  # the page alone cannot tell


def test_uniformly_double_spaced_book_still_wraps_paragraphs():
    # Widely spaced text: earlier pages report their wide leading, so a
    # later page at the same spacing keeps wrapped lines together.
    global LEADING, SPACE_AFTER
    saved, LEADING, SPACE_AFTER = (LEADING, SPACE_AFTER), 20.0, 10.0
    try:
        layouts = _layouts(_pdf([_page(STORY)] * 3))
    finally:
        LEADING, SPACE_AFTER = saved
    assert [block["text"] for block in layouts[2]["blocks"]] == [" ".join(p) for p in STORY]
