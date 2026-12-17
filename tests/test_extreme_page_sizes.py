"""Giant (A0, 200-inch banner) and tiny pages: bounded renders, whole drawings."""
from __future__ import annotations

import io

import pypdfium2 as pdfium
from PIL import Image

from booktr.engine import ingest

A4 = (595, 842)
A0 = (2384, 3370)
BANNER = (14400, 1008)  # 200 x 14 in, the PDF maximum width


def _pdf(pages: list[tuple[tuple[float, float], bytes]]) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None]
    kids = []
    for (width, height), content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R >>"
                       % (width, height, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _triangle(x: float, top: float, width: float, depth: float, colour: str) -> bytes:
    return (b"%s rg %.1f %.1f m %.1f %.1f l %.1f %.1f l h f\n"
            % (colour.encode(), x, top, x + width, top, x + width / 2, top - depth))


def _box(x: float, y: float, w: float, h: float) -> bytes:
    return b"0.2 0.5 0.3 rg %.1f %.1f %.1f %.1f re f\n" % (x, y, w, h)


COLOURS = ["0.8 0.2 0.2", "1 0.7 0.1", "0.1 0.4 0.8", "0.2 0.5 0.2"]


def _bunting(width: float, height: float) -> bytes:
    """Pennants 260 pt wide with 40 pt gaps along the top of a banner."""
    return b"".join(_triangle(k + 20, height - 40, 260, 220, COLOURS[(k // 300) % 4])
                    for k in range(0, int(width), 300))


def _vector_pictures(tmp_path, size, content):
    (tmp_path / "assets").mkdir(exist_ok=True)
    document = pdfium.PdfDocument(_pdf([(size, content)]))
    try:
        page = document[0]
        try:
            return ingest._vector_images(page, 1, tmp_path, 1, [])
        finally:
            page.close()
    finally:
        document.close()


def test_banner_bunting_is_one_picture_not_dozens(tmp_path):
    images = _vector_pictures(tmp_path, BANNER, _bunting(*BANNER))
    assert len(images) == 1
    left, top, right, bottom = images[0]["bbox"]
    assert right - left > BANNER[0] * .95 and bottom - top < 300
    with Image.open(tmp_path / images[0]["path"]) as picture:
        assert (picture.width - 1) * (picture.height - 1) <= ingest.RENDER_MAX_PIXELS
        assert max(picture.size) <= ingest.RENDER_MAX_SIDE + 1


def test_row_of_repeated_icons_on_a_book_page_is_one_picture(tmp_path):
    # Six 30 pt stars of a chapter ornament with 25 pt gaps (wider than the join gap).
    row = b"".join(_box(80 + 55 * n, 700, 30, 30) for n in range(6))
    images = _vector_pictures(tmp_path, A4, row)
    assert len(images) == 1


def test_separate_figures_stay_separate(tmp_path):
    # Two different drawings far apart on an A4 page, and on an A0 poster.
    a4 = _box(80, 600, 200, 150) + _box(300, 150, 120, 200)
    assert len(_vector_pictures(tmp_path, A4, a4)) == 2
    a0 = _box(300, 2200, 800, 600) + _box(1400, 600, 600, 900)
    assert len(_vector_pictures(tmp_path, A0, a0)) == 2
    # Three similar boxes in a row are too few for a decorative run.
    trio = b"".join(_box(60 + 180 * n, 500, 150, 150) for n in range(3))
    assert len(_vector_pictures(tmp_path, A4, trio)) == 3


def test_scattered_flower_parts_on_a_poster_join(tmp_path):
    # Petals 40 pt apart: one drawing at poster scale (12 pt was tuned for A4).
    petals = b"".join(_box(1000 + 140 * n, 2000, 100, 100) for n in range(3))
    stem = _box(1170, 1700, 30, 260)
    assert len(_vector_pictures(tmp_path, A0, petals + stem)) == 1


def _rendered_size(size) -> tuple[int, int]:
    document = pdfium.PdfDocument(_pdf([(size, _box(10, 10, 50, 50))]))
    try:
        page = document[0]
        try:
            with Image.open(io.BytesIO(ingest._render_png(page))) as picture:
                return picture.size
        finally:
            page.close()
    finally:
        document.close()


def test_page_renders_are_bounded_whatever_the_page_size():
    # Book pages keep the 160 dpi OCR render.
    for size in (A4, (252, 144)):  # and a business card
        rendered = _rendered_size(size)
        assert all(abs(px - pt * 160 / 72) <= 1 for px, pt in zip(rendered, size))
    for size in (A0, BANNER, (14400, 14400)):
        width, height = _rendered_size(size)
        # PDFium rounds each side up to whole pixels.
        assert (width - 1) * (height - 1) <= ingest.RENDER_MAX_PIXELS
        assert max(width, height) <= ingest.RENDER_MAX_SIDE + 1
        assert abs(width / height - size[0] / size[1]) < .05 * size[0] / size[1]


def test_oversized_saved_ocr_image_is_shrunk_before_sending(tmp_path):
    path = tmp_path / "p0003.png"
    Image.new("RGB", (5298, 7490), "white").save(path)
    data = ingest._bounded_png(path)
    with Image.open(io.BytesIO(data)) as picture:
        assert picture.width * picture.height <= ingest.RENDER_MAX_PIXELS
        assert abs(picture.width / picture.height - 5298 / 7490) < .01
    assert path.read_bytes() == data
    small = tmp_path / "a4.png"
    Image.new("RGB", (1322, 1871), "white").save(small)
    assert ingest._bounded_png(small) == small.read_bytes()
