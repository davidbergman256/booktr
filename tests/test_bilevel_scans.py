"""Bilevel scanner output: sparse page masks trimmed to their ink bounding box."""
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
    MRC/JBIG2/CCITT compressors that crop the page image to its ink.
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
    # No text layer anywhere: every page is printed text that only OCR can read.
    assert fake_engine.api.call_count("OCR") == 3
    assert all(page["blocks"] for page in pages)
    assert all(image["role"] == "scan_background" for page in pages for image in page["images"])
    # The English title page is transcribed, not kept as an untranslated cover.
    assert pages[0]["cover"] is None


def test_small_picture_page_of_a_native_book_stays_an_illustration(fake_engine):
    job = fake_engine.job
    _sparse_pages(job, text_page=True)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    assert pages[1]["images"][0]["role"] == "illustration"
    assert pages[3]["blocks"]


def _mask_pdf(path, pages):
    """Hand-written PDF: each page draws 1-bit /ImageMask or RGB images, no text.

    ``pages`` lists, per page, ``(kind, pixel_w, pixel_h, x, y, w, h)`` with
    ``kind`` "mask" (bilevel ink trimmed to its bounding box) or "rgb".
    """
    objects, kids = [], []

    def add(body):
        objects.append(body)
        return len(objects)

    add(b"")  # catalog placeholder
    pages_ref = add(b"")
    for placements in pages:
        resources, content = [], []
        for n, (kind, pw, ph, x, y, w, h) in enumerate(placements):
            if kind == "mask":
                row = bytes([0xAA, 0x55] * ((pw + 15) // 16))[: (pw + 7) // 8]
                data = row * ph
                head = (f"<< /Type /XObject /Subtype /Image /Width {pw} /Height {ph} /ImageMask true "
                        f"/BitsPerComponent 1 /Decode [1 0] /Length {len(data)} >>")
            else:
                data = bytes([40, 110, 60]) * (pw * ph)
                head = (f"<< /Type /XObject /Subtype /Image /Width {pw} /Height {ph} /ColorSpace /DeviceRGB "
                        f"/BitsPerComponent 8 /Length {len(data)} >>")
            ref = add(head.encode() + b"\nstream\n" + data + b"\nendstream")
            resources.append(f"/Im{n} {ref} 0 R")
            content.append(f"q 0 g {w} 0 0 {h} {x} {y} cm /Im{n} Do Q")
        stream = "\n".join(content).encode()
        contents = add(f"<< /Length {len(stream)} >>".encode() + b"\nstream\n" + stream + b"\nendstream")
        kids.append(add(f"<< /Type /Page /Parent {pages_ref} 0 R /MediaBox [0 0 612 792] "
                        f"/Resources << /XObject << {' '.join(resources)} >> >> /Contents {contents} 0 R >>".encode()))
    objects[0] = f"<< /Type /Catalog /Pages {pages_ref} 0 R >>".encode()
    objects[pages_ref - 1] = (f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>"
                              .encode())
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def test_trimmed_bilevel_masks_of_a_scan_are_ocred_and_pictures_kept(fake_engine):
    job = fake_engine.job
    _mask_pdf(job.source_pdf, [
        # Title page: a block of lettering, 29 % of the page, not strip-shaped.
        [("mask", 240, 360, 180, 300, 240, 370)],
        # Copyright notice: one small line at the foot of the page.
        [("mask", 400, 16, 100, 60, 400, 16)],
        # Body page: bilevel text above a small colour photograph.
        [("mask", 300, 200, 80, 420, 450, 300), ("rgb", 60, 40, 200, 120, 180, 120)],
    ])
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 3
    assert all(page["blocks"] for page in pages)
    assert pages[0]["cover"] is None
    roles = [[image["role"] for image in page["images"]] for page in pages]
    assert roles == [["scan_background"], ["scan_background"], ["scan_background", "illustration"]]
    assert not any("bilevel" in image for page in pages for image in page["images"])
