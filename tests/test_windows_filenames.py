"""A Windows file name is a fallback title, never book prose (corpus 39-windows-filenames)."""
import pytest

from booktr.engine import segment
from booktr.engine.publication import title_page_entries
from booktr.engine.validation import source_entries, suspect_entries

DOWNLOAD_NAME = ("The_Lighthouse_Keepers_Daughter_-_A_Novel_by_Margaret_Ellison_"
                 "(Second_Edition_Revised_and_Expanded_with_Readers_Guide_and_Discussion_Questions)"
                 "_%5BEbook%5D_#2_&_notes;_ocr_final_LIGHTH~1")
PRINTED = "The Lighthouse Keeper\u2019s Daughter"
PROSE = ("The ferry left the harbour an hour before dawn, when the water was still black and the "
         "gulls had not yet begun their quarrel over the fishing boats that waited by the pier.")


def _pdf_with_title(title: str) -> bytes:
    """Hand-written one-page PDF whose Info dictionary carries /Title."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>",
               b"<< /Title (" + title.encode("latin-1") + b") /Producer (Microsoft Word) >>"]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref)
    return bytes(out)


def _pages():
    def block(kind, text):
        return {"type": kind, "text": text, "bbox": [72, 100, 500, 130]}

    return [
        {"index": 1, "images": [], "blocks": [block("paragraph", PRINTED),
                                              block("paragraph", "Margaret Ellison")]},
        {"index": 2, "images": [], "blocks": [block("heading", "Chapter One"),
                                              block("paragraph", PROSE)]},
    ]


@pytest.mark.parametrize("stem, expected", [
    (DOWNLOAD_NAME, "The Lighthouse Keepers Daughter - A Novel by Margaret Ellison (Second Edition "
                    "Revised and Expanded with Readers Guide and Discussion Questions) [Ebook] #2 & "
                    "notes; ocr final"),
    ("Moby Dick - Copy (2)", "Moby Dick"),
    ("Moby_Dick_-_kopie", "Moby Dick"),
    ("Moby Dick (1)", "Moby Dick"),
    ("MOBYDI~1", "MOBYDI"),
    ("Microsoft_Word_-_Document1_-_Copy", "Microsoft Word - Document1"),
    ("Maja\u0301k%20na%20ostrove\u030c", "Maj\u00e1k na ostrov\u011b"),
    ("100% Czech", "100% Czech"),
    ("nul", "nul"),
    ("Dune.", "Dune"),
])
def test_filename_title_drops_download_and_copy_artifacts(stem, expected):
    assert segment.filename_title(stem) == expected


@pytest.mark.parametrize("name, metadata", [
    (DOWNLOAD_NAME, ""),                                  # name matches, apostrophe differs
    ("The Lighthouse Keeper's Daughter", ""),             # straight quote typed on Windows
    ("LIGHTH~1", "The Lighthouse Keeper\u2019s Daughter"),  # opaque 8.3 name, metadata agrees
])
def test_printed_title_page_wins_over_the_file_name(fake_engine, name, metadata):
    job = fake_engine.job
    job.set_progress(title=name)
    job.write_json("pages.json", _pages())
    if metadata:
        job.source_pdf.write_bytes(_pdf_with_title(metadata.replace("\u2019", "'")))
    book = segment.run(fake_engine)
    assert book["title"] == PRINTED
    # One title page: the printed title and byline fold into the generated one.
    assert title_page_entries(book) == ["ch01-p001", "ch01-p002"]
    assert job.read_json("book.json")["title"] == PRINTED


def test_unrelated_name_and_metadata_fall_back_to_a_clean_file_name(fake_engine):
    job = fake_engine.job
    job.set_progress(title="Kniha_pro_mamku_%5Bfinal%5D_-_Copy_(2)")
    job.write_json("pages.json", _pages())
    job.source_pdf.write_bytes(_pdf_with_title("Microsoft Word - Document1.docx"))
    book = segment.run(fake_engine)
    assert book["title"] == "Kniha pro mamku [final]"
    assert title_page_entries(book) == []


def test_download_name_is_not_judged_as_copied_english_prose(fake_engine):
    """The mock/real translator may leave an opaque name alone; it must not abort the book."""
    job = fake_engine.job
    job.set_progress(title=DOWNLOAD_NAME)
    job.write_json("pages.json", _pages())
    book = segment.run(fake_engine)
    source = source_entries(book)
    assert source["book-title"] == PRINTED
    title = {"book-title": source["book-title"]}
    assert suspect_entries(title, title, "en") == []
    # The raw stem itself reads as copied English ("the", "by", "and", "with").
    raw = {"book-title": DOWNLOAD_NAME}
    assert suspect_entries(raw, raw, "en") == ["book-title"]
