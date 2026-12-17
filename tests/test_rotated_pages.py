"""Sideways text and /Rotate pages are read and exported as the reader sees them."""
from __future__ import annotations

import io
import re

import pypdfium2 as pdfium
import pytest
from PIL import Image

from booktr.engine import ingest
from booktr.engine.typeset import compile_typ

SURVEY = ("The survey of the channel was completed in the spring by a team from the Admiralty, "
          "who measured the depth of the water at every hundred yards between the breakwater and the open sea.")
SOUNDINGS = ("Their soundings showed that the channel had narrowed by almost a third since the previous "
             "survey, and they recommended that the harbour authority begin dredging before the autumn storms.")


@pytest.mark.parametrize("angle", ["-90deg", "90deg", "180deg"])
def test_text_turned_by_its_matrix_reads_as_paragraphs(fake_engine, angle):
    # A landscape appendix printed sideways in a portrait book, with no page
    # /Rotate: glyph columns must not become one-letter "lines".
    source = fake_engine.job.dir / "sideways.typ"
    source.write_text(f'''#set page(paper: "a5", margin: 18mm)
#set text(size: 11pt)
#set par(first-line-indent: 1em)
Upright opening prose sits on the first page and reads in the normal direction.
#pagebreak()
#rotate({angle}, reflow: true)[#block(width: {"110mm" if angle == "180deg" else "170mm"})[
= Survey of the channel

{SURVEY}

{SOUNDINGS}
]]
''', encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)
    pages = ingest.run(fake_engine)
    blocks = [(block["type"], block["text"]) for block in pages[1]["blocks"]]
    assert blocks == [("heading", "Survey of the channel"), ("paragraph", SURVEY), ("paragraph", SOUNDINGS)]
    assert fake_engine.api.calls == []
    width, height = pages[1]["width"], pages[1]["height"]
    for block in pages[1]["blocks"]:  # boxes stay in page coordinates
        x0, top, x1, bottom = block["bbox"]
        assert 0 <= x0 < x1 <= width and 0 <= top < bottom <= height


def _figure_pdf(tmp_path, rotation: int) -> pdfium.PdfDocument:
    # A portrait picture: red top half, blue bottom half.
    picture = Image.new("RGB", (60, 120), (30, 60, 200))
    picture.paste((200, 30, 30), (0, 0, 60, 60))
    picture.save(tmp_path / "figure.png")
    source = tmp_path / "figure.typ"
    source.write_text('#set page(width: 300pt, height: 400pt, margin: 0pt)\n'
                      '#place(top + left, dx: 40pt, dy: 70pt)[#image("figure.png", width: 60pt)]\n',
                      encoding="utf-8")
    compile_typ(source, tmp_path / "figure.pdf")
    pdf = pdfium.PdfDocument(str(tmp_path / "figure.pdf"))
    pdf[0].set_rotation(rotation)
    out = io.BytesIO()
    pdf.save(out)
    pdf.close()
    return pdfium.PdfDocument(out.getvalue())


def _painted_box(page) -> tuple[float, float, float, float]:
    bitmap = page.render(scale=1)
    rendered = bitmap.to_pil().convert("RGB")
    left, top, right, bottom = Image.eval(rendered, lambda v: 255 - v).getbbox()
    return left, top, right, bottom


@pytest.mark.parametrize("rotation, red_at", [(0, (.5, .25)), (90, (.75, .5)),
                                              (180, (.5, .75)), (270, (.25, .5))])
def test_illustration_on_rotated_page_is_exported_upright_in_displayed_place(tmp_path, rotation, red_at):
    (tmp_path / "assets").mkdir()
    pdf = _figure_pdf(tmp_path, rotation)
    page = pdf[0]
    try:
        [asset] = ingest._extract_images(page, 1, tmp_path)
        assert asset["role"] == "illustration"
        assert asset["bbox"] == pytest.approx(_painted_box(page), abs=1.5)
        with Image.open(tmp_path / asset["path"]) as exported:
            exported = exported.convert("RGB")
            portrait = rotation in (0, 180)
            assert (exported.height > exported.width) == portrait
            red = exported.getpixel((int(exported.width * red_at[0]), int(exported.height * red_at[1])))
            assert red[0] > 150 and red[2] < 100
    finally:
        page.close()
        pdf.close()


def test_sideways_stored_scan_with_rotate_covers_the_displayed_page(tmp_path):
    # Scanners often store a portrait page as a landscape raster plus /Rotate 90.
    (tmp_path / "assets").mkdir()
    scan = Image.new("L", (1200, 800), 245)
    buffer = io.BytesIO()
    scan.save(buffer, format="PDF", resolution=200)
    pdf = pdfium.PdfDocument(buffer.getvalue())
    pdf[0].set_rotation(90)
    rotated = io.BytesIO()
    pdf.save(rotated)
    pdf.close()
    pdf = pdfium.PdfDocument(rotated.getvalue())
    page = pdf[0]
    try:
        width, height = page.get_size()
        assert height > width
        [asset] = ingest._extract_images(page, 1, tmp_path)
        assert asset["bbox"] == pytest.approx([0, 0, width, height])
        assert asset["role"] == "scan_background"
        with Image.open(tmp_path / asset["path"]) as exported:
            assert exported.size == (800, 1200)
    finally:
        page.close()
        pdf.close()


def test_upright_page_with_sideways_margin_note_keeps_body_order(fake_engine):
    source = fake_engine.job.dir / "margin.typ"
    source.write_text(f'''#set page(paper: "a5", margin: 18mm)
#set text(size: 11pt)
{SURVEY}

{SOUNDINGS}
#place(left + horizon, dx: -14mm)[#rotate(-90deg, reflow: true)[Printed in the harbour office archive]]
''', encoding="utf-8")
    compile_typ(source, fake_engine.job.source_pdf)
    pages = ingest.run(fake_engine)
    texts = [block["text"] for block in pages[0]["blocks"]]
    assert texts[:2] == [SURVEY, SOUNDINGS]
    assert "Printed in the harbour office archive" in texts
    assert not [text for text in texts if re.fullmatch(r"\S{1,2}", text)]
