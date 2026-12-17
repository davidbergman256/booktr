"""A book PDF saved with junk before its %PDF header is read (corpus 19-not-really-pdf).

Library download scripts print PHP warnings, and some mail/download tools keep MIME part
headers, ahead of the PDF bytes. PDFium only looks for the header in the first 1 KB, so a
longer prefix made a complete book look unreadable (permanent bad_pdf). The job copy drops
the bytes before the header; files with no PDF inside are still refused.
"""
import hashlib

import pypdfium2 as pdfium
import pytest

from booktr.engine import Engine, ingest
from booktr.errors import BookTrError
from booktr.state import Job, list_unfinished
from mock_api import MockApi

PROSE = "The house at the end of Willow Lane had been empty for eleven winters."
JUNK = b"".join(
    b"<br />\n<b>Deprecated</b>:  Creation of dynamic property Streamer::$mime is deprecated in "
    b"<b>/var/www/html/library/Streamer.php</b> on line <b>%d</b><br />\n" % line
    for line in range(40, 60))


def _pdf() -> bytes:
    """Hand-written one-page PDF with offsets counted from its own %PDF header."""
    content = b"BT /F1 12 Tf 72 700 Td (Chapter One) Tj 0 -30 Td (" + PROSE.encode("ascii") + b") Tj ET"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_fixture_junk_is_past_pdfiums_header_window(tmp_path):
    assert len(JUNK) > 1024
    path = tmp_path / "book.pdf"
    path.write_bytes(JUNK + _pdf())
    with pytest.raises(pdfium.PdfiumError):
        pdfium.PdfDocument(str(path))


def test_job_copy_starts_at_the_pdf_header(tmp_path):
    clean = _pdf()
    source = tmp_path / "The House on Willow Lane.pdf"
    source.write_bytes(JUNK + clean)

    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")

    # The job keeps the name of the file the user picked, so it is found again.
    assert job.dir.name == hashlib.sha1(JUNK + clean).hexdigest()
    assert job.source_pdf.read_bytes() == clean
    stamp = job.source_pdf.stat().st_mtime_ns
    again = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    assert again.dir == job.dir and again.source_pdf.stat().st_mtime_ns == stamp
    # A clean PDF is copied byte for byte.
    plain = tmp_path / "plain.pdf"
    plain.write_bytes(clean)
    assert Job.from_pdf(plain, base_dir=tmp_path / "jobs").source_pdf.read_bytes() == clean


def test_book_behind_php_warnings_is_extracted(tmp_path, config):
    source = tmp_path / "willow.pdf"
    source.write_bytes(JUNK + _pdf())
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")

    from conftest import FakeEngine
    api = MockApi()
    pages = ingest.run(FakeEngine(job, api, config))

    text = " ".join(" ".join(block["text"].split()) for block in pages[0]["blocks"])
    assert "Chapter One" in text and PROSE in text
    assert "Deprecated" not in text and "Streamer" not in text
    assert api.calls == []


@pytest.mark.parametrize("data", [
    b"",
    b"<!DOCTYPE html><html><body>Google Drive can't scan this file for viruses."
    b" <a href='/uc?export=download'>Download anyway</a></body></html>",
    b"PK\x03\x04" + bytes(26) + b"word/document.xml" + bytes(64),
    # The header text inside an HTML page is not a PDF either.
    b"<html><body><pre>%PDF-files are welcome</pre></body></html>",
], ids=["empty", "html", "docx", "html-mentions-header"])
def test_files_with_no_pdf_inside_are_still_refused(tmp_path, config, data):
    source = tmp_path / "book.pdf"
    source.write_bytes(data)
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    assert job.source_pdf.read_bytes() == data
    config.output_dir = str(tmp_path / "out")

    with pytest.raises(BookTrError) as caught:
        Engine(job, MockApi(), config).run()

    assert caught.value.code == "bad_pdf"
    assert list_unfinished(tmp_path / "jobs") == []
