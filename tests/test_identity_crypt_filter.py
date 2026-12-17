"""Streams an encrypted PDF stores in the clear are read as such (corpus FA09-crypt-filter-identity-streams).

The fixture is a hand-written AES-128 (V4/R4, AESV2) PDF with an owner password only. The content
stream of page 2 and the picture on page 1 carry a per-stream ``/Filter [/Crypt /FlateDecode]``
with an Identity crypt filter: they are NOT encrypted (ISO 32000-1, 7.4.10 and 7.6.5), as
"partial encryption" exporters leave page content, fonts or pictures readable for indexing.
PDFium AES-"decrypted" those plain bytes into noise (blank page, missing picture) and pdfminer
raised "/Crypt filter is unsupported", which surfaced as an uncategorized error.
"""
import hashlib
import io
import zlib

import pytest

from booktr.engine import ingest
from booktr.engine.segment import build_book
from booktr.errors import categorize

PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")
FILE_ID = bytes(range(16))
PERMISSIONS = -3904  # no print, copy or modify
WIDTH, HEIGHT = 612, 792
FIRST = "The carpenter set his plane on the bench and looked out at the rain over the harbour."
SECOND = "By the second winter the little boat was finished and painted a deep sea green."
IDENTITY = b"/Filter [/Crypt /FlateDecode] /DecodeParms [<< /Type /CryptFilterDecodeParms /Name /Identity >> null]"


def _rc4(key: bytes, data: bytes) -> bytes:
    s, j = list(range(256)), 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    out, i, j = bytearray(), 0, 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(byte ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def _rc4_rounds(key: bytes, data: bytes) -> bytes:
    for round_ in range(20):
        data = _rc4(bytes(b ^ round_ for b in key), data)
    return data


def _security() -> tuple[bytes, bytes]:
    """File key and encryption dictionary, standard handler V4/R4 AESV2 (algorithms 2, 3, 5)."""
    digest = hashlib.md5((b"owner" + PAD)[:32]).digest()
    for _ in range(50):
        digest = hashlib.md5(digest).digest()
    o_value = _rc4_rounds(digest, PAD)
    digest = hashlib.md5(PAD + o_value + PERMISSIONS.to_bytes(4, "little", signed=True) + FILE_ID).digest()
    for _ in range(50):
        digest = hashlib.md5(digest).digest()
    key = digest
    u_value = _rc4_rounds(key, hashlib.md5(PAD + FILE_ID).digest()) + bytes(16)
    return key, (b"<< /Filter /Standard /V 4 /R 4 /Length 128 /P %d "
                 b"/CF << /StdCF << /Type /CryptFilter /CFM /AESV2 /AuthEvent /DocOpen /Length 16 >> >> "
                 b"/StmF /StdCF /StrF /StdCF /O <%s> /U <%s> >>"
                 % (PERMISSIONS, o_value.hex().encode(), u_value.hex().encode()))


def _aes128(key: bytes, number: int, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    object_key = hashlib.md5(key + number.to_bytes(3, "little") + b"\0\0sAlT").digest()
    iv = hashlib.md5(b"iv%d" % number).digest()
    pad = 16 - len(data) % 16
    encryptor = Cipher(algorithms.AES(object_key), modes.CBC(iv)).encryptor()
    return iv + encryptor.update(data + bytes([pad]) * pad) + encryptor.finalize()


def _text(y: float, text: str, size: float = 11) -> bytes:
    return b"BT /F1 %g Tf 1 0 0 1 72 %g Tm (%s) Tj ET\n" % (size, y, text.encode("latin-1"))


def _picture() -> bytes:
    """A 60x40 picture: red above, green below."""
    return (b"\xd0\x20\x20" * 60) * 20 + (b"\x30\xa0\x40" * 60) * 20


def _partly_encrypted_pdf() -> bytes:
    key, encrypt = _security()
    first = (_text(720, "Chapter One: The Boat", 18) + _text(690, FIRST)
             + b"q 240 0 0 160 72 420 cm /Im1 Do Q\n")
    second = _text(720, "Chapter Two: The Sea", 18) + _text(690, SECOND)
    sealed = _aes128(key, 5, first)
    plain_page, plain_picture = zlib.compress(second), zlib.compress(_picture())
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 5 0 R "
               b"/Resources << /Font << /F1 7 0 R >> /XObject << /Im1 8 0 R >> >> >>" % (WIDTH, HEIGHT),
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 6 0 R "
               b"/Resources << /Font << /F1 7 0 R >> >> >>" % (WIDTH, HEIGHT),
               b"<< /Length %d >>\nstream\n" % len(sealed) + sealed + b"\nendstream",
               b"<< /Length %d %s >>\nstream\n" % (len(plain_page), IDENTITY) + plain_page + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /XObject /Subtype /Image /Width 60 /Height 40 /ColorSpace /DeviceRGB "
               b"/BitsPerComponent 8 /Length %d %s >>\nstream\n" % (len(plain_picture), IDENTITY)
               + plain_picture + b"\nendstream",
               encrypt]
    out, offsets = bytearray(b"%PDF-1.6\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Encrypt 9 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, FILE_ID.hex().encode(), FILE_ID.hex().encode(), xref))
    return bytes(out)


def test_fixture_reproduces_the_reader_failures(tmp_path):
    import pdfplumber
    import pypdfium2 as pdfium

    path = tmp_path / "partly.pdf"
    path.write_bytes(_partly_encrypted_pdf())
    document = pdfium.PdfDocument(str(path))  # no password needed
    try:
        assert "rain over the harbour" in document[0].get_textpage().get_text_range()
        copy = ingest._without_security(document)
    finally:
        document.close()
    assert copy is not None
    with pdfplumber.open(io.BytesIO(copy)) as pdf, pytest.raises(Exception, match="Crypt"):
        pdf.pages[1].extract_text()
    # Given the source path, ingest decrypts it itself (engine.decrypt) and
    # keeps the Identity crypt-filtered streams in the clear.
    document = pdfium.PdfDocument(str(path))
    try:
        restored = ingest._without_security(document, path)
    finally:
        document.close()
    assert restored is not None and b"/Crypt" not in restored
    document = pdfium.PdfDocument(restored)
    try:
        assert "sea green" in document[1].get_textpage().get_text_range()
    finally:
        document.close()
    with pdfplumber.open(io.BytesIO(restored)) as pdf:
        assert "sea green" in pdf.pages[1].extract_text()


def test_identity_filtered_streams_are_read_in_the_clear(fake_engine):
    from PIL import Image

    fake_engine.job.source_pdf.write_bytes(_partly_encrypted_pdf())

    pages = ingest.run(fake_engine)
    book = build_book(pages, "Partly", "en")

    headings = [ch["heading"] for ch in book["chapters"] if ch["heading"]]
    assert headings == ["Chapter One: The Boat", "Chapter Two: The Sea"], headings
    text = " ".join(p["text"] for ch in book["chapters"] for p in ch["paragraphs"])
    assert FIRST in text and SECOND in text
    images = [image for page in pages for image in page["images"]]
    assert len(images) == 1, images
    with Image.open(fake_engine.job.dir / images[0]["path"]) as picture:
        rgb = picture.convert("RGB")
        top, bottom = rgb.getpixel((rgb.width // 2, rgb.height // 4)), rgb.getpixel((rgb.width // 2, rgb.height * 3 // 4))
    assert top[0] > 150 and top[1] < 80, top  # red, not noise or blank
    assert bottom[1] > 120 and bottom[0] < 100, bottom


def test_pdfminer_failures_are_pdf_errors():
    from pdfplumber.utils.exceptions import PdfminerException

    assert categorize(PdfminerException("/Crypt filter is unsupported")).code == "bad_pdf"
