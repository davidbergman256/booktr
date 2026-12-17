"""A JPEG's own ICC profile must not override the PDF image's /DeviceRGB.

PDF viewers and PDFium ignore an APP2 ICC_PROFILE inside a DCTDecode stream
when the image dictionary names a colour space. Passing such a JPEG through
to Typst made it tag the picture with the embedded profile (Adobe RGB,
ProPhoto, a phone's Display P3): colours shifted and the publication audit
stopped the whole book with "Unexpected illustration".
"""
import io
import re
import struct

import pytest
from PIL import Image, ImageChops, ImageStat

from booktr.engine import Engine, ingest

PROSE = ("The pale moth rests on the bark of an old oak and waits for the evening.",
         "Its wings carry fine grey scales that match the lichen around it.",
         "Collectors find it most often in the warm weeks of early summer.")


def _xyz(x, y, z):
    return b"XYZ " + bytes(4) + b"".join(struct.pack(">i", round(v * 65536)) for v in (x, y, z))


def wide_gamut_profile() -> bytes:
    """A minimal ICC v2 RGB matrix/TRC profile with ProPhoto primaries."""
    text = b"Wide gamut test\0"
    desc = (b"desc" + bytes(4) + struct.pack(">I", len(text)) + text
            + bytes(8) + bytes(3) + bytes(67))
    curve = b"curv" + bytes(4) + struct.pack(">IH", 1, int(1.8 * 256)) + bytes(2)
    tags = [(b"desc", desc), (b"wtpt", _xyz(.9642, 1, .8249)), (b"rXYZ", _xyz(.7977, .2880, 0)),
            (b"gXYZ", _xyz(.1352, .7119, 0)), (b"bXYZ", _xyz(.0313, .0001, .8249)),
            (b"rTRC", curve), (b"gTRC", curve), (b"bTRC", curve)]
    offset, table, data = 128 + 4 + 12 * len(tags), b"", b""
    for signature, body in tags:
        body += bytes(-len(body) % 4)
        table += signature + struct.pack(">II", offset + len(data), len(body))
        data += body
    size = offset + len(data)
    header = (struct.pack(">I", size) + bytes(4) + bytes([2, 0x10, 0, 0]) + b"mntrRGB XYZ "
              + bytes(12) + b"acsp" + bytes(24) + bytes(4) + _xyz(.9642, 1, .8249)[8:]
              + bytes(4) + bytes(16) + bytes(28))
    assert len(header) == 128
    return header + struct.pack(">I", len(tags)) + table + data


def moth_jpeg(profile: bytes | None) -> bytes:
    picture = Image.new("RGB", (240, 160), (196, 120, 64))
    for x in range(240):
        for y in range(60, 100):
            picture.putpixel((x, y), (40 + x // 2, 150, 210 - x // 3))
    stream = io.BytesIO()
    picture.save(stream, "JPEG", quality=92, **({"icc_profile": profile} if profile else {}))
    return stream.getvalue()


def device_rgb_pdf(jpeg: bytes) -> bytes:
    """Hand-written PDF: prose and the JPEG placed as /DeviceRGB /DCTDecode."""
    lines = [b"BT /F1 12 Tf 72 760 Td 16 TL"] + [b"(%s) '" % line.encode() for line in PROSE] + [b"ET"]
    content = b"\n".join(lines) + b"\nq 240 0 0 160 150 420 cm /Im1 Do Q"
    width, height = Image.open(io.BytesIO(jpeg)).size
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> /XObject << /Im1 6 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB"
        b" /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n%s\nendstream"
        % (width, height, len(jpeg), jpeg),
    ]
    out, offsets = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_profile_segments_are_dropped_and_samples_kept():
    profile = wide_gamut_profile()
    tagged = moth_jpeg(profile)
    with Image.open(io.BytesIO(tagged)) as picture:
        assert picture.info["icc_profile"] == profile
    clean = ingest._without_icc(tagged)
    assert ingest._has_icc(tagged) and not ingest._has_icc(clean)
    with Image.open(io.BytesIO(clean)) as picture, Image.open(io.BytesIO(tagged)) as original:
        assert "icc_profile" not in picture.info
        assert ImageChops.difference(picture.convert("RGB"), original.convert("RGB")).getbbox() is None
    untagged = moth_jpeg(None)
    assert ingest._without_icc(untagged) == untagged
    assert ingest._without_icc(b"\x89PNG\r\n") is None
    assert ingest._without_icc(tagged[:40]) is None  # truncated headers


@pytest.mark.parametrize("profile", [wide_gamut_profile(), None], ids=["wide-gamut", "untagged"])
def test_device_rgb_jpeg_keeps_its_source_colours(job, config, profile):
    from mock_api import MockApi

    jpeg = moth_jpeg(profile)
    job.source_pdf.write_bytes(device_rgb_pdf(jpeg))
    api = MockApi()
    api.translate = lambda text: "CZ: " + re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)
    config.output_dir = str(job.dir)
    Engine(job, api, config).run()  # the audit raised "Unexpected illustration"

    asset, = job.read_json("book.json")["images"]
    exported = (job.dir / asset["path"]).read_bytes()
    assert asset["path"].endswith(".jpg") and not ingest._has_icc(exported)
    import pypdfium2 as pdfium

    with Image.open(io.BytesIO(jpeg)) as source:
        expected = source.convert("RGB").resize((48, 32))
    document = pdfium.PdfDocument(job.dir / "book.pdf")
    try:
        # PDFium applies the colour profile Typst attached to the picture.
        shown, = [obj for page in document
                  for obj in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE], max_depth=15)]
        with shown.get_bitmap(render=True).to_pil() as picture:
            rendered = picture.convert("RGB").resize((48, 32))
    finally:
        document.close()
    assert max(ImageStat.Stat(ImageChops.difference(expected, rendered)).mean) < 4


def test_resumed_job_rebuilds_a_profiled_passthrough(job, config):
    """Jobs extracted before the fix kept the profile in their .jpg asset."""
    from mock_api import MockApi

    job.source_pdf.write_bytes(device_rgb_pdf(moth_jpeg(wide_gamut_profile())))
    api = MockApi()
    api.translate = lambda text: "CZ: " + re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)
    config.output_dir = str(job.dir)
    Engine(job, api, config).run()
    assert ingest.artifacts_valid(job)
    asset, = job.read_json("book.json")["images"]
    (job.dir / asset["path"]).write_bytes(moth_jpeg(wide_gamut_profile()))
    assert not ingest.artifacts_valid(job)
