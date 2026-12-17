"""AES-encrypted books with unusual crypt filters are read in full (corpus FA08-encrypted-mixed-crypt-filters).

The fixtures are hand-written standard-security V4/R4 (AESV2) PDFs with an EMPTY user password,
as Acrobat and MuPDF open them without asking, but with valid crypt-filter choices that PDFium and
pdfminer mishandle (ISO 32000-1, 7.6.5):
  * the picture opts out of encryption with its own /Crypt /Identity filter: PDFium decrypted the
    clear JPEG into noise and the illustration came out blank, reported as success;
  * the ToUnicode CMap opts out too: pdfminer raised "/Crypt filter is unsupported" ('unknown');
  * /StmF and /StrF differ: PDFium answered "password required" and the book was refused as
    locked with a password.
"""
import hashlib
import io

import pytest

from booktr.engine import ingest
from booktr.errors import BookTrError
from test_encrypted_pdf import FILE_ID, PERMISSIONS, _security

BODY = "The orchard was quiet in the early morning light near the old stone wall."
CRYPT_IDENTITY = b"/DecodeParms [<< /Type /CryptFilterDecodeParms /Name /Identity >> null]"
TO_UNICODE = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Test def "
              b"1 begincodespacerange <00> <FF> endcodespacerange 1 beginbfrange <20> <7E> <0020> "
              b"endbfrange endcmap CMapName currentdict /CMap defineresource pop end end")


def _jpeg() -> bytes:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (300, 200), (120, 190, 240))
    ImageDraw.Draw(image).rectangle([0, 120, 299, 199], fill=(40, 150, 40))
    ImageDraw.Draw(image).ellipse([130, 60, 170, 100], fill=(220, 20, 20))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def _aes(key: bytes, number: int, data: bytes) -> bytes:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    object_key = hashlib.md5(key + number.to_bytes(3, "little") + b"\0\0sAlT").digest()
    iv = bytes(range(16, 32))
    padder = padding.PKCS7(128).padder()
    encryptor = Cipher(algorithms.AES(object_key), modes.CBC(iv)).encryptor()
    return iv + encryptor.update(padder.update(data) + padder.finalize()) + encryptor.finalize()


def _book(stmf: str = "StdCF", strf: str = "StdCF", clear_picture: bool = True, user: bytes = b"") -> bytes:
    key, o_value, u_value = _security(user, b"owner")

    def stream(number, data, extra=b"", clear=False):
        body = data if clear or stmf == "Identity" else _aes(key, number, data)
        return b"<< /Length %d %s >>\nstream\n" % (len(body), extra) + body + b"\nendstream"

    def string(number, text: bytes) -> bytes:
        return b"<%s>" % (text if strf == "Identity" else _aes(key, number, text)).hex().encode()

    jpeg = _jpeg()
    content = (b"BT /F1 11 Tf 40 760 Td (%s) Tj ET q 300 0 0 200 150 400 cm /Im1 Do Q" % BODY.encode())
    picture_filter = b"/Filter [/Crypt /DCTDecode] " + CRYPT_IDENTITY if clear_picture else b"/Filter /DCTDecode"
    cmap_filter = b"/Filter [/Crypt] " + CRYPT_IDENTITY.replace(b" null", b"") if clear_picture else b""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> /XObject << /Im1 6 0 R >> >> >>",
        stream(4, content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 9 0 R >>",
        stream(6, jpeg, b"/Type /XObject /Subtype /Image /Width 300 /Height 200 /ColorSpace /DeviceRGB "
               b"/BitsPerComponent 8 " + picture_filter, clear=clear_picture),
        b"<< /Filter /Standard /V 4 /R 4 /Length 128 /P %d /O <%s> /U <%s> "
        b"/CF << /StdCF << /Type /CryptFilter /CFM /AESV2 /AuthEvent /DocOpen /Length 16 >> >> "
        b"/StmF /%s /StrF /%s >>" % (PERMISSIONS, o_value.hex().encode(), u_value.hex().encode(),
                                     stmf.encode(), strf.encode()),
        b"<< /Title " + string(8, b"The Orchard") + b" /Author " + string(8, b"Margaret Hollis") + b" >>",
        stream(9, TO_UNICODE, cmap_filter, clear=clear_picture),
    ]
    out = bytearray(b"%PDF-1.6\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Info 8 0 R /Encrypt 7 0 R /ID [<%s> <%s>] >>\n"
            b"startxref\n%d\n%%%%EOF\n" % (len(objects) + 1, FILE_ID.hex().encode(), FILE_ID.hex().encode(), xref))
    return bytes(out)


def _colours(path):
    from PIL import Image

    with Image.open(path) as image:
        data = image.convert("RGB").resize((30, 20)).tobytes()
    pixels = [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]
    sky = sum(1 for r, g, b in pixels if b > 200 and g > 150 and r < 170)
    green = sum(1 for r, g, b in pixels if g > r + 40 and g > b + 40)
    red = sum(1 for r, g, b in pixels if r > 150 and g < 90 and b < 90)
    return sky / len(pixels), green / len(pixels), red


def test_fixture_reproduces_the_reader_failures():
    import pypdfium2 as pdfium

    with pytest.raises(pdfium.PdfiumError):  # "password required" for StmF != StrF
        pdfium.PdfDocument(_book(stmf="Identity", clear_picture=False))
    document = pdfium.PdfDocument(_book())
    try:
        # PDFium ignores the picture's own /Crypt /Identity filter: no sky, no grass.
        page = document[0].render().to_pil().crop((150, 242, 450, 442))
        out = io.BytesIO()
        page.save(out, "PNG")
        sky, green, _ = _colours(out)
        assert sky < .1 and green < .1
    finally:
        document.close()


@pytest.mark.parametrize("stmf,strf,clear_picture", [
    ("StdCF", "StdCF", True),       # picture and ToUnicode opt out with /Crypt /Identity
    ("Identity", "StdCF", False),   # strings encrypted only
    ("StdCF", "Identity", False),   # streams encrypted only
])
def test_book_with_unusual_crypt_filters_is_read_in_full(fake_engine, stmf, strf, clear_picture):
    fake_engine.job.source_pdf.write_bytes(_book(stmf, strf, clear_picture))

    pages = ingest.run(fake_engine)

    page = pages[0]
    assert BODY in page["text"]
    pictures = [a for a in page["images"] if a["role"] != "scan_background"]
    assert len(pictures) == 1, page["images"]
    sky, green, red = _colours(fake_engine.job.dir / pictures[0]["path"])
    assert sky > .3 and green > .2 and red > 0, (sky, green, red)


def test_mixed_crypt_filters_with_a_real_open_password_are_still_refused(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_book(stmf="Identity", clear_picture=False, user=b"garden"))

    with pytest.raises(BookTrError) as caught:
        ingest.run(fake_engine)
    assert caught.value.code == "encrypted"
