"""Scanned photo plates: a photograph that fills the leaf, or carries its caption
printed inside it, is an illustration, not a whole-page facsimile of prose."""
from __future__ import annotations

import json
import random

import pytest
from PIL import Image, ImageDraw

from booktr.engine import ingest
from booktr.errors import BookTrError

W, H = 420, 600


def _scan(tmp_path, photo, *, caption=None, prose=False):
    """A grey-paper scan with a noisy 'photograph' in ``photo`` (0-1000 units)."""
    (tmp_path / "assets").mkdir(exist_ok=True)
    page = Image.new("L", (W, H), 236)
    rng = random.Random(7)
    x0, y0, x1, y1 = (round(v / 1000 * (W if k % 2 == 0 else H)) for k, v in enumerate(photo))
    if not prose:
        tile = Image.new("L", (x1 - x0, y1 - y0))
        tile.putdata([min(220, max(10, 60 + (y * 120) // (y1 - y0) + rng.randint(-40, 40)))
                      for y in range(y1 - y0) for _ in range(x1 - x0)])
        page.paste(tile, (x0, y0))
    draw = ImageDraw.Draw(page)
    if prose:
        for y in range(40, H - 40, 14):
            draw.text((30, y), "The harbour was quiet that winter and the boats lay idle.", fill=20)
    if caption:
        cx0, cy0, cx1, cy1 = (round(v / 1000 * (W if k % 2 == 0 else H)) for k, v in enumerate(caption))
        draw.text((cx0, cy0), "Plate II. Herring boats drying their nets.",
                  fill=250 if not prose and photo[3] >= caption[3] else 20)
    page.convert("RGB").save(tmp_path / "page.png")
    return {"index": 3, "ocr_image": "page.png", "width": 419.5, "height": 595.3,
            "images": [{"role": "scan_background", "source_page": 3, "bbox": [0, 0, 419.5, 595.3]}]}


def _ocr(figure, caption, text="Plate II. Herring boats drying their nets in the outer harbour, 1911."):
    return json.dumps({"blocks": [{"type": "paragraph", "text": text, "bbox": caption}],
                       "footnotes": [], "footnote_continuations": [],
                       "figures": [{"bbox": figure}], "decorative_cover": False})


def _figure(page, tmp_path):
    figures = [image for image in page["images"] if image["role"] == "illustration"]
    assert len(figures) == 1
    with Image.open(tmp_path / figures[0]["path"]) as crop:
        return crop.size


def test_plate_filling_most_of_the_leaf_keeps_photo_and_caption(tmp_path):
    figure, caption = [25, 23, 975, 934], [48, 944, 952, 962]
    metadata = _scan(tmp_path, figure, caption=caption)
    page = ingest._normalize_ocr(_ocr(figure, caption), metadata, tmp_path)
    assert [b["text"] for b in page["blocks"]] == [
        "Plate II. Herring boats drying their nets in the outer harbour, 1911."]
    width, height = _figure(page, tmp_path)
    assert width / height == pytest.approx((950 * W) / (911 * H), rel=.02)


def test_full_bleed_plate_with_caption_printed_inside_is_kept(tmp_path):
    figure, caption = [0, 0, 1000, 1000], [34, 956, 966, 976]
    metadata = _scan(tmp_path, figure, caption=caption)
    page = ingest._normalize_ocr(_ocr(figure, caption), metadata, tmp_path)
    assert len(page["blocks"]) == 1
    assert _figure(page, tmp_path) == (W, H)


def test_page_of_type_returned_as_a_figure_is_still_refused(tmp_path):
    # The model calls a page of prose a figure: only one short line is
    # transcribed, but the crop is type on paper, not a picture.
    metadata = _scan(tmp_path, [0, 0, 1000, 1000], caption=[34, 956, 966, 976], prose=True)
    with pytest.raises(BookTrError, match="whole-page figure"):
        ingest._normalize_ocr(_ocr([0, 0, 1000, 1000], [34, 956, 966, 976]), metadata, tmp_path)
    with pytest.raises(BookTrError, match="overlaps transcribed text"):
        ingest._normalize_ocr(_ocr([100, 100, 900, 900], [120, 850, 880, 880]), metadata, tmp_path)


def test_photo_with_prose_or_unplaced_text_inside_is_still_refused(tmp_path):
    figure = [0, 0, 1000, 1000]
    metadata = _scan(tmp_path, figure)
    long_text = " ".join(["The boats lay idle all winter in the outer harbour."] * 6)
    with pytest.raises(BookTrError, match="whole-page figure"):
        ingest._normalize_ocr(_ocr(figure, [30, 200, 980, 400], long_text), metadata, tmp_path)
    with pytest.raises(BookTrError, match="whole-page figure"):
        ingest._normalize_ocr(_ocr(figure, None), metadata, tmp_path)
    with pytest.raises(BookTrError, match="overlaps transcribed text"):
        ingest._normalize_ocr(_ocr([20, 20, 980, 800], [30, 200, 960, 400], long_text), metadata, tmp_path)
