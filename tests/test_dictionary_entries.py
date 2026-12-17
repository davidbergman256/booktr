"""Dictionary / glossary pages: three narrow columns of short entries set with
a hanging indent and no space between them, a letter section head, and guide
words ("aback | yaw") in the running head that change on every page."""
from __future__ import annotations

import re

from booktr.engine import ingest
from booktr.engine.segment import build_book
from booktr.engine.typeset import escape_typst

SIZE, LEADING, INDENT = 7.5, 8.8, 7.5
COLUMNS = (42, 222, 402)
MEASURE = 40  # characters of a 168 pt column of 7.5 pt Helvetica

SENSES = [
    "a rope or line that runs from the mast to the deck and is made fast at a cleat",
    "the movement of the sea as it rises and falls with the moon twice a day",
    "an upright post on a quay or pier to which a ship hawser is tied",
    "the amount by which a vessel leans to one side because of cargo or weather",
    "a narrow channel between a sandbank and the shore, marked by a buoy",
    "to fold or roll a sail neatly and tie it to its boom",
    "a sudden strong wind that comes with rain or snow and passes quickly",
]
HEADS = ["aback", "abaft", "abeam", "aboard", "abreast", "adrift", "afloat", "aft", "aground", "ahoy",
         "alee", "aloft", "amidships", "anchor", "astern", "athwart", "awash", "bar", "beam", "bear",
         "bearing", "becalm", "belay", "bell", "berth", "bight", "bilge", "binnacle", "bitt", "block",
         "boat", "bollard", "boom", "bosun", "bow", "bowline", "brail", "bridge", "bulwark", "buoy"]


def _pdf(content: bytes) -> bytes:
    """Hand-written Letter PDF with standard Helvetica and Helvetica-Bold."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [6 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(x: float, y: float, text: str, font: str = "F1", size: float = SIZE) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"BT /%s %g Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % (font.encode(), size, x, y, escaped.encode("latin-1"))


def _entry_lines(n: int) -> tuple[str, list[str]]:
    """The headword and the printed lines of entry n (1-4 lines)."""
    senses = [SENSES[(n + k) % len(SENSES)] for k in range(1 + n % 3)]
    body = "n. " + " ".join(f"{k + 1} {sense}." for k, sense in enumerate(senses)) if len(senses) > 1 \
        else "n. " + senses[0] + "."
    words, lines, line = (HEADS[n] + " " + body).split(), [], ""
    for word in words:
        limit = MEASURE if not lines else MEASURE - 2  # wrapped lines are indented
        if line and len(line) + 1 + len(word) > limit:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return HEADS[n], lines + [line]


def test_three_column_glossary_reads_each_hanging_entry_as_its_own_paragraph(fake_engine):
    content = _text(282, 750, "aback | buoy", "F2", 9) + _text(304, 40, "3", "F1", 9)
    entries: list[tuple[str, str]] = []
    column, y = 0, 715.0
    content += _text(COLUMNS[0] + 70, y - 6, "A", "F2", 20)
    y -= 30
    for n in range(len(HEADS)):
        head, lines = _entry_lines(n)
        if head == "bar":
            if y - LEADING * 3 < 60:
                column, y = column + 1, 715.0
            content += _text(COLUMNS[column] + 70, y - 6, "B", "F2", 20)
            y -= 30
        if y - LEADING * len(lines) < 60:
            column, y = column + 1, 715.0
        x = COLUMNS[column]
        for k, line in enumerate(lines):
            if k == 0:
                content += _text(x, y, head, "F2") + _text(x + 4.6 * len(head), y, line[len(head):])
            else:
                content += _text(x + INDENT, y, line)
            y -= LEADING
        entries.append((head, " ".join(lines)))
    assert column == 2, "the fixture must fill three columns"
    fake_engine.job.source_pdf.write_bytes(_pdf(content))

    pages = ingest.run(fake_engine)
    book = build_book(pages, "test", "en")

    paragraphs = [re.sub(r"\s+", " ", p["text"]).strip() for ch in book["chapters"] for p in ch["paragraphs"]]
    # Every entry is one paragraph of its own, whole and in alphabetical
    # order; no line of a neighbouring column is read into it.
    assert paragraphs == [text for _, text in entries]
    # The letter heads are headings of their own, in order.
    assert [ch["heading"] for ch in book["chapters"] if ch["heading"]] == ["A", "B"]
    # The guide words are page furniture.
    assert not any("|" in p or "buoy" == p for p in paragraphs)


def test_ipa_between_slashes_is_not_hyphenated():
    markup = escape_typst("clew boat /ˈklɛwbəʊt/ (archaic) and/or /path/")
    assert "#text(hyphenate: false)[\\/ˈklɛwbəʊt\\/]; (archaic)" in markup
    # Ordinary slashes stay plain escaped text.
    assert markup.endswith("and\\/or \\/path\\/")
