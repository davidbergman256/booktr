"""Huge embedded pictures (2400 dpi plotter drawings, 200 Mpx phone photos).

They are rendered within ingest.IMAGE_MAX_PIXELS before any full-size bitmap
exists, so the asset, the Typst output and the publication audit stay small.
The budget is lowered here so the fixtures stay small and fast.
"""
from __future__ import annotations

import io
import zlib

import pypdfium2 as pdfium
import typst
from PIL import Image, ImageDraw, ImageStat

from booktr.engine import ingest

PROSE = ("The great yew to the north of the porch is thought to be older than the church itself, "
         "and the survey plan below shows it beside the lych gate.")


def _drawing(size: int) -> Image.Image:
    """A 1-bit line drawing: a frame, a diagonal and a filled block at bottom right."""
    picture = Image.new("1", (size, size), 1)
    draw = ImageDraw.Draw(picture)
    line = max(2, size // 100)
    draw.rectangle((0, 0, size - 1, size - 1), outline=0, width=line)
    draw.line((0, 0, size, size), fill=0, width=line)
    draw.rectangle((size * 3 // 4, size * 3 // 4, size * 9 // 10, size * 9 // 10), fill=0)
    return picture


def _image_pdf(width: int, height: int, filters: bytes, colour: bytes, bits: int, data: bytes) -> bytes:
    """One Letter page drawing one image XObject 300 x 300 pt."""
    content = b"q 300 0 0 300 150 300 cm /Im0 Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /XObject << /Im0 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s /BitsPerComponent %d "
        b"/Filter %s /Length %d >>\nstream\n" % (width, height, colour, bits, filters, len(data))
        + data + b"\nendstream",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _extract(tmp_path, pdf_bytes):
    (tmp_path / "assets").mkdir(exist_ok=True)
    document = pdfium.PdfDocument(pdf_bytes)
    try:
        page = document[0]
        try:
            assets = ingest._extract_images(page, 1, tmp_path)
            # The temporary rescale must not move the picture on the page.
            assert [round(v) for v in assets[0]["bbox"]] == [150, 192, 450, 492]
            return assets
        finally:
            page.close()
    finally:
        document.close()


def test_huge_bilevel_drawing_is_rendered_within_the_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "IMAGE_MAX_PIXELS", 1_000_000)
    rendered = []
    original = ingest._image_bitmap

    def spy(obj):
        bitmap, reduced = original(obj)
        rendered.append((bitmap.width, bitmap.height, reduced))
        return bitmap, reduced

    monkeypatch.setattr(ingest, "_image_bitmap", spy)
    size = 3000
    drawing = _drawing(size)
    pdf = _image_pdf(size, size, b"/FlateDecode", b"/DeviceGray", 1, zlib.compress(drawing.tobytes()))
    assets = _extract(tmp_path, pdf)
    assert len(assets) == 1 and assets[0]["role"] == "illustration" and assets[0].get("bilevel")
    # No full-resolution bitmap was ever rendered.
    (width, height, reduced), = rendered
    assert reduced and width * height <= 1_010_000
    with Image.open(tmp_path / assets[0]["path"]) as picture:
        assert abs(picture.width - picture.height) <= 1
        assert 990 <= picture.width <= 1001
        grey = picture.convert("L")
        # Whole drawing, not a strip and no black band: ink only in the block.
        bands = [ImageStat.Stat(grey.crop((0, k * grey.height // 5, grey.width, (k + 1) * grey.height // 5))).mean[0]
                 for k in range(5)]
        assert all(150 < band < 255 for band in bands)
        block = grey.crop((grey.width * 78 // 100, grey.height * 78 // 100,
                           grey.width * 87 // 100, grey.height * 87 // 100))
        assert ImageStat.Stat(block).mean[0] < 40
    assert ingest._oversized(tmp_path / assets[0]["path"]) is False


def test_huge_photo_stays_a_jpeg_when_reduced(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "IMAGE_MAX_PIXELS", 1_000_000)
    photo = Image.new("RGB", (2000, 1500), (90, 140, 210))
    ImageDraw.Draw(photo).rectangle((0, 900, 2000, 1500), fill=(60, 110, 50))
    data = io.BytesIO()
    photo.save(data, "JPEG", quality=90)
    pdf = _image_pdf(2000, 1500, b"/DCTDecode", b"/DeviceRGB", 8, data.getvalue())
    assets = _extract(tmp_path, pdf)
    assert assets[0]["path"].endswith(".jpg")
    with Image.open(tmp_path / assets[0]["path"]) as picture:
        assert picture.format == "JPEG" and picture.width * picture.height <= 1_010_000
        assert abs(picture.width / picture.height - 300 / 300) < .02  # displayed square
        top = picture.getpixel((picture.width // 2, picture.height // 10))
        bottom = picture.getpixel((picture.width // 2, picture.height * 9 // 10))
        assert top[2] > 180 and bottom[1] > bottom[2]


def test_ordinary_pictures_keep_their_native_resolution(tmp_path):
    drawing = _drawing(1200)
    pdf = _image_pdf(1200, 1200, b"/FlateDecode", b"/DeviceGray", 1, zlib.compress(drawing.tobytes()))
    assets = _extract(tmp_path, pdf)
    with Image.open(tmp_path / assets[0]["path"]) as picture:
        assert picture.size == (1200, 1200)


def _booklet(job, size):
    _drawing(size).save(job.dir / "plan.png")
    source = job.dir / "source.typ"
    source.write_text('#set page(paper: "us-letter")\n= The Churchyard\n' + PROSE + "\n\n"
                      '#image("plan.png", width: 60%)\n\n' + PROSE + "\n", encoding="utf-8")
    job.source_pdf.write_bytes(typst.compile(str(source)))


def test_resumed_job_extracts_an_oversized_picture_again(fake_engine, monkeypatch):
    job = fake_engine.job
    _booklet(job, 1600)
    monkeypatch.setattr(ingest, "IMAGE_MAX_PIXELS", 10_000_000)
    first = ingest.run(fake_engine)
    path = job.dir / first[0]["images"][0]["path"]
    with Image.open(path) as picture:
        assert picture.size == (1600, 1600)
    assert ingest.artifacts_valid(job)
    # A job extracted before the budget existed: its picture is now oversized.
    monkeypatch.setattr(ingest, "IMAGE_MAX_PIXELS", 1_000_000)
    assert not ingest.artifacts_valid(job)
    again = ingest.run(fake_engine)
    assert [b["text"] for b in again[0]["blocks"]] == [b["text"] for b in first[0]["blocks"]]
    with Image.open(job.dir / again[0]["images"][0]["path"]) as picture:
        assert picture.width * picture.height <= 1_010_000
    assert ingest.artifacts_valid(job)
    assert fake_engine.api.call_count("OCR") == 0
