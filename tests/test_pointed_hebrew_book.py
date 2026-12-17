"""A book written entirely in pointed Hebrew (niqqud) is read from its text layer.

LibreOffice exports each vowel point as its own glyph without a ToUnicode
entry, inside an /ActualText span holding the whole letter+points cluster.
The undecodable-text gate counted those "(cid:N)" mark glyphs before the
spans were read, so the whole book went to OCR (losing the points, costing
money). Right-to-left paragraphs open with an indent at the RIGHT edge and
end with a short line whose free space is on the LEFT; the LTR-only
paragraph logic moved every boundary by one line. Typst draws some vowel
points as their own /ActualText span whose ink sits over the next letter,
which printed a point (or a whole letter) twice. And the publication audit
read a Czech line that is mostly a Hebrew quotation as a right-to-left line,
refusing a correctly printed book.
"""
from __future__ import annotations

import re
import unicodedata

import pytest

from booktr.engine import ingest, segment, typeset
from booktr.engine.typeset import compile_typ

PARAGRAPHS = [
    "בְּבֹקֶר אֶחָד שֶׁל אָבִיב קָמָה מִיכַל מֻקְדָּם מִן הָרָגִיל. הַשֶּׁמֶשׁ עוֹד לֹא עָלְתָה מֵעַל "
    "הַגַּגּוֹת, וְהַצִּפּוֹרִים כְּבָר שָׁרוּ בַּחָצֵר. מִיכַל לָבְשָׁה אֶת הַשִּׂמְלָה הַכְּחֻלָּה שֶׁלָּהּ "
    "וְרָצָה אֶל הַמִּטְבָּח, כִּי הַיּוֹם הָיָה יוֹם מְיֻחָד: הַיּוֹם הִיא נוֹסַעַת אֶל סָבְתָּא רוּת.",
    "סָבְתָּא רוּת גָּרָה בִּכְפָר קָטָן לְיַד הֶהָרִים, בְּבַיִת לָבָן עִם גַּג אָדֹם. מִסָּבִיב לַבַּיִת "
    "הָיָה גַּן גָּדוֹל, וּבַגַּן גָּדְלוּ עֲצֵי תַּפּוּחִים, שִׂיחֵי וְרָדִים וּשְׁתֵּי שׁוּרוֹת אֲרֻכּוֹת "
    "שֶׁל עַגְבָנִיּוֹת. כָּל קַיִץ בִּלְּתָה מִיכַל שָׁם שָׁבוּעַ שָׁלֵם, וְכָל קַיִץ לָמְדָה מַשֶּׁהוּ חָדָשׁ.",
    "מִיכַל לֹא הֵבִינָה. ״אֲבָל אֵיךְ זֶרַע יָכוֹל לְחַכּוֹת 60 שָׁנָה?״ סָבְתָּא צָחֲקָה. ״לֹא אוֹתוֹ "
    "זֶרַע, מְתוּקָה. כָּל שָׁנָה שָׁמַרְנוּ זְרָעִים מִן הַפֶּרַח הַגָּדוֹל, וְשָׁתַלְנוּ אוֹתָם שׁוּב. "
    "כָּךְ הַפֶּרַח עָבַר מִיָּד לְיָד, מִגַּן לְגַן, עַד שֶׁהִגִּיעַ אֵלַיִךְ.״",
]


def _nfc(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def _blocks(pages) -> list[str]:
    return [_nfc(block["text"]) for page in pages for block in page["blocks"]]


# --- LibreOffice-style export: unmapped point glyphs inside /ActualText ------

SIZE, LEADING, RIGHT, MEASURE, INDENT = 11, 15, 540, 320, 18
LETTER, SPACE = 556, 278  # Helvetica advances of the base glyph "o" and " "


def _hex(text: str) -> bytes:
    return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode() + b">"


def _clusters(word: str) -> list[str]:
    return re.findall(r".[\u0591-\u05c7]*", unicodedata.normalize("NFD", word))


def _width(words: list[str]) -> float:
    return (sum(len(_clusters(w)) * LETTER for w in words) + SPACE * (len(words) - 1)) * SIZE / 1000


def _libreoffice_page() -> bytes:
    """Flush-right, ragged-left paragraphs with a first-line indent on the right.

    Every Hebrew cluster is an /ActualText span around a stand-in letter glyph
    and, for each vowel point, a zero-advance glyph whose code (12) has no
    Unicode mapping, as LibreOffice writes them. Glyphs are drawn in visual
    order (the first word at the right).
    """
    ops = b"BT /F1 %d Tf\n" % SIZE
    y = 760
    for paragraph in PARAGRAPHS:
        lines, line = [], []
        for word in paragraph.split():
            if line and _width(line + [word]) > MEASURE - (INDENT if not lines else 0):
                lines.append(line)
                line = []
            line.append(word)
        lines.append(line)
        assert _width(lines[-1]) < .7 * MEASURE  # a short last line
        for n, words in enumerate(lines):
            right = RIGHT - (INDENT if n == 0 else 0)
            ops += b"1 0 0 1 %.2f %d Tm\n" % (right - _width(words), y)
            for k, word in enumerate(reversed(words)):
                if k:
                    ops += b"( ) Tj\n"
                # A number keeps its own left-to-right digit order.
                for cluster in _clusters(word) if word.isdigit() else reversed(_clusters(word)):
                    marks = len(cluster) - 1
                    ops += b"/Span <</ActualText %s>> BDC (o%s) Tj EMC\n" % (_hex(cluster), b"\\014" * marks)
            y -= LEADING
    return ops + b"ET\n"


def _pdf(content: bytes) -> bytes:
    widths = " ".join(str(LETTER if code == ord("o") else SPACE if code == 32 else 0) for code in range(256))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 0 /LastChar 255 "
               b"/Widths [" + widths.encode() + b"] >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 5 0 R "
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


def test_libreoffice_points_without_unicode_are_read_from_actual_text(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf(_libreoffice_page()))
    pages = ingest.run(fake_engine)
    assert fake_engine.api.calls == []  # no OCR of a perfect text layer
    assert _blocks(pages) == [_nfc(p) for p in PARAGRAPHS]


# --- Typst export: points as separate spans, paragraphs indented on the right


@pytest.mark.parametrize("justify", [False, True])
def test_typst_pointed_paragraphs_keep_boundaries_and_points(fake_engine, justify):
    source = fake_engine.job.dir / "hebrew.typ"
    source.write_text('#set page(paper: "a5", margin: 18mm)\n'
                      '#set text(font: "Libertinus Serif", size: 11pt, lang: "he", dir: rtl, fallback: false)\n'
                      f'#set par(justify: {str(justify).lower()}, first-line-indent: 1.5em, spacing: 0.5em)\n'
                      + "\n\n".join(PARAGRAPHS) + "\n", encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.calls == []
    assert _blocks(pages) == [_nfc(p) for p in PARAGRAPHS]


def test_czech_entries_that_keep_hebrew_with_a_number_pass_the_audit(fake_engine):
    """The Czech book is typeset left to right, even a line that is mostly Hebrew."""
    job = fake_engine.job
    book = segment.build_book(["\n\n".join(f"Paragraph {n}." for n in range(len(PARAGRAPHS)))],
                              "Book", "he")
    ids = [p["id"] for ch in book["chapters"] for p in ch["paragraphs"]]
    final = {"book-title": "Kniha", **{ident: f"CZ: {text}" for ident, text in zip(ids, PARAGRAPHS)}}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir)
    typeset.run(fake_engine)  # raises BookTrError when the audit misreads it
