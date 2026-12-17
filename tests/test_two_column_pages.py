"""Two-column academic pages: columns sharing one baseline grid are read one
column at a time, with full-width title/abstract/caption bands, column
footnotes and running headers whose folio alternates sides."""
from __future__ import annotations

import re

from booktr.engine import ingest
from booktr.engine.document import margin_key
from booktr.engine.segment import build_book

LEFT, RIGHT, LEADING = 54, 315, 12


def _pdf(pages: list[bytes]) -> bytes:
    """Hand-written Letter PDF using the standard Helvetica font."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % len(objects))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(x: float, y: float, text: str, size: float = 9, marker: str = "") -> bytes:
    op = b"BT /F1 %g Tf 1 0 0 1 %g %g Tm (%s) Tj" % (size, x, y, text.encode("ascii"))
    if marker:  # a raised, smaller note reference after the line's last word
        op += b" /F1 6 Tf 3.5 Ts (%s) Tj 0 Ts" % marker.encode("ascii")
    return op + b" ET\n"


def _wrap(words: list[str], width: int = 60) -> list[str]:
    lines, line = [], ""
    for word in words:
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def _paragraph(name: str, sentences: int) -> list[str]:
    words = []
    for n in range(sentences):
        words += f"In survey {name}{n} the braided river moved its gravel bars downstream again.".split()
    return _wrap(words)


def _column(x: float, top: float, paragraphs: list[list[str]], markers: dict[int, str] | None = None) -> bytes:
    out, y, row = b"", top, 0
    for lines in paragraphs:
        for n, line in enumerate(lines):
            out += _text(x + (12 if n == 0 else 0), y, line, marker=(markers or {}).get(row, ""))
            y -= LEADING
            row += 1
    return out


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\[\[FN:[\w.-]+\]\]", "", text)).strip()


def test_two_column_paper_is_read_column_by_column(fake_engine):
    a, b, c, d, e = (_paragraph(name, 4) for name in "ABCDE")
    c.append("and at the last survey the bars kept migrating")  # C runs onto page 2
    c_end = ["upstream of the gauge, as the flood receded."]
    # Column footnote printed on the same baselines as right-column prose.
    note = ["1 Surveys in 2020 were delayed by six", "weeks because of access restrictions."]
    abstract = ["Abstract Braided rivers rework their beds during floods, yet the timing of bar migration",
                "relative to sediment pulses remains poorly constrained in the alpine valleys we surveyed."]
    left_rows = len(a)
    page1 = (_text(LEFT, 760, "1   Journal of Tests 4 (2023) 1-3", 8)
             + _text(90, 715, "Sediment Pulses and Bar Migration in a", 16)
             + _text(150, 697, "Braided Alpine River", 16)
             + _text(LEFT, 670, abstract[0]) + _text(LEFT, 658, abstract[1])
             + _column(LEFT, 620, [a], {2: "1"})
             + b"0.5 w 54 %d m 126 %d l S\n" % (620 - LEADING * left_rows - 4, 620 - LEADING * left_rows - 4)
             + _text(LEFT, 620 - LEADING * (left_rows + 1), note[0], 7)
             + _text(LEFT, 620 - LEADING * (left_rows + 2), note[1], 7)
             + _column(RIGHT, 620, [b, c]))
    page2 = (_text(380, 760, "Journal of Tests 4 (2023) 1-3   2", 8)
             + _text(LEFT, 715, "Fig. 1. Bar-front migration distance against excess shear stress "
                                "for the twelve survey intervals.", 8)
             + _text(LEFT, 690, c_end[0])  # C continues, unindented, below the caption
             + _column(LEFT, 690 - LEADING, [d])
             + _column(RIGHT, 690, [e]))
    page3 = (_text(LEFT, 760, "3   Journal of Tests 4 (2023) 1-3", 8)
             + _column(LEFT, 690, [_paragraph("F", 3)])
             + _column(RIGHT, 690, [_paragraph("G", 3)]))
    fake_engine.job.source_pdf.write_bytes(_pdf([page1, page2, page3]))

    pages = ingest.run(fake_engine)
    book = build_book(pages, "test", "en")

    assert [ch["heading"] for ch in book["chapters"] if ch["heading"]] == [
        "Sediment Pulses and Bar Migration in a Braided Alpine River"]
    paragraphs = [_flat(p["text"]) for ch in book["chapters"] for p in ch["paragraphs"]]
    expected = [" ".join(abstract), " ".join(a), " ".join(b), " ".join(c + c_end), " ".join(d), " ".join(e),
                " ".join(_paragraph("F", 3)), " ".join(_paragraph("G", 3))]
    for text in expected:
        assert text in paragraphs, text[:60]
    # The caption stays a separate entry after the paragraph flowing around it.
    caption = next(n for n, p in enumerate(paragraphs) if p.startswith("Fig. 1."))
    assert paragraphs.index(" ".join(c + c_end)) < caption < paragraphs.index(" ".join(d))
    assert not any("Journal of Tests" in p for p in paragraphs)
    [footnote] = book["footnotes"]
    assert footnote["text"] == "Surveys in 2020 were delayed by six weeks because of access restrictions."
    anchored = next(p["text"] for ch in book["chapters"] for p in ch["paragraphs"] if "[[FN:" in p["text"])
    assert _flat(anchored) == " ".join(a)
    assert not any(page["warnings"] for page in pages)


def test_running_header_key_ignores_alternating_folio():
    even = "113   I. Lindqvist et al. / Journal of Fluvial Geomorphology 41 (2023) 112-131"
    odd = "I. Lindqvist et al. / Journal of Fluvial Geomorphology 41 (2023) 112-131   114"
    assert margin_key(even) == margin_key(odd)
    assert margin_key("12") == "#"


def test_short_chapter_label_stays_its_own_heading(fake_engine):
    """Only a wrapped title joins the heading line above; a label does not."""
    body = _column(72, 600, [_wrap(("The keeper climbed the stair to the lamp room again. " * 8).split(), 90)])
    page = (_text(72, 700, "CHAPTER ONE", 16) + _text(72, 680, "The Lamp at Hollow Point", 16) + body)
    fake_engine.job.source_pdf.write_bytes(_pdf([page]))

    book = build_book(ingest.run(fake_engine), "test", "en")

    assert [ch["heading"] for ch in book["chapters"] if ch["heading"]] == [
        "CHAPTER ONE", "The Lamp at Hollow Point"]
