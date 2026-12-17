"""MRC scans: 1-bit stencil layers (text, stamps, handwriting) over a paper background."""
import pytest

from booktr.engine import ingest


def _mrc_pdf(path, pages, *, ocr_layer):
    """Hand-written PDF of MRC-compressed scanned pages.

    Each page paints a page-sized yellowed paper RGB raster, then coloured 1-bit
    /ImageMask stencils cropped to their ink (text block, red stamp, blue note)
    and optionally a small continuous-tone picture region. With ``ocr_layer``
    an invisible (render mode 3) OCR text layer is drawn, as scanners do.
    ``pages`` lists ``(kind, pixel_w, pixel_h, x, y, w, h, colour)`` per page.
    """
    objects, kids = [], []

    def add(body):
        objects.append(body)
        return len(objects)

    add(b"")  # catalog placeholder
    pages_ref = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    paper = bytearray()
    for y in range(110):
        for x in range(85):
            shade = 18 if (x * 7 + y * 13) % 29 == 0 else 0  # foxing
            paper += bytes([226 - shade, 212 - shade, 160 - shade])
    background = add(b"<< /Type /XObject /Subtype /Image /Width 85 /Height 110 /ColorSpace /DeviceRGB "
                     b"/BitsPerComponent 8 /Length %d >>\nstream\n" % len(paper) + bytes(paper) + b"\nendstream")
    for placements in pages:
        resources = [f"/Bg {background} 0 R"]
        content = ["q 612 0 0 792 0 0 cm /Bg Do Q"]
        for n, (kind, pw, ph, x, y, w, h, colour) in enumerate(placements):
            if kind == "mask":
                row = bytes([0xAA, 0x55] * ((pw + 15) // 16))[: (pw + 7) // 8]
                data = row * ph
                head = (f"<< /Type /XObject /Subtype /Image /Width {pw} /Height {ph} /ImageMask true "
                        f"/BitsPerComponent 1 /Decode [1 0] /Length {len(data)} >>")
            else:
                data = bytes((px * 37 + row * 11) % 256 for row in range(ph) for px in range(pw) for _ in range(3))
                head = (f"<< /Type /XObject /Subtype /Image /Width {pw} /Height {ph} /ColorSpace /DeviceRGB "
                        f"/BitsPerComponent 8 /Length {len(data)} >>")
            ref = add(head.encode() + b"\nstream\n" + data + b"\nendstream")
            resources.append(f"/Im{n} {ref} 0 R")
            content.append(f"q {colour} rg {w} 0 0 {h} {x} {y} cm /Im{n} Do Q")
        if ocr_layer:
            content.append("BT 3 Tr /F1 11 Tf 90 650 Td (It was a grey morning when the coach left the town.) Tj "
                           "0 -14 Td (The road wound through the hills towards the old abbey.) Tj ET")
        stream = "\n".join(content).encode()
        contents = add(f"<< /Length {len(stream)} >>".encode() + b"\nstream\n" + stream + b"\nendstream")
        kids.append(add(f"<< /Type /Page /Parent {pages_ref} 0 R /MediaBox [0 0 612 792] "
                        f"/Resources << /Font << /F1 {font} 0 R >> /XObject << {' '.join(resources)} >> >> "
                        f"/Contents {contents} 0 R >>".encode()))
    objects[0] = f"<< /Type /Catalog /Pages {pages_ref} 0 R >>".encode()
    objects[pages_ref - 1] = (f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>"
                              .encode())
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


@pytest.mark.parametrize("ocr_layer", [True, False])
def test_mrc_stencil_layers_over_a_scan_background_are_not_reprinted(fake_engine, ocr_layer):
    job = fake_engine.job
    _mrc_pdf(job.source_pdf, [
        # Title page: text block, red library stamp, blue handwritten note.
        [("mask", 300, 390, 140, 300, 320, 414, "0.2 0.18 0.15"),
         ("mask", 112, 112, 210, 130, 175, 175, "0.75 0.1 0.1"),
         ("mask", 96, 20, 226, 86, 144, 29, "0.1 0.2 0.7")],
        # Body page: text block, a tall margin note and a woodcut picture region.
        [("mask", 360, 260, 70, 420, 468, 337, "0.2 0.18 0.15"),
         ("mask", 46, 236, 540, 300, 50, 368, "0.1 0.2 0.7"),
         ("rgb", 120, 90, 180, 120, 240, 180, "0 0 0")],
    ], ocr_layer=ocr_layer)
    pages = ingest.run(fake_engine)
    assert fake_engine.api.call_count("OCR") == 2
    assert all(page["blocks"] for page in pages)
    roles = [[image["role"] for image in page["images"]] for page in pages]
    # Paper background and every stencil layer belong to the scan; only the
    # continuous-tone woodcut is artwork.
    assert roles[0] == ["scan_background"] * 4
    assert roles[1][:3] == ["scan_background"] * 3
    illustrations = [image for page in pages for image in page["images"] if image["role"] == "illustration"]
    assert len(illustrations) == 1 and illustrations[0]["source_page"] == 2
