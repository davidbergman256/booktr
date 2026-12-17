"""Inline and displayed maths in a digital text layer (corpus 27-math-heavy).

A statistics chapter sets exponents as small raised runs (x², σ², E[X²]),
indices as lowered runs (X₁) and numbered display formulas with an enlarged
∫ whose limits, and fractions whose numerator and denominator, sit on
baselines of their own. With footnotes 1 and 2 on the page every exponent
"2" was linked to footnote 2; without notes exponents were flattened into
plain digits ("x2 + y2 = r2"). The line holding the 17 pt ∫ became a chapter
heading, limits and fraction parts became paragraphs of their own ("∞",
"−∞") or were printed after the equation number, and two indented paragraphs
ran together because the centred formulas pulled the text margin right.
The fixture is hand-written PDF bytes in the standard Times and Symbol fonts.
"""
from __future__ import annotations

import re

from booktr.engine import ingest



def _sup(text: bytes, font: bytes = b"/F1") -> bytes:
    return b" " + font + b" 7.5 Tf 4 Ts (" + text + b") Tj 0 Ts "


def _content() -> bytes:
    out = [
        # Paragraph 1: exponents after italic variables, note 2 after "form."
        b"BT 90 740 Td /F1 11 Tf (Squaring the integral in polar coordinates, where ) Tj /F2 11 Tf (x) Tj"
        + _sup(b"2") + b"/F1 11 Tf ( + ) Tj /F2 11 Tf (y) Tj" + _sup(b"2") + b"/F1 11 Tf ( = ) Tj "
        b"/F2 11 Tf (r) Tj" + _sup(b"2") + b"/F1 11 Tf ( and the) Tj ET",
        b"BT 72 726 Td /F1 11 Tf (area element is r dr, gives an integral that has a closed form.) Tj"
        + _sup(b"2") + b"ET",
        # Paragraph 2 follows at the normal leading, set apart by its indent only.
        b"BT 90 712 Td /F1 11 Tf (Similarly the variance is Var\\(X\\) = E[) Tj /F2 11 Tf (X) Tj" + _sup(b"2")
        + b"/F1 11 Tf (] ) Tj /F3 11 Tf (-) Tj /F1 11 Tf ( \\(E[X]\\)) Tj" + _sup(b"2")
        + b"/F1 11 Tf ( = ) Tj /F3 11 Tf (s) Tj" + _sup(b"2") + b"/F1 11 Tf (, for independent X) Tj "
        b"/F1 7.5 Tf -2.5 Ts (1) Tj 0 Ts /F1 11 Tf ( and the) Tj ET",
        b"BT 72 698 Td /F1 11 Tf (normal law, which leads to the Gaussian integral) Tj" + _sup(b"1") + b"ET",
        # Display (3.2): an enlarged integral with its limits above and below.
        b"BT 266 680 Td /F3 7.5 Tf (\\245) Tj ET",
        b"BT 265 662 Td /F3 17 Tf (\\362) Tj /F2 11 Tf ( e) Tj" + _sup(b"-z2/2", b"/F2")
        + b"/F2 11 Tf ( dz) Tj /F1 11 Tf ( = ) Tj /F3 11 Tf (\\326) Tj /F1 11 Tf (2) Tj /F3 11 Tf (p) Tj "
        b"/F1 11 Tf (.) Tj ET",
        b"BT 519 662 Td /F1 11 Tf (\\(3.2\\)) Tj ET",
        b"BT 263 648 Td /F3 7.5 Tf (-\\245) Tj ET",
        b"BT 90 626 Td /F1 11 Tf (The density of a normal variable with mean ) Tj /F3 11 Tf (m) Tj "
        b"/F1 11 Tf ( and variance ) Tj /F3 11 Tf (s) Tj" + _sup(b"2") + b"/F1 11 Tf ( is given by the) Tj ET",
        b"BT 72 612 Td /F1 11 Tf (formula below.) Tj ET",
        # Display (3.1): a fraction, its numerator and denominator on lines of their own.
        b"BT 251 602 Td /F1 11 Tf (1) Tj ET",
        b"BT 210 594 Td /F2 11 Tf (f) Tj /F1 11 Tf (\\() Tj /F2 11 Tf (x) Tj /F1 11 Tf (\\) =) Tj ET",
        b"BT 272 594 Td /F2 11 Tf (e) Tj /F1 11 Tf ( for all real x.) Tj ET",
        b"BT 519 594 Td /F1 11 Tf (\\(3.1\\)) Tj ET",
        b"BT 240 584 Td /F3 11 Tf (s\\326) Tj /F1 11 Tf (2) Tj /F3 11 Tf (p) Tj ET",
        b"BT 90 560 Td /F1 11 Tf (Both results are used in every later chapter of these notes, where) Tj ET",
        b"BT 72 546 Td /F1 11 Tf (sums of many independent variables are studied and the normal law) Tj ET",
        b"BT 72 532 Td /F1 11 Tf (appears as their limit.) Tj ET",
        # Footnotes 1 and 2.
        b"BT 72 110 Td /F1 8.5 Tf (1 The result is often attributed to Laplace.) Tj ET",
        b"BT 72 99 Td /F1 8.5 Tf (2 The polar substitution works only for radially symmetric integrands.) Tj ET",
    ]
    return b"\n".join(out) + b"\n"


def _pdf() -> bytes:
    content = _content()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << "
        b"/F1 5 0 R /F2 6 0 R /F3 7 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Times-Italic /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Symbol >>",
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


def test_exponents_formulas_and_notes_of_a_math_page(fake_engine, monkeypatch):
    # The glyph reader, not PDFium's line fast path, must get it right.
    monkeypatch.setattr(ingest, "_simple_text", lambda *args, **kwargs: None)
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    blocks = pages[0]["blocks"]
    texts = [b["text"] for b in blocks]
    notes = {note["label"]: note["id"] for note in pages[0]["footnotes"]}
    assert set(notes) == {"1", "2"}
    text = "\n".join(texts)
    # Exponents stay exponents; indices become indices; neither is a note.
    assert "where x² + y² = r² and the" in text
    assert "Var(X) = E[X²] − (E[X])² = σ², for independent X₁ and" in text
    assert "variance σ² is given" in text
    # Each note is cited once, at its own marker.
    assert re.findall(r"\[\[FN:([\w.-]+)\]\]", text) == [notes["2"], notes["1"]]
    assert f"closed form.[[FN:{notes['2']}]]" in text and f"Gaussian integral[[FN:{notes['1']}]]" in text
    # Two indented paragraphs at the normal leading stay two paragraphs.
    assert texts[0].startswith("Squaring") and texts[0].endswith(f"form.[[FN:{notes['2']}]]")
    assert texts[1].startswith("Similarly")
    # Display formulas: one body block each, limits and fraction joined, number last.
    assert all(b["type"] == "paragraph" for b in blocks)
    integral = next(t for t in texts if "(3.2)" in t)
    assert integral == "∫_(−∞)^∞ e^(-z2/2) dz = √2π. (3.2)"
    density = next(t for t in texts if "(3.1)" in t)
    assert density == "f(x) = 1/(σ√2π) e for all real x. (3.1)"
    assert not any(t.strip() in ("∞", "−∞", "1", "σ√2π") for t in texts)
    assert texts.index(integral) == 2 and texts.index(density) == 4 and texts[3].endswith("formula below.")
