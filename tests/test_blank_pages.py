"""PDFs with nothing to translate are refused for good (corpus 20-blank-pages).

An empty Word document exported to PDF still prints its footer: lowercase roman
front-matter folios (i, ii, iii, iv in alternating corners) or Word's
"Page 1 of 2" field. Those used to become a "Czech book" of chapter headings or
paragraphs ("CZ: i", "CZ: Page 1 of 2") reported as success, after paid
translation calls. Every no-text refusal was also left 'running', so it was
offered for resuming on every start. The fixtures are hand-written PDF bytes.
"""
import pytest

from booktr.engine import Engine, ingest
from booktr.engine.document import is_folio
from booktr.engine.segment import build_book
from booktr.errors import BookTrError
from booktr.state import Job, list_unfinished
from mock_api import MockApi

A4 = (595.28, 841.89)
PROSE = ["The rain had not stopped for three days, and the river was already over the",
         "lower meadow when the miller's daughter finally walked down to look at it."]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _footer(label: str, x: float) -> bytes:
    # Word writes an empty first paragraph as a single space, then the footer.
    return (b"BT /F1 11 Tf 72 759.89 Td ( ) Tj ET\n"
            b"BT /F1 11 Tf %.2f 35.4 Td (" % x + _escape(label) + b") Tj ET")


def _write(contents: list[bytes]) -> bytes:
    count = len(contents)
    kids = b" ".join(b"%d 0 R" % (4 + 2 * n) for n in range(count))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % count,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for n, content in enumerate(contents):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (*A4, 5 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _roman_front_matter(prose: bool = False) -> bytes:
    pages = []
    for n, label in enumerate(["i", "ii", "iii", "iv"]):
        # Mirrored footers: odd pages right, even pages left.
        content = _footer(label, 520.75 if n % 2 == 0 else 72)
        if prose:
            content += b"\nBT /F1 11 Tf 14 TL 72 700 Td" + b"".join(
                b" (" + _escape(line) + b") '" for line in PROSE) + b" ET"
        pages.append(content)
    return _write(pages)


def _page_x_of_y() -> bytes:
    return _write([_footer(f"Page {n} of 2", 272.95) for n in (1, 2)])


class _NoTranslation(MockApi):
    def complete(self, model, system, user, *args, **kwargs):
        tag = system.split("]", 1)[0].lstrip("[")
        assert tag in ("LANG", "OCR"), f"paid {tag} call for a PDF with nothing to translate"
        return super().complete(model, system, user, *args, **kwargs)


def test_page_numbers_alone_are_folios():
    for text in ("7", "i", "xiv", "iv", "Page 1 of 2", "page 12", "- 7 -", "– iv –", "12 / 300", "Strana 3 z 10"):
        assert is_folio(text), text
    for text in ("IV", "I", "Page", "ivy", "a", "Chapter 1", "1.", "iiii", ""):
        assert not is_folio(text), text


@pytest.mark.parametrize("data", [_roman_front_matter(), _page_x_of_y()], ids=["roman", "page-x-of-y"])
def test_empty_word_export_is_refused_permanently(tmp_path, config, data):
    source = tmp_path / "Empty thesis.pdf"
    source.write_bytes(data)
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    config.output_dir = str(tmp_path / "out")
    api = _NoTranslation()
    with pytest.raises(BookTrError) as caught:
        Engine(job, api, config).run()
    assert caught.value.code == "bad_pdf" and caught.value.permanent
    assert "No readable text" in caught.value.detail
    assert job.progress()["status"] == "refused"
    assert list_unfinished(tmp_path / "jobs") == []
    assert not list(tmp_path.rglob("Kniha*.pdf"))


def test_zero_content_pdf_is_refused_permanently(tmp_path, config):
    source = tmp_path / "Blank.pdf"
    source.write_bytes(_write([b"", b""]))
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    config.output_dir = str(tmp_path / "out")
    with pytest.raises(BookTrError) as caught:
        Engine(job, _NoTranslation(), config).run()
    assert caught.value.code == "bad_pdf" and caught.value.permanent
    assert job.progress()["status"] == "refused"


def test_roman_folios_are_dropped_but_prose_is_kept(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_roman_front_matter(prose=True))
    pages = ingest.run(fake_engine)
    texts = [" ".join(block["text"].split()) for page in pages for block in page["blocks"] if block["text"].strip()]
    assert texts and all(text.startswith("The rain") for text in texts), texts
    book = build_book(pages, "Thesis", "en")
    assert not any(chapter["heading"] for chapter in book["chapters"])
    assert sum(len(chapter["paragraphs"]) for chapter in book["chapters"]) == 4


def test_folio_only_book_is_refused_even_outside_the_margin(tmp_path, config):
    # A lone page number printed mid-page (an odd export) is still no text.
    source = tmp_path / "Numbers.pdf"
    source.write_bytes(_write([b"BT /F1 11 Tf 290 420 Td (%d) Tj ET" % n for n in (1, 2, 3)]))
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    config.output_dir = str(tmp_path / "out")
    with pytest.raises(BookTrError) as caught:
        Engine(job, _NoTranslation(), config).run()
    assert caught.value.code == "bad_pdf" and caught.value.permanent
