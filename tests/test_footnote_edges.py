"""Footnote edge cases in native book pages: a note continued under Word's
text-wide continuation rule or pdfTeX's filled footnote rule, Chicago symbol
labels (¶, ‖, doubled forms), Word end-of-document endnotes cited by raised
roman markers on earlier pages, and a printed marker whose note is missing."""
from __future__ import annotations

import re

from booktr.engine import ingest
from booktr.engine.document import _NOTE_START
from booktr.engine.segment import build_book

BODY, NOTE, LEADING = 10, 8, 14


def _pdf(pages: list[bytes]) -> bytes:
    """Hand-written Letter PDF using standard Helvetica with WinAnsi encoding."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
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


def _s(text: str) -> bytes:
    return text.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _line(y: float, text: str, marker: str = "", size: float = BODY, x: float = 54) -> bytes:
    """A text line; `marker` is a raised, smaller note reference after its last word."""
    op = b"BT /F1 %g Tf 1 0 0 1 %g %g Tm (%s) Tj" % (size, x, y, _s(text))
    if marker:
        op += b" /F1 6 Tf 3.5 Ts (%s) Tj 0 Ts" % _s(marker)
    return op + b" ET\n"


def _note(y: float, label: str, text: str, raised: bool = False) -> bytes:
    if raised:  # Word endnote: the label is a raised marker too
        return (b"BT /F1 6 Tf 3 Ts 1 0 0 1 54 %g Tm (%s) Tj 0 Ts /F1 %g Tf ( %s) Tj ET\n"
                % (y, _s(label), NOTE, _s(text)))
    return _line(y, f"{label} {text}", size=NOTE)


def _body(top: float, paragraphs: list[list[tuple[str, str]]]) -> bytes:
    out, y = b"", top
    for lines in paragraphs:
        for n, (text, marker) in enumerate(lines):
            out += _line(y, text, marker, x=54 + (15 if n == 0 else 0))
            y -= LEADING
    return out


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\[\[FN:[\w.-]+\]\]", "", text)).strip()


def _paragraphs(book: dict) -> list[str]:
    return [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]


def test_word_continuation_rule_and_end_of_document_endnotes(fake_engine):
    p1 = [[("The keepers of the northern lights were seldom remembered by name.", "1"),
           ("Their logs survive in county archives, written in a steady hand that", ""),
           ("recorded wind and weather but almost never the keepers themselves.", "")],
          [("Thomas Harrow took charge of the light after his predecessor drowned.", "i"),
           ("Harrow kept the lamp burning for the next twenty-two years without fail.", "")],
          [("In February the supply boat failed to arrive for seven long weeks.", "2"),
           ("By the end the family was living on oatmeal and salted fish alone.", "")]]
    page1 = (_body(720, p1)
             + b"0.5 w 54 140 m 198 140 l S\n"  # Word's short footnote separator
             + _note(128, "1", "County Record Office, Lighthouse Board papers, series LB/4.")
             + _note(118, "2", "Margaret's diary was transcribed by her granddaughter in 1931, and where the")
             + _line(108, "transcription is unclear I have kept the printed reading, and where the", size=NOTE))
    p2 = [[("The Board's inspectors visited twice a year and were satisfied.", "1"),
           ("Their reports praise the lens and say nothing about the keepers.", "")],
          [("The light was automated in 1928, long after the last keepers had gone,", ""),
           ("and the tower has stood empty ever", "")]]
    page2 = (_body(720, p2)
             # Word's continuation separator spans the whole text block.
             + b"0.5 w 54 150 m 558 150 l S\n"
             + _line(138, "transcription and the original disagree I have followed the original.", size=NOTE)
             + _note(126, "1", "Inspection reports survive for every year except 1859."))
    page3 = (_line(720, "since then. Visitors can still see the iron rings in the rock.", "7")
             + _line(706, "Margaret cut a trough there to collect the rain.")
             # End-of-document endnotes right after the last paragraph.
             + b"0.5 w 54 690 m 198 690 l S\n"
             + _note(678, "i", "The Coroner's rolls name the drowned keeper as William Orr.", raised=True))
    fake_engine.job.source_pdf.write_bytes(_pdf([page1, page2, page3]))

    pages = ingest.run(fake_engine)
    book = build_book(pages, "test", "en")

    assert not any(page["warnings"] for page in pages)
    notes = {note["text"]: note for note in book["footnotes"]}
    assert set(notes) == {
        "County Record Office, Lighthouse Board papers, series LB/4.",
        "Margaret's diary was transcribed by her granddaughter in 1931, and where the transcription is "
        "unclear I have kept the printed reading, and where the transcription and the original disagree "
        "I have followed the original.",
        "Inspection reports survive for every year except 1859.",
        "The Coroner's rolls name the drowned keeper as William Orr.",
    }
    endnote = notes["The Coroner's rolls name the drowned keeper as William Orr."]
    assert endnote["label"] == "i"
    paragraphs = _paragraphs(book)
    harrow = next(p for p in paragraphs if p.startswith("Thomas Harrow"))
    assert f"drowned.[[FN:{endnote['id']}]] Harrow kept" in harrow
    assert endnote["id"] in pages[0]["external_footnotes"]
    # The paragraph across the page turn stays one piece of prose; the
    # missing note's printed marker stays as printed.
    assert _plain(paragraphs[-1]) == ("The light was automated in 1928, long after the last keepers had gone, "
                                      "and the tower has stood empty ever since "
                                      "then. Visitors can still see the iron rings in the rock.7 Margaret cut a "
                                      "trough there to collect the rain.")
    body = " ".join(_plain(p) for p in paragraphs)
    assert "disagree" not in body and "Coroner" not in body and "drowned.i" not in body
    for note in book["footnotes"]:
        assert sum(p.count(f"[[FN:{note['id']}]]") for p in paragraphs) == 1


def test_pdftex_filled_rule_continuation_and_symbol_labels(fake_engine):
    p1 = [[("The keepers of the northern lights were seldom remembered by name.", "*"),
           ("Their logs survive in county archives, written in a steady hand.", "")],
          [("Harrow's wife Margaret kept her own diary for twenty long years.", "\u00b6"),
           ("She wrote about the children, the gulls and the winter storms.", "")]]
    page1 = (_body(720, p1)
             + b"54 140 144 0.4 re f\n"  # \footnoterule: a filled rectangle
             + _note(128, "*", "County Record Office, Lighthouse Board papers.")
             + _note(118, "\u00b6", "The diary was transcribed in 1931; the official log gives six weeks,"))
    p2 = [[("The Board's inspectors visited twice a year and were satisfied.", "*"),
           ("Their reports praise the lens and say nothing about the keepers.", "")]]
    page2 = (_body(720, p2)
             + b"54 150 144 0.4 re f\n"
             + _line(138, "not seven, and I have followed the diary throughout.", size=NOTE)
             + _note(126, "*", "Inspection reports survive for every year except 1859."))
    fake_engine.job.source_pdf.write_bytes(_pdf([page1, page2]))

    pages = ingest.run(fake_engine)
    book = build_book(pages, "test", "en")

    assert not any(page["warnings"] for page in pages)
    texts = sorted(note["text"] for note in book["footnotes"])
    assert texts == sorted([
        "County Record Office, Lighthouse Board papers.",
        "The diary was transcribed in 1931; the official log gives six weeks, not seven, and I have "
        "followed the diary throughout.",
        "Inspection reports survive for every year except 1859.",
    ])
    paragraphs = _paragraphs(book)
    diary = next(p for p in paragraphs if p.startswith("Harrow's wife"))
    pilcrow = next(note for note in book["footnotes"] if note["label"] == "\u00b6")
    assert f"years.[[FN:{pilcrow['id']}]] She wrote" in diary
    body = " ".join(_plain(p) for p in paragraphs)
    assert "\u00b6" not in body and "not seven" not in body


def test_chicago_symbol_note_labels():
    for line, label in [("\u2016 Log of the Skerry light, final volume.", "\u2016"),
                        ("\u00b6 St Ninian's churchyard, plot 112.", "\u00b6"),
                        ("** A doubled asterisk note.", "**"),
                        ("\u2020\u2020 A doubled dagger note.", "\u2020\u2020"),
                        ("# Hash-marked note.", "#")]:
        match = _NOTE_START.match(line)
        assert match and match[1] == label, line
    assert not _NOTE_START.match("#hashtag in a small footer")
