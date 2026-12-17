"""Pull quotes, margin notes and sidebars set beside the body in another size.

Their baselines interleave with the body's (and now and then nearly
coincide), so read row by row the box's letters landed in the body lines as
raised "superscripts" and its words between body words: the manuscript and
the Czech book printed letter salad and cut body paragraphs line by line.
The box is read on its own, after the paragraph it stands beside, and the
body paragraphs stay whole.
"""
from __future__ import annotations

import re

from booktr.engine import ingest
from booktr.engine.segment import build_book

# Courier: every glyph is 0.6 em wide, so wrapping by characters is exact.
EM = .6


def _pdf(pages: list[bytes]) -> bytes:
    """Hand-written Letter PDF using the standard Courier font."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"]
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


def _text(x: float, y: float, text: str, size: float) -> bytes:
    return b"BT /F1 %g Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % (size, x, y, text.encode("ascii"))


def _wrap(text: str, chars: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > chars:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line]


def _body(x: float, top: float, paragraphs: list[str], width_at, size=10.0, pitch=12.5) -> bytes:
    """Body text from baseline ``top`` down; width_at(y) -> characters per line."""
    out, y = b"", top
    for paragraph in paragraphs:
        words, line = paragraph.split(), ""
        while words:
            trial = f"{line} {words[0]}".strip()
            if line and len(trial) > width_at(y):
                out += _text(x, y, line, size)
                y -= pitch
                line = ""
                continue
            line = trial
            words.pop(0)
        out += _text(x, y, line, size)
        y -= pitch + 8  # space after a paragraph
    return out


def _prose(name: str, sentences: int) -> str:
    return " ".join(f"On the {name} roof number {n} the keepers moved their hives away from the windy parapet."
                    for n in range(sentences))


def _paragraphs(pages) -> list[str]:
    book = build_book(pages, "test", "en")
    texts = [p["text"].strip() for ch in book["chapters"] for p in ch["paragraphs"]]
    # The narrower lines beside the box are prose, not verse set line by line.
    assert not any("\n" in text for text in texts), texts
    return [re.sub(r"\s+", " ", text) for text in texts]


def test_pull_quote_beside_wrapped_body_is_its_own_unit(fake_engine):
    quote = "A roof is a harsh place for a hive, and the keeper must learn it hour by hour."
    body = [_prose("north", 3), _prose("south", 6), _prose("east", 3)]
    quote_lines = _wrap(quote, 21)
    # The 14 pt quote (17 pt pitch) sits at the right; the 10 pt body
    # (12.5 pt pitch) wraps around it in 40-character lines.
    top, bottom = 590, 590 - 17 * (len(quote_lines) - 1)
    page = (_text(72, 720, "Rooftop Hives", 16)
            + _body(72, 690, body, lambda y: 40 if bottom - 12 <= y <= top + 14 else 70)
            + b"".join(_text(340, top - 17 * n, line, 14) for n, line in enumerate(quote_lines)))
    fake_engine.job.source_pdf.write_bytes(_pdf([page]))

    paragraphs = _paragraphs(ingest.run(fake_engine))

    assert not any("^" in p for p in paragraphs), paragraphs
    assert paragraphs == [body[0], body[1], quote, body[2]]


def test_margin_notes_in_smaller_type_stay_out_of_body_lines(fake_engine):
    notes = ["super: A box of frames placed above the brood nest where bees store surplus honey.",
             "parapet: A low wall along the edge of a roof, often the only windbreak up there."]
    body = [_prose("north", 4), _prose("south", 5), _prose("east", 4)]
    # The body starts at 28% of the page width, left of where a two-column
    # gutter is looked for.
    out = _text(40, 720, "Rooftop Hives", 16) + _body(170, 690, body, lambda y: 55)
    # 7 pt notes at an 8.5 pt pitch in the left margin; each opens on a body baseline.
    for start, note in zip((665, 540), notes):
        out += b"".join(_text(40, start - 8.5 * n, line, 7) for n, line in enumerate(_wrap(note, 26)))
    fake_engine.job.source_pdf.write_bytes(_pdf([out]))

    paragraphs = _paragraphs(ingest.run(fake_engine))

    assert not any("^" in p for p in paragraphs), paragraphs
    for text in body + notes:
        assert text in paragraphs, text[:50]
    assert [p for p in paragraphs if p in body] == body


def test_smaller_sidebar_column_does_not_continue_the_body(fake_engine):
    """A sidebar read as a column of its own starts a new block although the
    body's last line runs to the full measure."""
    body = [_prose("north", 4), _prose("south", 4), "Above all the keepers who last are the ones who share."
            " A jar of honey labelled with the street does more good than any talk of bees."]
    sidebar = ["City honey is usually darker and more strongly flavoured than honey from farmland.",
               "Tests in several cities have found it no more polluted than rural honey."]
    out = _text(72, 720, "Rooftop Hives", 16) + _body(72, 690, body, lambda y: 45)
    y = 680
    out += _text(380, y, "A note on honey", 9.5)
    for text in sidebar:
        for line in _wrap(text, 30):
            y -= 10
            out += _text(380, y, line, 8)
        y -= 6
    fake_engine.job.source_pdf.write_bytes(_pdf([out]))

    paragraphs = _paragraphs(ingest.run(fake_engine))

    assert body[2] in paragraphs
    assert not any("City honey" in p for p in paragraphs if p.startswith("Above all"))
