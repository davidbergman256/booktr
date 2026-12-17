"""Image-only pages printed as many small rasters (issue #2) must be OCR'd."""
import json

import pdfplumber
import typst
from PIL import Image, ImageDraw

from booktr.engine import Engine, ingest
from mock_api import MockApi


def _box(x0, y0, x1, y1):
    return {"bbox": [x0, y0, x1, y1], "role": "illustration"}


def test_tile_detection_separates_scans_from_picture_pages():
    width, height = 600, 800
    strips = [_box(60, 80 + 20 * n, 60 + 400 - 9 * n, 94 + 20 * n) for n in range(8)]
    photo = _box(60, 300, 540, 620)
    assert ingest._scan_tiles([*strips, photo], width, height) == strips
    grid = [_box(300 * c, 80 * r, 300 * (c + 1), 80 * (r + 1)) for r in range(10) for c in range(2)]
    assert ingest._scan_tiles(grid, width, height) == grid
    gallery = [_box(40 + 180 * c, 100 + 250 * r, 200 + 180 * c, 320 + 250 * r) for r in range(2) for c in range(3)]
    assert ingest._scan_tiles(gallery, width, height) == []
    assert ingest._scan_tiles([photo, _box(60, 700, 90, 712), _box(500, 700, 540, 712)], width, height) == []


def _line_strip(path, words):
    image = Image.new("L", (24 * len(words), 40), 255)
    ImageDraw.Draw(image).text((2, 12), words, fill=0)
    image.save(path)


def _per_line_scan(job):
    """Two pages, every text line its own raster strip, page two with a photo."""
    places = []
    for page in (1, 2):
        lines = 12 if page == 1 else 6
        for n in range(lines):
            name = f"line-{page}-{n}.png"
            _line_strip(job.dir / name, "Scanned words of a printed line " + "x" * (n % 5))
            places.append(f'#place(dx: 50pt, dy: {60 + 18 * n}pt, image("{name}", width: {380 - 11 * n}pt))')
        name = f"folio-{page}.png"
        _line_strip(job.dir / name, str(page))
        places.append(f'#place(dx: 290pt, dy: 560pt, image("{name}", height: 12pt))')
        if page == 2:
            photo = Image.new("RGB", (900, 600), "#6b8fb3")
            ImageDraw.Draw(photo).ellipse((200, 150, 700, 450), fill="#3d6b3a")
            photo.save(job.dir / "photo.png")
            places.append('#place(dx: 50pt, dy: 200pt, image("photo.png", width: 320pt))')
        if page == 1:
            places.append("#pagebreak()")
    source = job.dir / "source.typ"
    source.write_text('#set page(width: 420pt, height: 595pt, margin: 0pt)\n' + "\n".join(places),
                      encoding="utf-8")
    job.source_pdf.write_bytes(typst.compile(str(source)))


def test_per_line_raster_pages_are_ocred_and_keep_their_photo(job, config):
    _per_line_scan(job)
    with pdfplumber.open(job.source_pdf) as source:
        assert not any(page.chars for page in source.pages)
        assert [len(page.images) for page in source.pages] == [13, 8]
    api = MockApi()
    api.ocr_text = json.dumps({"blocks": [{"type": "heading", "text": "Chapter One"},
                                          {"type": "paragraph", "text": "Scanned words of a printed line."}],
                               "figures": [], "decorative_cover": False})
    config.output_dir = str(job.dir)
    output = Engine(job, api, config).run()
    assert api.call_count("OCR") == 2
    pages = job.read_json("pages.json")
    assert all(page["blocks"] for page in pages)
    assert job.read_json("book.json")["cover"] is None
    shown = [a for page in pages for a in page["images"] if a["role"] != "scan_background"]
    assert [a["source_page"] for a in shown] == [2]
    with pdfplumber.open(output) as pdf:
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        images = [image for page in pdf.pages for image in page.images]
    assert text.count("CZ: Scanned words of a printed line.") == 2
    # Only the photograph, at (PDFium-rendered) native resolution; no line strips.
    assert len(images) == 1 and abs(images[0]["srcsize"][0] - 900) <= 2
