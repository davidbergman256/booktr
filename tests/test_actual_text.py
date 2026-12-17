"""Stacked Greek and Latin diacritics survive extraction and publication.

Fixture 1: a hand-written page in the style of a LibreOffice/Word export of
a Classics commentary. Every Greek letter, and each Latin vowel carrying a
macron and a breve, is drawn as base glyph plus mark glyphs whose own codes
mean nothing ("a", "`", "^"); the real text is the /Span /ActualText around
them, which is what viewers copy.

Fixture 2: Typst itself prints a cluster with no precomposed glyph ("ō̆") as
a base glyph in an /ActualText span plus a mark glyph whose ToUnicode is the
whole cluster, so PDF text extraction reads it twice. The publication audit
must accept the correctly printed book.
"""
from __future__ import annotations

import unicodedata

import pdfplumber
from booktr.engine import ingest, publication, segment, typeset
from booktr.engine.visibility import reader_page

# Helvetica advance widths (1/1000 em) of the glyphs used below.
WIDTH = {"a": 556, "e": 556, "i": 222, "d": 556, "n": 556, "m": 833, "h": 556, "o": 556,
         "s": 500, "l": 222, "t": 278, "r": 333, "u": 556, "`": 333, "^": 469, "~": 584}

# (ActualText, glyphs drawn): Greek letters are mapped one by one, the vowel
# clusters get an extra mark glyph drawn back over the base.
GREEK = [[("μ", "m"), ("ῆ", "h"), ("ν", "n"), ("ῐ", "i^"), ("ν", "n")],
         [("ᾰ̓́", "a`"), ("ε", "e"), ("ι", "i"), ("δ", "d"), ("ε", "e")],
         [("θ", "t"), ("ε", "e"), ("ᾱ̀", "a~")]]
LATIN = [("Arma virumque can", None), ("ō", "o~"), (", Tr", None), ("ō̆", "o^"),
         ("iae qui primus ab oris.", None)]
PROSE = ["Every reader of Homer begins with the same seven lines, and every commentator",
         "has felt the weight of their first word. We print the proem with its accents."]


def _hex(text: str) -> bytes:
    return b"<FEFF" + unicodedata.normalize("NFD", text).encode("utf-16-be").hex().upper().encode() + b">"


def _cluster(actual: str, glyphs: str) -> bytes:
    """Draw a base glyph, then each mark glyph back over it, inside /ActualText."""
    base = glyphs[0]
    ops = b"/Span <</ActualText %s>> BDC (%s) Tj\n" % (_hex(actual), base.encode())
    for mark in glyphs[1:]:
        ops += b"[%d] TJ (%s) Tj [%d] TJ\n" % (WIDTH[base], mark.encode(), WIDTH[mark] - WIDTH[base])
    return ops + b"EMC\n"


def _page() -> bytes:
    ops = b"BT /F1 11 Tf 72 720 Td 15 TL\n"
    for line in PROSE:
        ops += b"(%s) Tj T*\n" % line.encode()
    for n, word in enumerate(GREEK):
        if n:
            ops += b"( ) Tj\n"
        ops += b"".join(_cluster(actual, glyphs) for actual, glyphs in word)
    ops += b"T*\n"
    for text, glyphs in LATIN:
        ops += _cluster(text, glyphs) if glyphs else b"(%s) Tj\n" % text.encode()
    ops += b"T*\n(%s) Tj\nET\n" % b"A careful reader keeps both languages in view at once."
    return ops


def _pdf(content: bytes) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def test_actual_text_clusters_are_read_as_printed(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf(_page()))

    page, = ingest.run(fake_engine)

    text = _nfc("\n".join(block["text"] for block in page["blocks"]))
    greek = " ".join("".join(actual for actual, _ in word) for word in GREEK)
    latin = "".join(actual for actual, _ in LATIN)
    assert _nfc(greek) in text, text
    assert _nfc(latin) in text, text
    assert "`" not in text and "^" not in text and "~" not in text
    assert " ".join(PROSE) in text


def test_actual_text_spanning_lines_keeps_its_glyphs(tmp_path):
    # A paragraph-wide span is not one glyph cluster: keep the glyph layout.
    content = (b"BT /F1 11 Tf 72 720 Td 15 TL /Span <</ActualText %s>> BDC\n"
               b"(First line of a tagged paragraph.) Tj T* (And its second line.) Tj EMC ET\n"
               % _hex("First line of a tagged paragraph. And its second line."))
    path = tmp_path / "span.pdf"
    path.write_bytes(_pdf(content))
    with pdfplumber.open(path) as pdf:
        chars = reader_page(pdf.pages[0], None, None).chars
        assert "".join(c["text"] for c in chars) == "First line of a tagged paragraph.And its second line."
        assert len({round(c["top"]) for c in chars}) == 2


def test_typst_mark_cluster_without_precomposed_glyph_passes_audit(fake_engine):
    # Typst prints "ō̆" (no precomposed glyph) as an /ActualText base glyph plus
    # a breve whose ToUnicode is the whole cluster: extraction reads "ō̆ō̆".
    job = fake_engine.job
    latin = "Arma virumque canō, Trō̆iae quī prīmŭs ăb ōrīs."
    book = segment.build_book(["Chapter I\n\nThe Aeneid opens with a single sentence that the "
                               "reader should hear aloud.\n\n" + latin], "Aeneid", "en")
    final = {"book-title": "Aeneis", "ch01-h000": "Kapitola I",
             "ch01-p001": "Aeneis začíná jedinou větou, kterou má čtenář slyšet nahlas.",
             "ch01-p002": latin}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir / "export")
    dest = typeset.run(fake_engine)
    with pdfplumber.open(dest) as pdf:
        assert "Trō" in _nfc("".join(p.extract_text() for p in pdf.pages))
    # Only a repeated mark cluster collapses; plain doubled letters still count.
    assert publication._characters("Trō̆ō̆iae") == publication._characters("Trō̆iae")
    assert publication._characters("Trōōiae") != publication._characters("Trōiae")
    assert publication._characters("jää") != publication._characters("jä")
    assert publication._characters("Trŏō̆iae") != publication._characters("Trō̆iae")
