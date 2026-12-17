"""Pictures that are lines of print on pages with a native text layer.

A Word book with inserted scanned pages (no OCR layer) under a lending
platform's visible licence stamp, and a pasted screenshot of two prose
paragraphs below native text: both are body text to OCR and translate, not a
page decoration to drop or an English picture to reprint. Artwork, a grid of
boxes and a photo on the same kind of page stay illustrations.
"""
from __future__ import annotations

import pytest
from PIL import Image, ImageDraw, ImageFont

from booktr.engine import ingest
from test_pictures_under_text import PROSE, _image, _pdf, _text

STAMP = ["Licensed to reader card 2210 0457 1182 by Linden County Digital Library on 02 Nov 2026.",
         "Personal use only. Redistribution, printing for sale or public display is not permitted."]
SCANNED = ("The fulling shed stood below the sawmill on a short race of its own and the cloth was "
           "soaked in water and fuller's earth before heavy wooden hammers lifted by the turning "
           "shaft pounded it for hours. Women brought their cloth in the autumn and collected it a "
           "week later, shrunken and felted and much warmer than it had been before.").split()


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow without the scalable default font
        pytest.skip("Pillow lacks a scalable default font")


def _printed(width, height, margin, top, size, words, per_line, background=240, ink=30):
    """A gray raster of left-aligned lines of words, like a scan or a screenshot."""
    picture = Image.new("L", (width, height), background)
    draw = ImageDraw.Draw(picture)
    font = _font(size)
    y = top
    for start in range(0, len(words), per_line):
        draw.text((margin, y), " ".join(words[start:start + per_line]), fill=ink, font=font)
        y += int(size * 1.6)
    if background > 200:
        draw.rectangle((0, 0, width // 40, height), fill=90)  # a book gutter's shadow
    return picture


def _gray(picture) -> tuple[int, int, bytes]:
    return picture.width, picture.height, picture.tobytes()


def _boxes():
    picture = Image.new("L", (700, 500), 255)
    draw = ImageDraw.Draw(picture)
    for row in range(6):
        for column in range(10):
            x, y = 40 + column * 64, 40 + row * 72
            draw.rectangle((x, y, x + 30, y + 40), outline=0, width=2)
    return picture


def _photo():
    return Image.linear_gradient("L").resize((600, 400)).rotate(20, fillcolor=120)


def test_scans_under_a_stamp_and_prose_screenshots_are_ocrd(fake_engine):
    scan = _printed(850, 1100, 110, 140, 24, SCANNED * 2, 9)
    shot = _printed(900, 420, 24, 20, 28, SCANNED, 8, background=247, ink=35)
    stamp = _text(STAMP, 120, 80, size=8)
    pages = [
        _text(["The Mills of Linden Creek"], 160, 700, size=20) + _text(PROSE * 3, 72, 640) + stamp,
        # Inserted scanned page: the stamp is the only live text over it.
        _image("SCAN", (0, 0, 612, 792)) + stamp,
        # Native paragraphs with a pasted screenshot of two more below them.
        _text(PROSE * 2, 72, 720) + _image("SHOT", (72, 300, 468, 218)) + stamp,
        # Native prose with artwork that is no text: a grid of boxes, a photo.
        _text(PROSE * 2, 72, 720) + _image("BOXES", (72, 330, 300, 214)) + _image("PHOTO", (380, 330, 160, 107))
        + stamp,
    ]
    images = {"SCAN": _gray(scan), "SHOT": _gray(shot), "BOXES": _gray(_boxes()), "PHOTO": _gray(_photo())}
    fake_engine.job.source_pdf.write_bytes(_pdf(pages, images))

    result = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 2
    assert not result[0].get("ocr_image") and not result[0]["cover"]
    assert result[1]["ocr_image"] and result[2]["ocr_image"]
    # Neither text picture is reprinted as an English illustration.
    assert all(a["role"] == "scan_background" for page in result[1:3] for a in page["images"])
    assert not result[3].get("ocr_image")
    assert {a["id"]: a["role"] for a in result[3]["images"]} == {
        "img-p0004-001": "illustration", "img-p0004-002": "illustration"}
    assert "calmer summer" in " ".join(b["text"] for b in result[3]["blocks"])


def test_text_lines_tell_print_from_artwork(tmp_path):
    scan = tmp_path / "scan.png"
    _printed(850, 1100, 110, 140, 24, SCANNED * 2, 9).save(scan)
    dark = tmp_path / "dark.png"
    _printed(900, 420, 24, 20, 28, SCANNED, 8, background=20, ink=230).save(dark)
    boxes, photo = tmp_path / "boxes.png", tmp_path / "photo.png"
    _boxes().save(boxes)
    _photo().save(photo)

    assert ingest._text_lines(scan) >= 8
    assert ingest._text_lines(dark) >= ingest.TEXT_RASTER_LINES  # dark-mode screenshot
    assert ingest._text_lines(boxes) == 0
    assert ingest._text_lines(photo) == 0
    # Lines covered by live text painted over the picture do not count.
    assert ingest._text_lines(scan, [(0.0, 1.0)]) == 0
