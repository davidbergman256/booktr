"""A book delivered as a PDF attachment is read, not its wrapper (corpus 45-portfolio-attachments).

Acrobat PDF Portfolios (catalog /Collection) show only a stock "open this PDF
portfolio in Acrobat" page, and interlibrary-loan deliveries are a one-page
cover letter with the book attached (/EmbeddedFiles, FileAttachment
annotation). BookTr translated the wrapper page and reported success, so the
user got a Czech letter pointing to an attachment the output did not have.
The job now keeps the embedded book; ordinary PDFs with attachments do not
change.
"""
import hashlib

import pytest

from booktr.engine import ingest, segment
from booktr.engine.attachments import attached_book
from booktr.state import Job
from conftest import FakeEngine
from mock_api import MockApi

TITLE = "The Lantern Keeper of Gull Island"
CHAPTERS = {
    "Chapter One: The Storm": "Martha Quill had kept the lantern on Gull Island for eleven winters.",
    "Chapter Two: The Rope": "The rope was older than the boat and twice as stubborn as its owner.",
    "Chapter Three: The Morning": "By morning the sea lay flat and grey under a sky washed clean.",
}
LETTER = ["Interlibrary Loan Electronic Delivery",
          "The item you requested is attached to this PDF file.",
          "Open the Attachments panel and double-click the file."]
PORTFOLIO = ["For the best experience, open this PDF portfolio in Acrobat X or Adobe Reader X, or later."]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _pdf(pages: list[list[str]], files: list[tuple[str, bytes]] = (), *, collection: bool = False,
         annotation: bool = False) -> bytes:
    """Hand-written PDF: one Helvetica text page per entry, optional embedded files."""
    objects: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    specs = []
    for name, data in files:
        stream = add(b"<< /Type /EmbeddedFile /Subtype /application#2Fpdf /Length %d >>\nstream\n" % len(data)
                     + data + b"\nendstream")
        specs.append(add(b"<< /Type /Filespec /F (%s) /UF (%s) /EF << /F %d 0 R /UF %d 0 R >> >>"
                         % (_escape(name), _escape(name), stream, stream)))
    kids = []
    for number, lines in enumerate(pages):
        content = b"BT /F1 12 Tf 72 720 Td " + b"".join(b"(%s) Tj 0 -24 Td " % _escape(line) for line in lines) + b"ET"
        stream = add(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        annots = b""
        if annotation and specs and number == 0:
            annot = add(b"<< /Type /Annot /Subtype /FileAttachment /Rect [72 500 92 520] /FS %d 0 R "
                        b"/Contents (Attached book) /F 4 >>" % specs[0])
            annots = b"/Annots [%d 0 R] " % annot
        kids.append(add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R %s"
                        b"/Resources << /Font << /F1 3 0 R >> >> >>" % (stream, annots)))
    catalog = b"<< /Type /Catalog /Pages 2 0 R "
    if specs:
        names = b" ".join(b"(%s) %d 0 R" % (_escape(name), spec) for (name, _), spec in zip(files, specs))
        catalog += b"/Names << /EmbeddedFiles << /Names [%s] >> >> /PageMode /UseAttachments " % names
    if collection:
        catalog += b"/Collection << /Type /Collection /View /D /D (%s) >> " % _escape(files[0][0])
    objects[0] = catalog + b">>"
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
        b" ".join(b"%d 0 R" % kid for kid in kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _book() -> bytes:
    return _pdf([[TITLE, "E. M. Harrow"], *([heading, prose] for heading, prose in CHAPTERS.items())])


def _text(pages) -> str:
    return " ".join(" ".join(block["text"].split()) for page in pages for block in page["blocks"])


@pytest.mark.parametrize("wrapper", [
    _pdf([LETTER], [(f"{TITLE}.pdf", _book())], annotation=True),
    _pdf([PORTFOLIO], [(f"{TITLE}.pdf", _book()), ("notes.pdf", _pdf([["Reading group notes"]]))],
         collection=True),
    _pdf([[]], [(f"{TITLE}.pdf", _book())], collection=True),
], ids=["delivery-cover-sheet", "acrobat-portfolio", "blank-portfolio"])
def test_embedded_book_replaces_its_wrapper(tmp_path, config, wrapper):
    source = tmp_path / "ill-delivery.pdf"
    source.write_bytes(wrapper)

    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")

    # The job is still found by the file the user picked, and copying is idempotent.
    assert job.dir.name == hashlib.sha1(wrapper).hexdigest()
    assert job.source_pdf.read_bytes() == _book()
    assert job.title == TITLE
    stamp = job.source_pdf.stat().st_mtime_ns
    assert Job.from_pdf(source, base_dir=tmp_path / "jobs").source_pdf.stat().st_mtime_ns == stamp

    api = MockApi()
    pages = ingest.run(FakeEngine(job, api, config))
    text = _text(pages)
    assert len(pages) == 4 and api.calls == []
    for heading, prose in CHAPTERS.items():
        assert heading in text and prose in text
    assert "attached" not in text and "portfolio" not in text and "Reading group" not in text
    assert segment.book_title(job, pages) == TITLE


def test_portfolio_initial_document_wins_over_a_longer_one(tmp_path):
    longer = _pdf([[f"Appendix page {n}"] for n in range(8)])
    wrapper = _pdf([PORTFOLIO], [(f"{TITLE}.pdf", _book()), ("appendix.pdf", longer)], collection=True)
    assert attached_book(wrapper) == (_book(), TITLE)


def test_nested_portfolio_is_opened(tmp_path):
    inner = _pdf([LETTER], [(f"{TITLE}.pdf", _book())], annotation=True)
    outer = _pdf([PORTFOLIO], [("delivery.pdf", inner)], collection=True)
    assert attached_book(outer) == (_book(), TITLE)


@pytest.mark.parametrize("document", [
    # A book with a supplement attached is the book.
    _pdf([[f"Page {n} of the book"] for n in range(3)], [("supplement.pdf", _pdf([["x"]] * 6))]),
    # A one-page letter with a one-page attachment is not a wrapper either.
    _pdf([LETTER], [("form.pdf", _pdf([["Application form"]]))]),
    # Non-PDF attachments are never opened as the book.
    _pdf([PORTFOLIO], [("notes.txt", b"Reading group notes\r\n")], collection=True),
    _pdf([["Just a page"]]),
], ids=["book-with-supplement", "letter-with-form", "text-attachment", "no-attachment"])
def test_ordinary_pdfs_are_kept_as_they_are(tmp_path, document):
    assert attached_book(document) is None
    source = tmp_path / "My Book.pdf"
    source.write_bytes(document)
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    assert job.source_pdf.read_bytes() == document and job.title == "My Book"
