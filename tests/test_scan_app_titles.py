"""ISBN, scanner-app and camera file names are placeholders; a large-type title leaf folds once."""
from __future__ import annotations

import re

from booktr.engine import Engine
from booktr.engine.publication import title_page_entries
from booktr.engine.segment import build_book, clean_title, filename_title, placeholder_title
from mock_api import MockApi
from test_book_title import _pdf, _text

TITLE = "The Salt Road Letters"
SUBTITLE = "A Memoir of the Cornish Coast"
AUTHOR = "Edith Marlowe"


def test_device_and_isbn_names_are_placeholders():
    for name in ("014143951X", "ISBN 9780141439518", "978-0-14-143951-8_epub", "Adobe Scan May 14, 2023",
                 "Adobe Scan 14 May 2023 (2)", "CamScanner 05-14-2023 10.22", "Office Lens 20230514-102233",
                 "Genius Scan 20230514 (1)", "WhatsApp Image 2023-05-14 at 10.22.31", "PXL_20230514_102233123",
                 "SKMBT_C25823051410220", "SCN_0001", "DSC01234"):
        assert placeholder_title(filename_title(name)), name
    for name in ("1984", "Catch-22", "Fahrenheit 451", "Imagine", "Scandal 2", "Lens of Time",
                 "Adobe Scan of my life", TITLE):
        assert not placeholder_title(clean_title(name)), name


def test_heading_title_leaf_folds_into_title_page():
    pages = [{"index": 1, "images": [], "blocks": [
                 {"type": "heading", "text": TITLE, "bbox": [100, 200, 330, 230]},
                 {"type": "heading", "text": SUBTITLE, "bbox": [110, 250, 320, 266]},
                 {"type": "paragraph", "text": AUTHOR, "bbox": [160, 300, 270, 312]}]},
             {"index": 2, "images": [], "blocks": [{"type": "heading", "text": "Chapter One"},
                                                   {"type": "paragraph", "text": "The tide came in early."}]}]
    book = build_book(pages, TITLE)
    assert [ch["id"] for ch in book["chapters"]] == ["ch01", "ch02"]
    assert book["chapters"][1]["heading"] == "Chapter One"
    assert [p["text"] for p in book["chapters"][0]["paragraphs"]] == [TITLE, SUBTITLE, AUTHOR]
    assert title_page_entries(book) == ["ch01-p001", "ch01-p002", "ch01-p003"]
    # A heading that opens real prose on page 1 is a chapter, not a title leaf.
    pages[0]["blocks"][1:] = [{"type": "paragraph", "text": "It began at sea. " * 10}]
    assert build_book(pages, TITLE)["chapters"][0]["heading"] == TITLE


def _book_pdf() -> bytes:
    leaf = _text(150, 560, 26, TITLE) + _text(160, 520, 15, SUBTITLE) + _text(230, 470, 12, AUTHOR)
    one = (_text(72, 760, 18, "Chapter One")
           + _text(72, 720, 11, "The storm arrived a little after midnight, long before anyone expected it.")
           + _text(72, 706, 11, "Eliza woke to the sound of the shutters banging against the cottage walls."))
    two = (_text(72, 760, 18, "Chapter Two")
           + _text(72, 720, 11, "By morning the harbour was full of broken boats and the gulls were silent.")
           + _text(72, 706, 11, "Her father walked the length of the quay without saying a single word."))
    return _pdf([leaf, one, two], b"<< /Title (014143951X) >>", None)


class _PseudoCzech(MockApi):
    def translate(self, text):
        return re.sub(r"([A-Za-z]{2,})", r"\1š", text)


def test_isbn_file_name_book_shows_printed_title_once(job, config):
    import pypdfium2 as pdfium

    config.output_dir = str(job.dir)
    job.set_progress(title="014143951X", status="new")
    job.source_pdf.write_bytes(_book_pdf())
    Engine(job, _PseudoCzech(), config).run()
    book = job.read_json("book.json")
    assert book["title"] == TITLE
    assert len(title_page_entries(book)) == 3
    [output] = list(job.dir.glob("Kniha*.pdf"))
    assert "0141" not in output.name
    document = pdfium.PdfDocument(output)
    try:
        assert "0141" not in (document.get_metadata_value("Title") or "")
        texts = [document[i].get_textpage().get_text_bounded() for i in range(len(document))]
    finally:
        document.close()
    first = re.sub(r"\s+", " ", texts[0])
    assert "Saltš" in first and "Marloweš" in first and "0141" not in first
    whole = re.sub(r"\s+", " ", " ".join(texts))
    for line in (TITLE, SUBTITLE, AUTHOR):
        printed = re.sub(r"([A-Za-z]{2,})", r"\1š", line)
        assert whole.count(printed) == 1, line
