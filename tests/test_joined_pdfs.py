"""Several complete PDFs joined byte by byte into one file are read whole
(corpus FA13-concatenated-pdfs).

Windows "copy /b part1.pdf+part2.pdf book.pdf" (or a scanner appending a session)
writes whole documents back to back: each with its own header, cross-reference
table relative to its own start, trailer and %%EOF, all reusing object numbers
1..N. PDFium and viewers follow the last trailer and show only the last part;
the repaired copy kept the last definition of every object, so the title page and
first chapters vanished and the run reported success.
"""
import pdfplumber
import pypdfium2 as pdfium
import pytest

from booktr.engine import ingest

TITLE = "The Salt Road"
CHAPTERS = [
    ("Chapter One", ["The harbour at Harrowmere froze for the first time in forty years,",
                     "and the fishermen dragged their boats up past the chapel wall."]),
    ("Chapter Two", ["By February the salt carts no longer came over the moor road,",
                     "so the village traded smoked herring for flour with the abbey."]),
    ("Chapter Three", ["In the autumn of the storm tide the sea wall broke at last,",
                       "and the lower street stood knee deep in brown water for a week."]),
    ("Chapter Four", ["When the road was mended the carters returned with their mules,",
                      "and the children ran out to count the wagons on the hill."]),
]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _title_page() -> bytes:
    return b"BT /F1 24 Tf 120 420 Td (" + _escape(TITLE) + b") Tj ET"


def _chapter(index: int) -> bytes:
    heading, lines = CHAPTERS[index]
    out = b"BT /F1 16 Tf 48 540 Td (" + _escape(heading) + b") Tj ET\nBT /F1 9 Tf 13 TL 48 500 Td"
    return out + b"".join(b" (" + _escape(line) + b") '" for line in lines) + b" ET"


def _document(contents: list[bytes]) -> bytes:
    """A complete PDF: 1 catalog, 2 pages, 3 font, then page/content pairs."""
    kids = b" ".join(b"%d 0 R" % (4 + 2 * n) for n in range(len(contents)))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % len(contents),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for n, content in enumerate(contents):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 420 595] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (5 + 2 * n))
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


def _part1() -> bytes:
    return _document([_title_page(), _chapter(0), _chapter(1)])


def _part2() -> bytes:
    return _document([_chapter(2), _chapter(3)])


def _texts(data: bytes) -> list[str]:
    with pdfium.PdfDocument(data) as document:
        return [" ".join(document[n].get_textpage().get_text_bounded().split()) for n in range(len(document))]


def _page_text(page: dict) -> str:
    return " ".join(" ".join(block["text"].split()) for block in page["blocks"])


def test_viewers_show_only_the_last_joined_part():
    # The fixture reproduces the trap: PDFium opens the joined file fine but
    # shows only part 2, while pdfminer would read part 1.
    texts = _texts(_part1() + _part2())
    assert len(texts) == 2 and "Chapter Three" in texts[0]


@pytest.mark.parametrize("parts", [[_part1, _part2], [_part1, _part2, _part2]], ids=["two", "three"])
def test_joined_pdfs_are_read_whole_in_file_order(fake_engine, parts):
    data = b"".join(part() for part in parts)
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)

    texts = [_page_text(page) for page in pages]
    assert len(texts) == 3 + 2 * (len(parts) - 1)
    assert TITLE in texts[0]
    for text, (heading, lines) in zip(texts[1:], CHAPTERS + CHAPTERS[2:]):
        assert heading in text and all(line in text for line in lines), text
    assert fake_engine.api.calls == []


def test_joined_copy_without_newline_and_with_ctrl_z(tmp_path):
    # copy /b of a file without a final newline; copy in text mode adds Ctrl-Z.
    path = tmp_path / "book.pdf"
    path.write_bytes(_part1().rstrip(b"\n") + _part2() + b"\x1a")
    with pdfium.PdfDocument(ingest._joined_copy(pdfium, path)) as document:
        assert len(document) == 5
    with pdfplumber.open(path) as pdf:
        assert len(pdf.pages) == 3  # pdfminer alone reads part 1 only


def test_single_pdf_and_incremental_update_are_not_joined(tmp_path):
    path = tmp_path / "book.pdf"
    path.write_bytes(_part1())
    assert ingest._joined_copy(pdfium, path) is None
    # An appended update carries no %PDF- header of its own.
    path.write_bytes(_part1() + b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    assert ingest._joined_copy(pdfium, path) is None
    # A trailing fragment that is no document on its own is no joined part.
    path.write_bytes(_part1() + b"%PDF-1.4\n% truncated download\n")
    assert ingest._joined_copy(pdfium, path) is None
