"""A text layer that does not decode to the printed words must be OCR'd.

Print drivers often embed renumbered font subsets without a /ToUnicode CMap.
The page looks like ordinary prose, but every extractor returns glyph codes:
'(cid:N)' placeholders, control characters or letter salad. Translating that
text produced a "successful" book of gibberish or a late typesetting failure.
"""
from __future__ import annotations

import json
import string

import pytest

from booktr.engine import ingest
from booktr.engine.segment import build_book
from booktr.engine.typeset import compile_typ

PROSE = [
    "The lighthouse at Gull Point had been dark for eleven years when Margaret first",
    "climbed its spiral stair. Rust had eaten the railings, and the great lens lay under",
    "a canvas sheet that smelled of salt, tar and long neglect. She had come north with",
    "two suitcases, a box of seed packets and a letter from the harbour board promising",
    "a modest salary, a cottage with a sound roof and all the firewood she could gather.",
    "The village children watched her from the sea wall each morning and every evening.",
]
OCR_RESPONSE = json.dumps({"blocks": [{"type": "paragraph", "text": "Prose recovered from the page image.",
                                       "bbox": [100, 100, 900, 300]}],
                           "footnotes": [], "figures": []})


CODE_PROSE = [
    "To find the button, call getElementById and then addEventListener on the result.",
    "The handler reads innerHTML, calls querySelector, and stores JSON in localStorage.",
    "In Java the StringBuilder class, the toString method and parseInt behave the same.",
    "Use setTimeout to wait, then call useState or useEffect inside the React component.",
    "The ArrayList and HashMap types and the getClass method appear in every example.",
    "Readers who know JavaScript will recognize these names from their own programs.",
]


def _type3_pdf(path, permuted: bool, prose=PROSE) -> None:
    """Hand-written PDF with a Type3 font and no /ToUnicode CMap.

    With ``permuted`` the glyph codes are renumbered across the alphabet, as
    in a re-encoded subset: every extractor then reads letter salad.
    """
    letters = string.ascii_lowercase + string.ascii_uppercase
    codes = {letter: letters[(i * 7 + 3) % 52] if permuted else letter for i, letter in enumerate(letters)}
    names = {ord(" "): "space", ord("."): "period", ord(","): "comma"}
    names.update({ord(letter): letter for letter in letters})
    first, last = 32, 122
    differences = " ".join(f"{code} /{names[code]}" for code in sorted(names))
    lines = "\n".join(f"1 0 0 1 60 {760 - 22 * n} Tm ({''.join(codes.get(c, c) for c in line)}) Tj"
                      for n, line in enumerate(prose))
    content = f"BT /F1 11 Tf\n{lines}\nET".encode("ascii")
    glyph = b"500 0 0 0 450 600 d1 50 0 400 600 re f"
    procs = " ".join(f"/{name} 6 0 R" for name in sorted(set(names.values())))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        (f"<< /Type /Font /Subtype /Type3 /FontBBox [0 0 500 600] /FontMatrix [0.001 0 0 0.001 0 0] "
         f"/FirstChar {first} /LastChar {last} /Widths [{' '.join(['500'] * (last - first + 1))}] "
         f"/Encoding << /Type /Encoding /Differences [{differences}] >> /CharProcs << {procs} >> >>").encode(),
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(glyph), glyph),
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    data += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(data))


def _typst_book(fake_engine, *, strip_tounicode: bool) -> None:
    directory = fake_engine.job.dir
    source = directory / "book.typ"
    body = " ".join(PROSE)
    source.write_text(f'#set page(paper: "a5", margin: 18mm)\n= The Keeper\n{body}\n\n{body}\n'
                      f'#pagebreak()\n{body}\n\n{body}\n', encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)
    if strip_tounicode:
        data = fake_engine.job.source_pdf.read_bytes()
        assert b"/ToUnicode" in data
        # Same length, so the cross-reference offsets stay valid.
        fake_engine.job.source_pdf.write_bytes(data.replace(b"/ToUnicode", b"/ToUnicodX"))


def _body(pages) -> str:
    book = build_book(pages, "Book")
    return "\n".join(p["text"] for ch in book["chapters"] for p in ch["paragraphs"])


@pytest.mark.parametrize("strip", [True, False])
def test_identity_font_without_tounicode_is_ocrd_not_translated(fake_engine, strip):
    fake_engine.api.ocr_text = OCR_RESPONSE
    _typst_book(fake_engine, strip_tounicode=strip)
    pages = ingest.run(fake_engine)
    body = _body(pages)
    if strip:
        assert fake_engine.api.call_count("OCR") == len(pages) == 2
        assert body.count("Prose recovered from the page image.") == 2
        assert "(cid:" not in body and not any(ord(c) < 32 and c not in "\n\t" for c in body)
        assert all(not p.get("source_text") for p in pages)
    else:
        assert fake_engine.api.call_count("OCR") == 0
        assert "The lighthouse at Gull Point" in body


@pytest.mark.parametrize("permuted", [True, False])
def test_letter_salad_from_renumbered_subset_is_ocrd(fake_engine, permuted):
    fake_engine.api.ocr_text = OCR_RESPONSE
    _type3_pdf(fake_engine.job.source_pdf, permuted)
    pages = ingest.run(fake_engine)
    body = _body(pages)
    if permuted:
        assert fake_engine.api.call_count("OCR") == 1
        assert body == "Prose recovered from the page image."
    else:
        assert fake_engine.api.call_count("OCR") == 0
        assert "The lighthouse at Gull Point" in body


def test_camel_case_code_names_in_opaque_font_stay_native(fake_engine):
    """Identifiers like getElementById are real words, not renumbered glyphs."""
    fake_engine.api.ocr_text = OCR_RESPONSE
    _type3_pdf(fake_engine.job.source_pdf, False, CODE_PROSE)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    assert "getElementById" in _body(pages)
