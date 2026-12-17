"""Incremental updates whose trailer /Info or /Prev chain loops back are read like viewers do
(corpus FB14-self-referential-info-trailer).

A buggy metadata editor can append an update whose /Info object is only a reference to
itself (or a ring of two such objects), or whose /Prev points at its own xref section.
PDFium, MuPDF and qpdf open all pages and show no document properties. pdfminer's resolve1
looped forever on the /Info cycle inside PDFDocument.__init__ (the app hung before any
progress), and read_xref_from recursed on the /Prev loop until RecursionError (refused as
bad_pdf). The fixtures are hand-written PDF bytes.
"""
import io
import threading

import pypdfium2 as pdfium
import pytest

from booktr.engine import attachments, ingest, segment  # importing the engine installs the guard

TITLE = "The Lantern Keeper"
AUTHOR = "Margaret Ellison"
PROSE = [
    ["The lighthouse stood at the end of a long stony spit, and every evening",
     "Thomas climbed its steps to light the great lamp before sunset."],
    ["He had kept the light for nineteen years, ever since his father had grown",
     "too weak to manage the stairs, and the lamp had never failed to burn."],
]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _page(lines: list[str], heading: str) -> bytes:
    out = b"BT /F1 16 Tf 72 760 Td (" + _escape(heading) + b") Tj ET\n"
    out += b"BT /F1 11 Tf 14 TL 72 720 Td"
    for line in lines:
        out += b" (" + _escape(line) + b") '"
    return out + b" ET"


def _base() -> tuple[bytearray, list[int], int]:
    contents = [b"BT /F1 24 Tf 200 600 Td (" + _escape(TITLE) + b") Tj ET\n"
                b"BT /F1 14 Tf 245 560 Td (" + _escape(AUTHOR) + b") Tj ET",
                _page(PROSE[0], "Chapter One"), _page(PROSE[1], "Chapter Two")]
    kids = b" ".join(b"%d 0 R" % (5 + 2 * n) for n in range(len(contents)))
    objects = [b"<< /Title (" + _escape(TITLE) + b") /Producer (Microsoft Word for Microsoft 365) >>",
               b"<< /Type /Catalog /Pages 3 0 R >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % len(contents),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for n, content in enumerate(contents):
        objects.append(b"<< /Type /Page /Parent 3 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 4 0 R >> >> >>" % (6 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 2 0 R /Info 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return out, offsets, xref


def _info_update(ring: list[int]) -> bytes:
    """An update whose /Info is a reference cycle: [n] refers to itself, [n, m] is a ring."""
    out, _, prev = _base()
    positions = []
    for index, number in enumerate(ring):
        positions.append(len(out))
        out += b"%d 0 obj\n%d 0 R\nendobj\n" % (number, ring[(index + 1) % len(ring)])
    xref = len(out)
    out += b"xref\n" + b"".join(b"%d 1\n%010d 00000 n \n" % (n, p) for n, p in zip(ring, positions))
    out += (b"trailer\n<< /Size %d /Root 2 0 R /Info %d 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n"
            % (max(ring) + 1, ring[0], prev, xref))
    return bytes(out)


def _info_selfref() -> bytes:
    return _info_update([11])


def _info_ring() -> bytes:
    return _info_update([11, 12])


def _prev_selfloop() -> bytes:
    """An update with a complete xref table whose /Prev points at that same table."""
    out, offsets, _ = _base()
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(offsets) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += (b"trailer\n<< /Size %d /Root 2 0 R /Info 1 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(offsets) + 1, xref, xref))
    return bytes(out)


DAMAGED = [_info_selfref, _info_ring, _prev_selfloop]


def _within(seconds: float, work):
    """Run ``work`` in a daemon thread; a hang fails the test instead of blocking the suite."""
    result: dict = {}

    def target():
        try:
            result["value"] = work()
        except BaseException as exc:  # noqa: BLE001 - re-raised in the test thread
            result["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(seconds)
    assert not thread.is_alive(), f"{work} hung on a cyclic trailer"
    if "error" in result:
        raise result["error"]
    return result["value"]


@pytest.mark.parametrize("damage", DAMAGED)
def test_viewers_open_the_fixture(damage):
    document = pdfium.PdfDocument(damage())
    try:
        assert len(document) == 3
        assert TITLE in document[0].get_textpage().get_text_bounded()
    finally:
        document.close()


@pytest.mark.parametrize("damage", DAMAGED)
def test_pdfminer_readers_do_not_hang_or_recurse(damage, tmp_path):
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    from booktr.engine.fontsubst import open_layout_pdf

    data = damage()
    path = tmp_path / "book.pdf"
    path.write_bytes(data)

    def read():
        document = PDFDocument(PDFParser(io.BytesIO(data)))
        with open_layout_pdf(io.BytesIO(data)) as pdf:
            texts = [pdf.pages[n].extract_text() or "" for n in range(len(pdf.pages))]
        return document, texts

    document, texts = _within(30, read)
    assert document.catalog.get("Pages") is not None
    assert len(texts) == 3 and TITLE in texts[0] and PROSE[0][0] in texts[1]
    # Callers that read metadata or the catalog before ingest return too.
    _within(30, lambda: segment._metadata_titles(path))
    assert _within(30, lambda: attachments._collection(data)) == (False, "")


@pytest.mark.parametrize("damage", DAMAGED)
def test_cyclic_trailer_book_is_read_page_for_page(fake_engine, damage):
    fake_engine.job.source_pdf.write_bytes(damage())

    pages = _within(120, lambda: ingest.run(fake_engine))

    assert len(pages) == 3
    texts = [" ".join(" ".join(block["text"].split()) for block in page["blocks"]) for page in pages]
    assert TITLE in texts[0] and AUTHOR in texts[0]
    for text, lines in zip(texts[1:], PROSE):
        assert all(line in text for line in lines), text


def test_ordinary_reference_chains_still_resolve():
    """An object that is a reference to another (no cycle) still resolves to its value."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import dict_value

    out, _, prev = _base()
    position = len(out)
    out += b"11 0 obj\n1 0 R\nendobj\n"
    xref = len(out)
    out += b"xref\n11 1\n%010d 00000 n \n" % position
    out += b"trailer\n<< /Size 12 /Root 2 0 R /Info 11 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (prev, xref)
    document = PDFDocument(PDFParser(io.BytesIO(bytes(out))))
    assert dict_value(document.info[0]).get("Title") == TITLE.encode("latin-1")
