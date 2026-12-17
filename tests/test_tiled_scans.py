"""Issue #2: image-only pages printed as many small rasters must be OCR'd; mixed scripts, false success."""
import json

import pdfplumber
import pytest
import typst
from PIL import Image, ImageDraw

from booktr.engine import Engine, ingest, publication, segment, typeset
from booktr.errors import BookTrError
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



def _tiled_scan(job, pages=2, columns=2, rows=10):
    """Mimic "Microsoft Print to PDF": each page is many adjacent JPEG/PNG tiles, no text."""
    width, height = 300, 400
    body = f"#set page(width: {width}pt, height: {height}pt, margin: 0pt)\n"
    for page_no in range(pages):
        scan = Image.new("RGB", (width * 2, height * 2), "white")
        draw = ImageDraw.Draw(scan)
        for line in range(12):
            draw.rectangle([60, 40 + line * 22, 540, 52 + line * 22], fill="#333333")
        draw.ellipse([120, 360 + page_no * 10, 480, 600], fill="#bcd6e8", outline="#7a5230", width=6)
        draw.rectangle([60, 640, 540, 652], fill="#333333")
        tile_w, tile_h = scan.width // columns, scan.height // rows
        for row in range(rows):
            for column in range(columns):
                name = f"tile-{page_no}-{row}-{column}.png"
                scan.crop((column * tile_w, row * tile_h, (column + 1) * tile_w,
                           (row + 1) * tile_h)).save(job.dir / name)
                body += (f'#place(top + left, dx: {column * width / columns}pt, dy: {row * height / rows}pt, '
                         f'image("{name}", width: {width / columns}pt, height: {height / rows}pt))\n')
        if page_no < pages - 1:
            body += "#pagebreak()\n"
    source = job.dir / "tiles.typ"
    source.write_text(body, encoding="utf-8")
    job.source_pdf.write_bytes(typst.compile(str(source)))


def test_union_coverage_counts_overlaps_once_and_ignores_gaps():
    strips = [[0, row * 10, 100, row * 10 + 10] for row in range(10)]
    assert ingest._union_coverage(strips, 100, 100) == pytest.approx(1)
    overlapping = [[0, 0, 100, 60], [0, 40, 100, 100], [10, 10, 90, 90]]
    assert ingest._union_coverage(overlapping, 100, 100) == pytest.approx(1)
    # Overlapping halves covering 80% must not be counted as 120%.
    assert ingest._union_coverage([[0, 0, 100, 80], [0, 0, 100, 40]], 100, 100) < .85
    # Every other line of a page is a text-line raster, not a whole scan.
    assert ingest._union_coverage(strips[::2], 100, 100) < .85


def test_tiled_print_driver_scan_is_ocred_as_whole_pages(job, config):
    _tiled_scan(job)
    api = MockApi()
    api.ocr_text = json.dumps({
        "blocks": [{"type": "heading", "text": "Shared Coastlines", "bbox": [100, 40, 900, 80]},
                   {"type": "paragraph", "text": "Scholars admired the old harbour charts.",
                    "bbox": [100, 90, 900, 330]},
                   {"type": "paragraph", "text": "Figure 1. The western sea.", "bbox": [100, 790, 900, 820]}],
        "footnotes": [], "figures": [{"bbox": [190, 440, 810, 760]}], "decorative_cover": False,
    })
    config.output_dir = str(job.dir)
    Engine(job, api, config).run()
    assert api.calls.count("OCR") == 2
    book = job.read_json("book.json")
    # The first page is the start of the article, not a decorative cover.
    assert book["cover"] is None
    assert sum(len(ch["paragraphs"]) for ch in book["chapters"]) == 4
    shown = [a for a in book["images"] if a["role"] not in ("scan_background", "cover_artwork")]
    # One intact figure per page, cropped from the whole page, never 20 strips.
    assert [a["id"].split("-")[0] for a in shown] == ["figure", "figure"]
    assert job.read_json("publication.json")["images"] == 2


def test_tiled_scan_without_any_readable_text_is_not_reported_as_done(job, config):
    _tiled_scan(job)
    api = MockApi()
    api.ocr_text = '{"blocks":[],"footnotes":[],"figures":[]}'
    config.output_dir = str(job.dir)
    with pytest.raises(BookTrError) as error:
        Engine(job, api, config).run()
    assert error.value.code == "bad_pdf"
    assert not (job.dir / "book.pdf").exists()
    assert "TRANSLATE" not in api.calls


def test_mixed_rtl_words_pass_the_typeset_audit(fake_engine):
    job = fake_engine.job
    book = segment.build_book(["Notes on the map of the western sea.\n\nAnother paragraph here."],
                              "Map", "en")
    final = {"book-title": "Mapa",
             "ch01-p001": "Hebrejské poznámky: ים התיכון, Střední moře. Místní jména المغرب, מפה, "
                          "الإدريسي a Γεωγραφικὴ Ὑφήγησις.",
             "ch01-p002": "Další odstavec 1987 שנת היא zde."}
    job.write_json("book.json", book)
    job.write_json("final.json", final)
    fake_engine.config.output_dir = str(job.dir)
    typeset.run(fake_engine)
    # Right-to-left letters are still verified, independent of visual order.
    changed = {**final, "ch01-p001": final["ch01-p001"].replace("המ", "הנ").replace("מפה", "מפנ")}
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(job.dir / "book.pdf", book, changed)
    with pytest.raises(BookTrError, match="Rendered PDF text"):
        publication.audit(job.dir / "book.pdf", book, {**final, "ch01-p002": "Další odstavec zde."})
