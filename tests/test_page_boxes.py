"""Pages whose visible box is not the MediaBox at 0,0 read like any other.

Fixture: a hand-written four-page book whose pages all LOOK the same in every
viewer (396 x 612 pt), but whose page geometry differs:
  * printer's files: MediaBox larger than the page, CropBox = TrimBox, with a
    slug line and crop marks printed outside the CropBox (invisible);
  * MediaBox centred on the origin, [-198 -306 198 306], drawn in that space;
  * both at once (CropBox inside a MediaBox in negative coordinates).
Two pages carry a picture between two paragraphs; the two plain text pages
take PDFium's fast text path. Every paragraph must be
read whole, nothing outside the CropBox may leak, the running header must be
recognised, no page may be mistaken for a scan, and each picture must stay
between the paragraphs it sits between.
"""
from __future__ import annotations

import zlib

from booktr.engine import ingest

W, H = 396, 612
HEADER = "The Orchard at Hartwell"
SLUG = "PRINTER PROOF Black plate Hartwell_interior_v3.indd 14/03/2019"
PARAGRAPHS = [
    [["The first frost came to Hartwell in the second week",
      "of October, earlier than anyone in the valley could",
      "remember, and it silvered every branch by dawn."],
     ["Thomas Avery walked between the rows with his",
      "lantern held low, counting the apples that still hung",
      "from the late trees and trying not to think of it."]],
    [["His grandmother had planted the orchard in the",
      "year the railway reached the village, and every one",
      "of her trees still bore fruit in the cold autumn."],
     ["On Saturday a woman in a grey coat arrived on the",
      "noon train and asked the stationmaster the way to",
      "the farm, which caused a good deal of village talk."]],
    [["She introduced herself as Miss Clara Bell from the",
      "county agricultural society, and she said that she",
      "had come to see the oldest Bramley trees herself."],
     ["Thomas showed her the crooked tree by the stone",
      "wall, and she stood beneath it for a long while,",
      "writing in a small green notebook all afternoon."]],
    [["By the end of the month the whole village had come",
      "to help with the picking, children on the low",
      "branches and the men on the ladders until dusk."],
     ["That winter Thomas pruned the trees as his",
      "grandmother had taught him, and in the spring the",
      "blossom was so thick it looked like fresh snow."]],
]
# (MediaBox, CropBox or None, picture between the paragraphs)
GEOMETRY = [
    ((0, 0, 504, 720), (54, 54, 450, 666), True),
    ((-198, -306, 198, 306), None, False),
    ((-252, -360, 252, 360), (-198, -306, 198, 306), True),
    ((-198, -306, 198, 306), None, False),
]


def _picture() -> bytes:
    rows = []
    for y in range(40):
        rows.append(b"".join(bytes(((x * 6) % 256, (y * 6) % 256, 120 if (x // 8 + y // 8) % 2 else 200))
                             for x in range(60)))
    return zlib.compress(b"".join(rows))


def _content(origin, picture: bool, number: int, slug: bool) -> bytes:
    ox, oy = origin

    def text(x, top, size, value):
        return b"BT /F1 %d Tf 1 0 0 1 %.2f %.2f Tm (%s) Tj ET\n" % (
            size, ox + x, oy + H - top, value.encode("ascii"))

    ops = text(120, 40, 11, HEADER)
    top = 90
    for index, lines in enumerate(PARAGRAPHS[number - 1]):
        for line in lines:
            ops += text(54, top, 11, line)
            top += 15
        top += 14
        if index == 0 and picture:
            ops += b"q 240 0 0 160 %.2f %.2f cm /Im1 Do Q\n" % (ox + 78, oy + H - top - 160)
            top += 180
    ops += text(194, 580, 11, str(number))
    if slug:  # outside the CropBox: only printed on the press sheet
        ops += text(0, -30, 7, SLUG) + text(0, H + 30, 7, SLUG)
        ops += b"0 G 0.25 w %.2f %.2f m %.2f %.2f l S\n" % (ox - 40, oy, ox - 10, oy)
    return ops


def _pdf() -> bytes:
    picture = _picture()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /XObject /Subtype /Image /Width 60 /Height 40 /ColorSpace /DeviceRGB "
               b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % len(picture)
               + picture + b"\nendstream"]
    kids = []
    for number, (media, crop, has_picture) in enumerate(GEOMETRY, start=1):
        visible = crop or media
        content = _content(visible[:2], has_picture, number, slug=crop is not None)
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        boxes = b"/MediaBox [%d %d %d %d]" % media
        if crop:
            boxes += b" /CropBox [%d %d %d %d] /TrimBox [%d %d %d %d]" % (crop + crop)
        objects.append(b"<< /Type /Page /Parent 2 0 R %s /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> /XObject << /Im1 4 0 R >> >> >>"
                       % (boxes, len(objects)))
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(kids), len(kids))
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_offset_and_cropped_pages_read_like_ordinary_pages(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    assert len(pages) == len(GEOMETRY)
    for number, (page, (_, _, has_picture)) in enumerate(zip(pages, GEOMETRY), start=1):
        assert (page["width"], page["height"]) == (W, H)
        assert not page.get("ocr_image")
        paragraphs = [b for b in page["blocks"] if b["type"] == "paragraph"]
        texts = [b["text"] for b in paragraphs]
        assert texts == [" ".join(lines) for lines in PARAGRAPHS[number - 1]], (number, texts)
        for word in ("PRINTER", "indd", "Hartwell_interior_v3.indd", HEADER):
            assert word not in page["text"], (number, page["text"])
        for block in paragraphs:
            left, top, right, bottom = block["bbox"]
            assert 50 <= left < right <= W and 80 <= top < bottom <= 560, (number, block)
        pictures = [a for a in page["images"] if a["role"] == "illustration"]
        assert len(pictures) == (1 if has_picture else 0), (number, page["images"])
        if has_picture:
            _, picture_top, _, picture_bottom = pictures[0]["bbox"]
            assert paragraphs[0]["bbox"][3] <= picture_top < picture_bottom <= paragraphs[1]["bbox"][1]
