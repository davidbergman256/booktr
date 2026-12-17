"""Producer boilerplate file names ("Microsoft Word - Document1") and chaotic metadata."""
from __future__ import annotations

import re
from types import SimpleNamespace

from booktr.engine import Engine
from booktr.engine.publication import title_page_entries
from booktr.engine.segment import book_title, build_book, clean_title, placeholder_title
from mock_api import MockApi

TITLE = "The Lighthouse Keeper's Daughter"
AUTHOR = "Margaret A. Hollis"
BOILERPLATE = "Microsoft Word - Document1"


def _utf16(text: str) -> bytes:
    return b"<FEFF" + text.encode("utf-16-be").hex().upper().encode() + b">"


def _escaped(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _pdf(pages: list[bytes], info: bytes, xmp: bytes | None) -> bytes:
    kids = " ".join(f"{6 + 2 * n} 0 R" for n in range(len(pages))).encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R" + (b" /Metadata 5 0 R" if xmp else b"") + b" >>",
               b"<< /Type /Pages /Kids [" + kids + b"] /Count %d >>" % len(pages),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               info,
               b"<< /Type /Metadata /Subtype /XML /Length %d >>\nstream\n" % len(xmp or b"") + (xmp or b"")
               + b"\nendstream"]
    for n, content in enumerate(pages):
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> >> >>" % (7 + 2 * n))
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _text(x: float, y: float, size: float, line: str) -> bytes:
    return b"BT /F1 %.1f Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (size, x, y, _escaped(line))


XMP = ("<?xpacket begin='\ufeff' id='W5M0MpCehiHzreSzNTczkc9d'?><x:xmpmeta xmlns:x='adobe:ns:meta/'>"
       "<rdf:RDF xmlns:rdf='http://www.w3.org/1999/02/22-rdf-syntax-ns#'><rdf:Description rdf:about='' "
       "xmlns:dc='http://purl.org/dc/elements/1.1/'><dc:title><rdf:Alt>"
       "<rdf:li xml:lang='x-default'>The Lighthouse Keeper&apos;s Daughter</rdf:li></rdf:Alt></dc:title>"
       "</rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end='w'?>").encode("utf-8")
INFO = (b"<< /Title " + _utf16(BOILERPLATE) + b" /Author " + _utf16("\u202eSILLOH .A TERAGRAM")
        + b" /Keywords (lighthouse;\\r\\nstorm;\\tsea\\007) /Subject (" + b"sea " * 1250 + b") >>")


def _book_pdf() -> bytes:
    cover = _text(150, 520, 24, TITLE) + _text(240, 490, 14, AUTHOR)
    body = (_text(72, 760, 16, "Chapter One: The Storm")
            + _text(72, 720, 11, "The storm arrived a little after midnight, long before anyone expected it.")
            + _text(72, 706, 11, "Eliza woke to the sound of the shutters banging against the tower walls."))
    return _pdf([cover, body], INFO, XMP)


def test_placeholder_titles_and_cleaning():
    for name in (BOILERPLATE, "Document1", "Untitled-1", "scan0001", "download (3)", "IMG_20240101_1234",
                 "Microsoft Word - Lighthouse.docx", "Nový dokument", "Bez názvu", "20231105_143022"):
        assert placeholder_title(clean_title(name)), name
    for name in ("1984", "Catch-22", "Moby Dick", "The Book", "2001: A Space Odyssey", "New Moon"):
        assert not placeholder_title(clean_title(name)), name
    assert clean_title("The\u202e Storm\r\n\tat\x07 Sea\ufeff") == "The Storm at Sea"


def test_boilerplate_file_name_uses_printed_title_confirmed_by_metadata(tmp_path):
    source = tmp_path / "source.pdf"
    source.write_bytes(_book_pdf())
    pages = [{"index": 1, "cover": None, "images": [], "footnotes": [], "blocks": [
                 {"type": "paragraph", "text": AUTHOR, "bbox": [240, 300, 350, 315]},
                 {"type": "paragraph", "text": TITLE, "bbox": [150, 320, 450, 346]}]},
             {"index": 2, "images": [], "blocks": [{"type": "heading", "text": "Chapter One"},
                                                   {"type": "paragraph", "text": "The storm arrived a little after midnight."}]}]
    job = SimpleNamespace(title=BOILERPLATE, source_pdf=source)
    # The author line comes first but the metadata names the real title.
    assert book_title(job, pages) == TITLE
    pages[0]["blocks"].reverse()
    book = build_book(pages, book_title(job, pages))
    assert title_page_entries(book)  # printed title folds into the generated title page
    # No title leaf: fall back to the sane XMP title, never the boilerplate.
    assert book_title(job, pages[1:]) == TITLE
    # Metadata garbage (RTL override, 5,000 chars) and a plain file name: keep the name.
    assert book_title(SimpleNamespace(title="Lighthouse\u202e", source_pdf=source), pages) == "Lighthouse"
    # Nothing better known: strip the producer prefix at least.
    source.write_bytes(_pdf([b""], b"<< /Title (" + b"x" * 5000 + b") >>", None))
    assert book_title(SimpleNamespace(title="Microsoft Word - Storm.docx", source_pdf=source), []) == "Storm"


class _PseudoCzech(MockApi):
    def translate(self, text):
        return re.sub(r"([A-Za-z]{2,})", r"\1š", text)


def test_engine_does_not_present_book_as_word_boilerplate(job, config):
    import pypdfium2 as pdfium

    config.output_dir = str(job.dir)
    job.set_progress(title=BOILERPLATE, status="new")
    job.source_pdf.write_bytes(_book_pdf())
    Engine(job, _PseudoCzech(), config).run()
    book = job.read_json("book.json")
    assert book["title"].replace("\u2019", "'") == TITLE
    assert title_page_entries(book)
    [output] = [p for p in job.dir.glob("Kniha*.pdf")]
    assert "Microsoft" not in output.name
    document = pdfium.PdfDocument(output)
    try:
        assert "Microsoft" not in (document.get_metadata_value("Title") or "")
        first = document[0].get_textpage().get_text_bounded()
        assert "Microsoft" not in first and "Lighthouse" in first
    finally:
        document.close()
