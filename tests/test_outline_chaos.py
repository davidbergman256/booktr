"""Chaotic navigation metadata and heading-dense manuals.

A Word export left behind by a bookmark plugin carries cyclic link actions;
its FAQ chapter puts long questions above one-line answers that start with a
number; a heading sits above nearly every paragraph. None of this may refuse
the book, invent footnotes or print a near-empty page per heading.
"""
from __future__ import annotations

from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import pytest

from booktr.engine import ingest
from booktr.engine.typeset import compile_typ, render_typ

QUESTIONS = [
    ("How long does the router keep the history of devices that connected",
     "to the guest network while I was away on holiday?",
     "24 hours, after which the list is cleared automatically."),
    ("What happens when somebody types the wrong administrator password",
     "several times in a row on the sign-in page of the router?",
     "3 failed attempts lock the sign-in page for fifteen minutes."),
    ("Which wireless band should I choose for an old laptop that keeps",
     "losing the connection in the back bedroom of the house?",
     "The lower band reaches further through walls, so try it first."),
    ("How many devices can be connected to the router at the same time",
     "before it becomes noticeably slower for everybody at home?",
     "64 devices are supported, but streaming slows down before that."),
    ("What does it mean when the status light on the front of the router",
     "slowly pulses orange instead of shining white as it usually does?",
     "The router has lost the internet connection and keeps trying."),
    ("Why does my smart television stop finding the router every time",
     "the power comes back after a short outage in the evening?",
     "10 minutes is how long the router needs to start all radios."),
    ("How often does the router look for new firmware and does it install",
     "the updates without asking me first or waiting for the night?",
     "7 days pass between checks, and updates install at night only."),
    ("Where can I find the address of the router if my computer does not",
     "open the sign-in page automatically when I plug in the cable?",
     "192 is the first number of the default address on the leaflet."),
    ("Will the guest network still work if I switch off the main wireless",
     "network for the night so that the children can get some sleep?",
     "No, both networks share the same radios and switch off together."),
]


def _line(x: float, y: float, text: str, size: float) -> bytes:
    return b"BT /F1 %g Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % (size, x, y, text.encode("ascii"))


def _pdf() -> bytes:
    """Hand-written Letter PDF: a contents page with a cyclic link action
    chain and a broken "Footnote" link, then a heading-dense FAQ page."""
    contents = _line(72, 700, "Contents", 16) + b"".join(
        _line(72, 660 - 20 * n, f"{n + 1} Chapter about router setting number {n + 1}", 11) for n in range(5))
    contents += _line(72, 520, "Every setting is explained on the following pages of this short manual.", 11)
    faq, y = b"", 740.0
    for first, second, answer in QUESTIONS:
        faq += _line(72, y, first, 14) + _line(72, y - 17, second, 14)
        faq += _line(72, y - 37, answer, 11)
        y -= 72
    streams = [contents, faq]
    # 1 catalog, 2 pages, 3 font, 4/5 page 1 stream/page, 6/7 page 2,
    # 8 GoTo action whose /Next chain loops back to itself, 9/10 links,
    # 11 an outline whose items point at each other.
    objects = [b"<< /Type /Catalog /Pages 2 0 R /Outlines 11 0 R >>",
               b"<< /Type /Pages /Kids [5 0 R 7 0 R] /Count 2 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for n, content in enumerate(streams):
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        annots = b" /Annots [9 0 R 10 0 R]" if n == 0 else b""
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >>%s >>" % (len(objects), annots))
    objects.append(b"<< /S /GoTo /D [7 0 R /XYZ null null null] /Next [8 0 R] >>")
    objects.append(b"<< /Type /Annot /Subtype /Link /Rect [72 655 300 670] /Border [0 0 0] /A 8 0 R >>")
    objects.append(b"<< /Type /Annot /Subtype /Link /Rect [72 635 300 650] /Border [0 0 0] "
                   b"/Contents (Footnote 1) /Dest [12 0 R /XYZ 0 0 null] >>")
    objects.append(b"<< /Type /Outlines /First 12 0 R /Last 12 0 R /Count 1 >>")
    objects.append(b"<< /Title (Loop) /Parent 11 0 R /Next 12 0 R /Prev 12 0 R /First 11 0 R "
                   b"/Dest [7 0 R /Fit] >>")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _texts(page):
    return [(block["type"], " ".join(block["text"].split())) for block in page["blocks"]]


def test_cyclic_link_actions_are_ignored_not_a_damaged_pdf(tmp_path):
    path = tmp_path / "links.pdf"
    path.write_bytes(_pdf())
    with pdfplumber.open(path) as pdf:
        # The fixture really trips pdfplumber's recursive resolver.
        with pytest.raises(Exception):
            pdf.pages[0].annots
    with pdfplumber.open(path) as pdf:
        annotations = ingest._note_annotations(pdf)
    links = annotations[0]
    assert len(links) == 2
    assert all(link["data"].get("Subtype").name == "Link" for link in links)
    # The cyclic action chain is not followed; the link rectangle stays.
    assert "Next" not in links[0]["data"].get("A", {}) and links[0]["x0"] == pytest.approx(72)
    assert not any("note_id" in link or "footnote_id" in link for link in links)


def test_heading_dense_faq_with_cyclic_links_is_read_without_invented_notes(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    assert fake_engine.api.calls == []
    assert "Contents" in [text for _, text in _texts(pages[0])]
    faq = pages[1]
    assert faq["footnotes"] == [] and not faq.get("warnings")
    expected = []
    for first, second, answer in QUESTIONS:
        # A question wrapped onto two lines stays one heading, followed by
        # its answer as body text, even where the answer starts with a number.
        expected += [("heading", f"{first} {second}"), ("paragraph", answer)]
    assert _texts(faq) == expected


def _book(sections: int, paragraph: str) -> dict:
    chapters = [{"id": f"ch{n:02d}", "heading": f"{n}.1 Section heading number {n}",
                 "paragraphs": [{"id": f"ch{n:02d}-p001", "text": paragraph}]} for n in range(1, sections + 1)]
    return {"title": "Manual", "chapters": chapters}


def _final(book: dict) -> dict:
    final = {"book-title": "Příručka"}
    for ch in book["chapters"]:
        final[f"{ch['id']}-h000"] = "Oddíl " + ch["heading"]
        for p in ch["paragraphs"]:
            final[p["id"]] = "Krátký odstavec s návodem, jak nastavit směrovač doma. " * (len(p["text"]) // 60 + 1)
    return final


def _preamble() -> str:
    path = Path(ingest.__file__).resolve().parent.parent / "assets" / "book.typ"
    return path.read_text(encoding="utf-8").replace("{{PAPER}}", "a4").replace("{{FONT_SIZE}}", "14")


def test_short_sections_do_not_each_start_a_page(tmp_path):
    book = _book(14, "Open the web interface, press Save and wait until the status light stops blinking. " * 3)
    source = render_typ(book, _final(book), _preamble())
    headings = [line for line in source.splitlines() if line.startswith("=")]
    assert len(headings) == 14
    assert headings[0].startswith("= ") and all(h.startswith("== ") for h in headings[1:])
    typ = tmp_path / "book.typ"
    typ.write_text(source, encoding="utf-8")
    out = tmp_path / "book.pdf"
    compile_typ(typ, out)
    with pdfium.PdfDocument(str(out)) as pdf:
        # Title page plus a few pages of running sections, not one per heading.
        assert len(pdf) <= 6


def test_chapters_of_ordinary_length_still_start_a_page():
    book = _book(8, "The river moved its gravel bars downstream again that year. " * 40)
    source = render_typ(book, _final(book), _preamble())
    headings = [line for line in source.splitlines() if line.startswith("=")]
    assert len(headings) == 8 and all(h.startswith("= ") for h in headings)
