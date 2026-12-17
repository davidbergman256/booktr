"""Footer page numbers on pages with wide (LaTeX, Word) margins.

Word sets the footer's PAGE field in the 12 pt "Footer" style even when the
body text is formatted smaller, and a generous bottom margin puts that number
about 50 pt above the paper edge: inside the band treated as body text. The
bare numbers must still be dropped as page furniture, not read as chapter
headings that cut a paragraph running over the page turn.
"""
from __future__ import annotations

import re

from booktr.engine import ingest
from booktr.engine.segment import build_book

BODY, LEADING, MEASURE = 10, 13.2, 92  # Times-Roman, characters per line

SENTENCES = [
    "The supply boat left me on the rocks with two crates of tinned food and a letter from the harbour master.",
    "Every evening I climbed the hundred and twelve steps to wind the clockwork that kept the great lamp turning.",
    "By December I could tell the hour by the colour of the window and the weather by the gulls on the roof.",
    "There were days when no ship passed at all, and on those days I polished the brass until my hands ached.",
    "The radio from the mainland read the weather twice a day and the names of the ships expected in the channel.",
]


def _pdf(pages: list[bytes]) -> bytes:
    """Hand-written Letter PDF with standard Times-Roman and Times-Bold."""
    count = len(pages)
    kids = b" ".join(b"%d 0 R" % (5 + 2 * k) for k in range(count))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % count,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold >>"]
    for k, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>" % (6 + 2 * k))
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


def _text(x: float, y: float, text: str, font: str = "F1", size: float = BODY) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"BT /%s %g Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % (font.encode(), size, x, y, escaped.encode("latin-1"))


def _wrap(text: str) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        limit = MEASURE - 4 if not lines else MEASURE  # first-line indent
        if line and len(line) + 1 + len(word) > limit:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def test_larger_footer_folios_high_above_the_edge_are_dropped(fake_engine):
    paragraphs = [" ".join(SENTENCES[(n + k) % len(SENTENCES)] for k in range(4)) for n in range(24)]
    headings = {0: "The First Winter", 9: "Visitors", 17: "The Last Night"}
    # Flatten into printed lines, then lay them out on pages whose text
    # block ends 100 pt above the edge; the last line of a page may stop
    # in the middle of a paragraph that goes on overleaf.
    items: list[tuple[str, str]] = []
    for n, text in enumerate(paragraphs):
        if n in headings:
            items.append(("heading", headings[n]))
        for k, line in enumerate(_wrap(text)):
            items.append(("first" if k == 0 else "line", line))
    pages, content, y, folio = [], b"", 720.0, 1
    carried = 0  # pages that open in the middle of a paragraph
    for kind, line in items:
        need = 40 if kind == "heading" else LEADING
        if y - need < 100:
            pages.append(content)
            content, y, folio = b"", 720.0, folio + 1
        if not content:
            # The footer field is drawn first, 12 pt over 10 pt body, its
            # baseline 51 pt above the edge (bottom ~0.94 of the height).
            content = _text(303, 51, str(folio), "F1", 12)
            carried += kind == "line"
        if kind == "heading":
            y -= 12
            content += _text(72, y, line, "F2", 16)
            y -= 28
            continue
        content += _text(90 if kind == "first" else 72, y, line)
        y -= LEADING
    pages.append(content)
    assert len(pages) >= 3 and carried, "the fixture must carry a paragraph over a page turn"
    fake_engine.job.source_pdf.write_bytes(_pdf(pages))

    book = build_book(ingest.run(fake_engine), "test", "en")

    found = [ch["heading"] for ch in book["chapters"] if ch["heading"]]
    texts = [re.sub(r"\s+", " ", p["text"]).strip() for ch in book["chapters"] for p in ch["paragraphs"]]
    assert found == list(headings.values())
    # Every paragraph is whole, including those running over a page turn,
    # and no bare page number is left in the text.
    assert texts == paragraphs
