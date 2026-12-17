"""Bilevel scanner output: sparse trimmed page masks and pixel-sized pages."""
import io

import pypdfium2 as pdfium
import typst
from PIL import Image, ImageDraw

from booktr.engine import ingest


def _text_strip(path, width, height):
    """A 1-bit raster that looks like a few lines of printed text."""
    picture = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(picture)
    for top in range(4, height - 8, 14):
        draw.rectangle((6, top, width - 6, top + 7), fill=0)
    picture.save(path)


def _sparse_pages(job, *, text_page=False):
    """Title, copyright line and dedication as small trimmed image masks.

    Each mask covers far less than a third of its page, like the output of
    MRC/JBIG2 compressors that crop the page image to its ink bounding box.
    """
    _text_strip(job.dir / "title.png", 600, 160)
    _text_strip(job.dir / "notice.png", 900, 40)
    _text_strip(job.dir / "line.png", 500, 24)
    pages = ['#align(center)[#image("title.png", width: 60%)]',
             '#place(bottom + center)[#image("notice.png", width: 80%)]',
             '#align(center + horizon)[#image("line.png", width: 40%)]']
    if text_page:
        pages.append("A native English paragraph long enough to be the body of an ordinary digital book.")
    source = job.dir / "source.typ"
    source.write_text('#set page(paper: "a5", margin: 18mm)\n' + "\n#pagebreak()\n".join(pages),
                      encoding="utf-8")
    job.source_pdf.write_bytes(typst.compile(str(source)))


def test_sparse_image_only_pages_of_a_scan_are_ocred_not_kept_as_pictures(fake_engine):
    job = fake_engine.job
    _sparse_pages(job)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 3
    assert all(page["blocks"] for page in pages)
    assert all(image["role"] == "scan_background" for page in pages for image in page["images"])
    assert pages[0]["cover"] is None


def test_scan_resumed_from_old_extraction_ocrs_sparse_pages(fake_engine, monkeypatch):
    job = fake_engine.job
    _sparse_pages(job)
    with monkeypatch.context() as m:
        # Earlier releases treated these pages as native illustrations.
        m.setattr(ingest, "_has_text_layer", lambda pdf: True)
        old = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    assert not any(page["blocks"] for page in old)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 3
    assert all(page["blocks"] for page in pages)


def test_small_picture_page_of_a_native_book_stays_an_illustration(fake_engine):
    job = fake_engine.job
    _sparse_pages(job, text_page=True)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    assert pages[1]["images"][0]["role"] == "illustration"
    assert pages[3]["blocks"]


def test_page_render_is_bounded_when_mediabox_is_in_pixels(tmp_path):
    # A 600 dpi letter scan whose DPI was lost: the MediaBox is 5100x6600 pt.
    path = tmp_path / "pixels.pdf"
    Image.new("1", (5100, 6600), 1).save(path, resolution=72)
    document = pdfium.PdfDocument(str(path))
    try:
        page = document[0]
        assert page.get_size() == (5100, 6600)
        with Image.open(io.BytesIO(ingest._render_png(page))) as png:
            assert max(png.size) <= ingest.MAX_RENDER_SIDE
            assert min(png.size) > 1500
        page.close()
    finally:
        document.close()
