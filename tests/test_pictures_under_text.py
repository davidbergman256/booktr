"""Pictures under live text on digital pages: backgrounds, watermarks, plates, labelled maps.

A raster under visible, decodable native text is not a scan. Scanners and
OCR tools hide their text layer (render mode 3, or painted beneath the page
image); a Word watermark, a paper-texture background, a plate with its
caption beside it and a map with live labels all keep the native text.
"""
from __future__ import annotations

import zlib

from booktr.engine import ingest

LETTER = (612, 792)
PROSE = ["The harbour was quiet in the early morning light.", "Boats rocked gently against the old stone pier.",
         "A fisherman mended his nets beside the customs house.", "Gulls circled above the market stalls and roofs.",
         "Nobody in the town remembered a calmer summer."]


def _gray(width, height, pixel) -> tuple[int, int, bytes]:
    return width, height, bytes(pixel(x, y) for y in range(height) for x in range(width))


WATERMARK = _gray(60, 60, lambda x, y: 236 if 20 <= abs(x - 30) + abs(y - 30) <= 24 else 252)
PARCHMENT = _gray(60, 78, lambda x, y: 232 if (x * 7 + y * 3) % 5 else 238)
MAP = _gray(80, 64, lambda x, y: 110 if y > 30 + x // 8 else 225)
PLATE = _gray(58, 73, lambda x, y: 40 + (x * 3 + y * 5) % 180)
SCAN = _gray(61, 79, lambda x, y: 40 if y % 6 < 2 and 5 < x < 55 else 245)


def _text(lines, x, top, mode=0, size=9):
    ops = [b"BT /F1 %d Tf %d Tr" % (size, mode)]
    for n, line in enumerate(lines):
        ops.append(b"1 0 0 1 %d %d Tm (%s) Tj" % (x, top - 14 * n, line.encode("ascii")))
    ops.append(b"ET\n")
    return b" ".join(ops)


def _image(name, box):
    x, y, w, h = box
    return b"q %d 0 0 %d %d %d cm /%s Do Q\n" % (w, h, x, y, name.encode("ascii"))


def _pdf(pages: list[bytes], images: dict[str, tuple[int, int, bytes]]) -> bytes:
    """Hand-written PDF; every page may draw any of the named gray images."""
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    refs = []
    for name, (iw, ih, pixels) in images.items():
        data = zlib.compress(pixels)
        objects.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                       b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n" % (iw, ih, len(data))
                       + data + b"\nendstream")
        refs.append(b"/%s %d 0 R" % (name.encode("ascii"), len(objects)))
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> /XObject << %s >> >> >>"
                       % (*LETTER, len(objects), b" ".join(refs)))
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


WM_BOX = (156, 246, 300, 300)  # Word picture watermark behind the body text, 19% of the page


def _roles(page):
    return {a["id"]: a["role"] for a in page["images"] if a["id"].startswith("img-")}


def test_pictures_under_visible_text_keep_digital_pages_native(fake_engine):
    pages = [
        # 1. Prose printed over a washed-out watermark.
        _image("WM", WM_BOX) + _text(["The Painted Coast"], 220, 700, size=20) + _text(PROSE * 2, 80, 520),
        # 2. Watermark, then a large map (40%) with live labels and an inside
        #    caption painted over it; prose above and below it.
        _image("WM", WM_BOX) + _text(PROSE[:3], 80, 740) + _image("MAP", (72, 230, 468, 420))
        + _text(["Lighthouse", "Old pier"], 400, 520) + _text(["Figure 2. Map of the old town."], 200, 240)
        + _text(PROSE[3:], 80, 200),
        # 3. Full-page plate (90%) with its caption in the margin below it.
        _image("PLATE", (16, 60, 580, 720)) + _text(["Plate I. The storm of 1881, oil on canvas."], 200, 30),
        # 4. Afterword printed over a page-sized paper texture.
        _image("PAPER", (0, 0, 612, 792)) + _text(["Afterword"], 72, 700, size=16) + _text(PROSE * 2, 72, 660),
        # 5. A scan whose visible OCR layer is painted beneath the page image.
        _text(PROSE * 2, 72, 700) + _image("SCAN", (0, 0, 612, 792)),
    ]
    fake_engine.job.source_pdf.write_bytes(_pdf(pages, {"WM": WATERMARK, "MAP": MAP, "PLATE": PLATE,
                                                       "PAPER": PARCHMENT, "SCAN": SCAN}))

    result = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 1  # only the real scan
    assert _roles(result[0]) == {"img-p0001-001": "scan_background"}
    assert _roles(result[1]) == {"img-p0002-001": "scan_background", "img-p0002-002": "illustration"}
    assert _roles(result[2]) == {"img-p0003-001": "illustration"}
    assert _roles(result[3]) == {"img-p0004-001": "scan_background"}
    assert _roles(result[4]) == {"img-p0005-001": "scan_background"}
    text = [" ".join(b["text"] for b in page["blocks"]) for page in result]
    assert "Figure 2. Map of the old town." in text[1] and "calmer summer" in text[1]
    assert "Plate I. The storm of 1881" in text[2]
    assert "Afterword" in text[3] and "customs house" in text[3]
    assert not result[3].get("ocr_image")


def test_hidden_text_over_a_large_picture_still_marks_a_scan(fake_engine):
    # The same map-sized raster under an invisible OCR layer is a scan.
    page = _text(PROSE[:2], 80, 740) + _image("MAP", (72, 230, 468, 420)) + _text(PROSE * 3, 80, 600, mode=3)
    fake_engine.job.source_pdf.write_bytes(_pdf([page, page], {"MAP": MAP}))

    result = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 2
    assert all(_roles(page) == {f"img-p000{n}-001": "scan_background"} for n, page in enumerate(result, 1))
