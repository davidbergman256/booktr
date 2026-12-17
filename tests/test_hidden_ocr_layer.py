"""Searchable scans whose invisible OCR layer is garbage or misaligned."""
import io
import json

import pytest
from PIL import Image, ImageDraw

from booktr.engine import Engine, ingest, segment
from mock_api import MockApi

GARBAGE = ["%CHAPTERONE^ Tbc 1lqbfhoii5c kceper bocl r0iof ,5ceri",
           "0 bpl5 f0r c1everi cl0y5 .pl5eca %f05orriconewb0 .kcc10",
           "Tbc 1lqbfhoii5c kceper bocl r0iof ,5ceri 0 bpl5 f0r c1ever"]


def _jpeg(width, height, shade):
    picture = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(picture)
    for y in range(20, height - 20, 14):
        draw.rectangle((20, y, width - 20, y + 6), fill=shade)
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=80)
    return picture.size, buffer.getvalue()


def _searchable_scan(path, render_mode, strips, pages=2):
    """A small book page placed on Letter paper with a text layer beside it.

    Mode 3 is the invisible layer scanners add for search; mode 0 is the same
    text printed for the reader (a native page with a large illustration).
    """
    objects = {1: b"<< /Type /Catalog /Pages 2 0 R >>",
               3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    kids = []
    number = 4
    for n in range(pages):
        (w, h), data = _jpeg(330, 500, (40 + 30 * n, 40, 40))
        tiles = 4 if strips else 1
        names, draw = [], []
        for t in range(tiles):
            if strips:
                tile = Image.open(io.BytesIO(data)).crop((0, t * h // 4, w, (t + 1) * h // 4))
                buffer = io.BytesIO()
                tile.save(buffer, format="JPEG", quality=80)
                (tw, th), tdata = tile.size, buffer.getvalue()
            else:
                (tw, th), tdata = (w, h), data
            objects[number] = (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d "
                               b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode "
                               b"/Length %d >>\nstream\n" % (tw, th, len(tdata)) + tdata + b"\nendstream")
            names.append(b"/Im%d %d 0 R" % (t, number))
            top = 580 - t * 500 // tiles
            draw.append(b"q 330 0 0 %d 100 %d cm /Im%d Do Q" % (500 // tiles, top - 500 // tiles, t))
            number += 1
        text = b"BT %d Tr /F1 9 Tf 72 712 Td " % render_mode + b" 0 -12 Td ".join(
            b"(" + line.encode("latin-1") + b") Tj" for line in GARBAGE) + b" ET"
        content = b"\n".join(draw + [text])
        objects[number] = b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"
        objects[number + 1] = (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                               b"/Resources << /Font << /F1 3 0 R >> /XObject << " + b" ".join(names)
                               + b" >> >> /Contents %d 0 R >>" % number)
        kids.append(b"%d 0 R" % (number + 1))
        number += 2
    objects[2] = b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"] /Count %d >>" % pages
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for key in sorted(objects):
        offsets[key] = len(out)
        out += b"%d 0 obj\n" % key + objects[key] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for key in sorted(objects):
        out += b"%010d 00000 n \n" % offsets[key]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))


@pytest.mark.parametrize("strips", [False, True])
def test_invisible_garbage_layer_over_scan_is_ocred_not_trusted(fake_engine, strips):
    job = fake_engine.job
    _searchable_scan(job.source_pdf, 3, strips)
    fake_engine.api.ocr_text = json.dumps({"blocks": [
        {"type": "paragraph", "text": "The keeper walked to the lighthouse.", "bbox": [60, 80, 940, 300]}],
        "figures": []})
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 2
    for page in pages:
        assert [b["text"] for b in page["blocks"]] == ["The keeper walked to the lighthouse."]
        assert page["images"] and all(a["role"] == "scan_background" for a in page["images"])
    book = segment.build_book(pages, "Keeper", "en")
    text = json.dumps(book, ensure_ascii=False)
    assert "1lqbfhoii5c" not in text and "CHAPTERONE" not in text
    assert not book["cover"]
    assert all(image["role"] == "scan_background" for image in book["images"])


def test_visible_text_beside_large_illustration_stays_native(fake_engine):
    job = fake_engine.job
    _searchable_scan(job.source_pdf, 0, strips=False)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 0
    assert all(a["role"] == "illustration" for p in pages for a in p["images"])
    assert "kceper" in pages[1]["text"]


def test_hidden_layer_scan_publishes_only_ocr_translation(job, config):
    import pdfplumber

    _searchable_scan(job.source_pdf, 3, strips=True)
    api = MockApi()
    api.ocr_text = json.dumps({"blocks": [
        {"type": "paragraph", "text": "Keeper paragraph recovered by OCR.", "bbox": [60, 80, 940, 300]}],
        "figures": []})
    config.output_dir = str(job.dir)
    output = Engine(job, api, config).run()
    assert api.call_count("OCR") == 2
    with pdfplumber.open(output) as pdf:
        assert not any(page.images for page in pdf.pages)
        text = "\n".join(page.extract_text() or "" for page in pdf.pages)
    assert "CZ: Keeper paragraph recovered by OCR." in text
    assert "kceper" not in text
