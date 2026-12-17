"""PDFs with damaged cross-reference data are read as viewers repair and show them
(corpus 18-corrupt-xref).

Viewers (PDFium, MuPDF, Acrobat) silently rebuild a broken xref table. pdfminer either
trusted the stale offsets (whole pages read as empty, reported as success) or rebuilt the
table keeping the first definition of each object, so an incremental update's inserted
page was missing and text was paired with the wrong page (IndexError, code 'unknown').
The fixtures are hand-written PDF bytes damaged the way metadata tools and editors do it.
"""
import re

import pdfplumber
import pypdfium2 as pdfium
import pytest

from booktr.engine import ingest

TITLE = "The Orchard Years"
AUTHOR = "Margaret Ellison"
PROSE = [
    ["Our neighbour at Brindle Farm kept bees in white hives along the wall,",
     "and every summer evening the air above the lane hummed with them."],
    ["In July the honey was taken off in a single afternoon, and the kitchen",
     "smelled of wax and smoke until the first frost came down the valley."],
]
FOREWORD = ["This foreword was added to the book later by its editor, who wanted",
            "readers to know how the memoir came to be written and printed."]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _title_page() -> bytes:
    # Centred title-page lines; every viewer prints them.
    return (b"BT /F1 24 Tf 200 600 Td (" + _escape(TITLE) + b") Tj ET\n"
            b"BT /F1 14 Tf 245 560 Td (" + _escape(AUTHOR) + b") Tj ET")


def _prose_page(lines: list[str], heading: str) -> bytes:
    out = b"BT /F1 16 Tf 72 760 Td (" + _escape(heading) + b") Tj ET\n"
    out += b"BT /F1 11 Tf 14 TL 72 720 Td"
    for line in lines:
        out += b" (" + _escape(line) + b") '"
    return out + b" ET"


def _objects(contents: list[bytes]) -> list[bytes]:
    """1 info (written first, as Word does), 2 catalog, 3 pages, 4 font, then page/content pairs."""
    count = len(contents)
    kids = b" ".join(b"%d 0 R" % (5 + 2 * n) for n in range(count))
    objects = [b"<< /Title (Draft) /Producer (Microsoft Word for Microsoft 365) >>",
               b"<< /Type /Catalog /Pages 3 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % count,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for n, content in enumerate(contents):
        objects.append(b"<< /Type /Page /Parent 3 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 4 0 R >> >> >>" % (6 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    return objects


def _write(objects: list[bytes]) -> bytes:
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 2 0 R /Info 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _book() -> bytes:
    return _write(_objects([_title_page(), _prose_page(PROSE[0], "Chapter One"),
                            _prose_page(PROSE[1], "Chapter Two")]))


def _info_grown() -> bytes:
    """A metadata tool rewrote /Info in place with a longer title and patched startxref
    only: every object after it (the page tree and all pages) sits later than the xref
    table says."""
    data = _book()
    grown = data.replace(b"/Title (Draft)", b"/Title (Draft, revised edition)", 1)
    shift = len(grown) - len(data)
    old = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    return grown[:grown.rindex(b"startxref")] + b"startxref\n%d\n%%%%EOF\n" % (old + shift)


def _incremental_insert() -> bytes:
    """An editor inserted a Foreword page after the title page and saved incrementally
    (new page, content and /Pages appended) but wrote a startxref missing its xref."""
    data = _book()
    prev = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    content = _prose_page(FOREWORD, "Foreword")
    page_obj, content_obj = 11, 12
    added = {
        3: b"<< /Type /Pages /Kids [5 0 R 11 0 R 7 0 R 9 0 R] /Count 4 >>",
        page_obj: b"<< /Type /Page /Parent 3 0 R /MediaBox [0 0 612 792] /Contents 12 0 R "
                  b"/Resources << /Font << /F1 4 0 R >> >> >>",
        content_obj: b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
    }
    out = bytearray(data)
    offsets = {}
    for number, body in added.items():
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 1\n0000000000 65535 f \n3 1\n%010d 00000 n \n11 2\n" % offsets[3]
    out += b"%010d 00000 n \n%010d 00000 n \n" % (offsets[11], offsets[12])
    out += b"trailer\n<< /Size 13 /Root 2 0 R /Info 1 0 R /Prev %d >>\n" % prev
    # The editor counted its appended lines as CRLF when computing startxref.
    out += b"startxref\n%d\n%%%%EOF\n" % (xref + bytes(out[len(data):xref]).count(b"\n"))
    return bytes(out)


def _viewer_pages(data: bytes) -> list[str]:
    document = pdfium.PdfDocument(data)
    try:
        return [" ".join(document[n].get_textpage().get_text_bounded().split()) for n in range(len(document))]
    finally:
        document.close()


def _page_text(page: dict) -> str:
    return " ".join(" ".join(block["text"].split()) for block in page["blocks"])


def test_fixtures_are_damaged_but_viewers_repair_them(tmp_path):
    for data, count in ((_info_grown(), 3), (_incremental_insert(), 4)):
        path = tmp_path / "damaged.pdf"
        path.write_bytes(data)
        viewer = _viewer_pages(data)
        assert len(viewer) == count and all(viewer)
        with pdfplumber.open(path) as pdf, pdfium.PdfDocument(str(path)) as document:
            assert ingest._xref_damaged(pdf, path, len(document))
    path = tmp_path / "intact.pdf"
    path.write_bytes(_book())
    with pdfplumber.open(path) as pdf, pdfium.PdfDocument(str(path)) as document:
        assert not ingest._xref_damaged(pdf, path, len(document))


@pytest.mark.parametrize("damage", [_info_grown, _incremental_insert])
def test_damaged_xref_is_read_page_for_page_as_viewers_show_it(fake_engine, damage):
    data = damage()
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)

    viewer = _viewer_pages(data)
    assert len(pages) == len(viewer)
    assert fake_engine.api.calls == []
    texts = [_page_text(page) for page in pages]
    assert TITLE in texts[0] and AUTHOR in texts[0]
    if damage is _incremental_insert:
        # The inserted page is page 2 (last definition of /Pages wins).
        assert "Foreword" in texts[1] and "foreword was added" in texts[1]
        texts = texts[:1] + texts[2:]
    for text, lines in zip(texts[1:], PROSE):
        assert all(line in text for line in lines), text


def test_intact_pdf_is_read_unchanged(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_book())
    pages = ingest.run(fake_engine)
    assert len(pages) == 3 and TITLE in _page_text(pages[0])


REVISED = ["Our neighbour at Brindle Farm kept bees in white hives along the hawthorn",
           "hedge, and she never wore a veil however cross the bees became in August."]


def _revision(data: bytes, offset_error: int = 0, terminated: bool = True) -> bytes:
    """An editor's incremental save replacing the content stream of page 2 (object 8).

    offset_error: every new xref offset is that many bytes early (stale offsets).
    terminated=False: the save crashed half-way through its xref table, leaving the
    new object, but no trailer, startxref or %%EOF, after the last startxref.
    """
    prev = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    # Word-style padding keeps the new stream longer than PDFium's 4 KB startxref search.
    content = _prose_page(REVISED, "Chapter One") + b"\n" + b"% layout cache\n" * 400
    out = bytearray(data)
    offset = len(out)
    out += b"8 0 obj\n<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream\nendobj\n"
    xref = len(out)
    out += b"xref\n0 1\n0000000000 65535 f \n8 1\n%010d 00000 n \n" % (offset - offset_error)
    if not terminated:
        return bytes(out[:-12])
    out += b"trailer\n<< /Size 11 /Root 2 0 R /Info 1 0 R /Prev %d >>\n" % prev
    out += b"startxref\n%d\n%%%%EOF\n" % xref
    return bytes(out)


def test_crashed_incremental_save_is_read_as_viewers_rebuild_it(fake_engine, tmp_path):
    """Objects after the last startxref: pdfminer reads the previous revision through
    a valid xref chain, while PDFium (like every viewer) rebuilds and shows the new
    one; text and pictures of a page then came from different revisions."""
    data = _revision(_book(), terminated=False)
    assert "hawthorn" in _viewer_pages(data)[1]
    path = tmp_path / "crashed.pdf"
    path.write_bytes(data)
    with pdfplumber.open(path) as pdf, pdfium.PdfDocument(str(path)) as document:
        assert "hawthorn" not in pdf.pages[1].extract_text()
        assert ingest._xref_damaged(pdf, path, len(document))
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)

    texts = [_page_text(page) for page in pages]
    assert len(texts) == 3 and all(line in texts[1] for line in REVISED), texts[1]
    assert PROSE[0][0] not in texts[1]
    assert all(line in texts[2] for line in PROSE[1])


def test_stale_offsets_of_an_incremental_save_are_rebuilt_not_read_blank(fake_engine):
    """Every offset of the last update is stale. PDFium only verifies the table loosely
    and reads page 2 as blank; repairing from that copy dropped the page's text
    without a trace. MuPDF and Acrobat rebuild the table and show the new text."""
    data = _revision(_book(), offset_error=37)
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)

    texts = [_page_text(page) for page in pages]
    assert len(texts) == 3 and TITLE in texts[0]
    assert all(line in texts[1] for line in REVISED), texts[1]
    assert all(line in texts[2] for line in PROSE[1])
    assert fake_engine.api.calls == []


def test_intact_incremental_save_and_trailing_junk_are_not_damage(tmp_path):
    for data in (_revision(_book()), _book() + b"\x00" * 64 + b"\nsigned by tool 1 0\n"):
        path = tmp_path / "intact.pdf"
        path.write_bytes(data)
        with pdfplumber.open(path) as pdf, pdfium.PdfDocument(str(path)) as document:
            assert not ingest._xref_damaged(pdf, path, len(document))
