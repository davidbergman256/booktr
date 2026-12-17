"""A sentence running through an applied redaction stays one paragraph
(corpus FA11-incremental-update-history).

Acrobat's "Apply Redactions" removes the words and paints a black box where
they were. When the redacted name wraps, one box ends a line and the next
covers the start of the following line: the text after it begins well right
of the margin, which read as a first-line indent, so the sentence was cut in
two separately translated paragraphs. The fixture is hand-written PDF bytes
(Helvetica metrics from pdfminer) with the boxes drawn as MuPDF draws them
(``m l l l h f``) and as ``re f``.
"""
from pdfminer.fontmetrics import FONT_METRICS

from booktr.engine import ingest

WIDTHS = FONT_METRICS["Helvetica"][1]
SIZE, LEADING, LEFT, RIGHT = 11, 14, 72, 540
# (x, text, box before the text, box after the text)
LINES = [
    (90, "In January the great tide came over the sea wall in the night, and my", None, None),
    (72, "grandmother woke to water on the stairs, and it was my uncle", None, "end"),
    (121, "who rowed down the lane at dawn to fetch her and the dog out of the", (72, 118), None),
    (72, "house through the bedroom window before the water reached the roof.", None, None),
    (133, "returned in the spring and dug the garden over again, though the", (90, 130), None),
    (72, "salt kept the vegetable beds bare for two summers after the flood.", None, None),
    (90, "When the water went down the cottage was ruined to the height of the", None, None),
    (72, "mantelpiece, and the letters survived only because they lived upstairs.", None, None),
]


def _width(text: str) -> float:
    return sum(WIDTHS.get(ch, 556) for ch in text) * SIZE / 1000


def _box(x0: float, x1: float, baseline: float, as_path: bool) -> bytes:
    y0, y1 = baseline - 3, baseline + 9
    if as_path:  # MuPDF's apply_redactions
        return b"0 0 0 rg %.2f %.2f m %.2f %.2f l %.2f %.2f l %.2f %.2f l h f\n" % (
            x0, y0, x1, y0, x1, y1, x0, y1)
    return b"0 g %.2f %.2f %.2f %.2f re f\n" % (x0, y0, x1 - x0, y1 - y0)


def _pdf() -> bytes:
    content = b"BT /F1 16 Tf 72 740 Td (Chapter Two: The Great Tide) Tj ET\n"
    boxes = b""
    for n, (x, text, before, after) in enumerate(LINES):
        baseline = 700 - n * LEADING
        content += b"BT /F1 %d Tf %d %d Td (%s) Tj ET\n" % (SIZE, x, baseline, text.encode("latin-1"))
        if before:
            boxes += _box(*before, baseline, as_path=n % 2 == 0)
        if after:
            end = x + _width(text) + 3
            boxes += _box(end, RIGHT, baseline, as_path=True)
    content += boxes
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _paragraphs(pages: list[dict]) -> list[str]:
    return [" ".join(block["text"].split()) for page in pages for block in page["blocks"]
            if block["type"] == "paragraph"]


def test_sentence_through_wrapped_redaction_stays_one_paragraph(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    paragraphs = _paragraphs(ingest.run(fake_engine))

    assert fake_engine.api.calls == []
    assert any(p.startswith("In January the great tide") and "it was my uncle who rowed down the lane" in p
               and p.endswith("before the water reached the roof.") for p in paragraphs), paragraphs
    assert not any(p.startswith("who rowed") for p in paragraphs), paragraphs


def test_redacted_first_word_of_indented_paragraph_still_opens_it(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    paragraphs = _paragraphs(ingest.run(fake_engine))

    # The box sits at the paragraph indent: the line after it opens a paragraph.
    assert any(p.startswith("returned in the spring") and p.endswith("two summers after the flood.")
               for p in paragraphs), paragraphs
    assert any(p.startswith("When the water went down") for p in paragraphs), paragraphs
