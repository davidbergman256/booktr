"""An owner-password-only PDF opens without a password and is translated (corpus 17-owner-restricted).

The fixture is a hand-written AES-256 (revision 6) PDF with an owner password only and every
permission denied, as Acrobat's "Restrict editing and printing" or a publisher's "secured"
e-book produces it. A tool that ignores encryption then appended an incremental update with a
new document-info dictionary and a link annotation whose strings are CLEAR TEXT. Every viewer
opens the book; pdfminer used to AES-decrypt the clear strings and fail ("Invalid IV size").
The title page also carries a printed title wrapped over two lines, which is one heading.
"""
import hashlib

import pytest

from booktr.engine import ingest
from booktr.engine.segment import build_book

FILE_KEY = bytes(range(100, 132))
FILE_ID = bytes(range(16))
PERMISSIONS = -3904  # nothing allowed: no print, copy, modify, annotate
WIDTH, HEIGHT = 612, 792
TITLE = ("The Lighthouse Keeper's", "Daughter")
BODY = [
    "Every evening at a quarter past six Annie climbed the steps of the lighthouse with a",
    "can of paraffin in one hand and a cloth in the other, and she polished the brass until",
    "she could see her own face in it before she lit the lamp and wrote in the logbook.",
]


def _aes_cbc(key: bytes, iv: bytes, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(data) + encryptor.finalize()


def _aes_ecb(key: bytes, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return encryptor.update(data) + encryptor.finalize()


def _hash_2b(password: bytes, salt: bytes, udata: bytes = b"") -> bytes:
    """ISO 32000-2 algorithm 2.B (revision 6 password hash)."""
    k = hashlib.sha256(password + salt + udata).digest()
    round_no = last = 0
    while round_no < 64 or last > round_no - 32:
        e = _aes_cbc(k[:16], k[16:32], (password + k + udata) * 64)
        k = (hashlib.sha256, hashlib.sha384, hashlib.sha512)[sum(e[:16]) % 3](e).digest()
        last = e[-1]
        round_no += 1
    return k[:32]


def _encrypt_dict() -> bytes:
    uvs, uks, ovs, oks = b"uvsalt01", b"uksalt01", b"ovsalt01", b"oksalt01"
    u = _hash_2b(b"", uvs) + uvs + uks
    ue = _aes_cbc(_hash_2b(b"", uks), bytes(16), FILE_KEY)
    o = _hash_2b(b"owner", ovs, u) + ovs + oks
    oe = _aes_cbc(_hash_2b(b"owner", oks, u), bytes(16), FILE_KEY)
    perms = _aes_ecb(FILE_KEY, PERMISSIONS.to_bytes(4, "little", signed=True) + b"\xff" * 4 + b"Tadb" + b"perm")
    return (b"<< /Filter /Standard /V 5 /R 6 /Length 256 /P %d "
            b"/CF << /StdCF << /AuthEvent /DocOpen /CFM /AESV3 /Length 32 >> >> /StmF /StdCF /StrF /StdCF "
            b"/O <%s> /U <%s> /OE <%s> /UE <%s> /Perms <%s> >>"
            % (PERMISSIONS, *(v.hex().encode() for v in (o, u, oe, ue, perms))))


def _aes256(number: int, data: bytes) -> bytes:
    pad = 16 - len(data) % 16
    iv = hashlib.md5(b"iv%d" % number).digest()
    return iv + _aes_cbc(FILE_KEY, iv, data + bytes([pad]) * pad)


def _text(x: float, y: float, text: str, size: float) -> bytes:
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return b"BT /F1 %g Tf 1 0 0 1 %g %g Tm (%s) Tj ET\n" % (size, x, y, escaped.encode("latin-1"))


def _pages() -> list[bytes]:
    title = (_text(140, 560, TITLE[0], 30) + _text(245, 524, TITLE[1], 30)
             + _text(200, 470, "A short story by Margaret Ross", 12)
             + _text(100, 440, "Published by Harbour Lights Press, Gull Point, in the year of the storm", 11))
    body = _text(72, 700, "Chapter One: The Lamp", 18)
    for n, line in enumerate(BODY):
        body += _text(72, 664 - 15 * n, line, 11)
    return [title, body]


def _restricted_pdf(clear_text_update: bool = True) -> bytes:
    """Encrypted base file plus an incremental update with clear-text strings."""
    contents = _pages()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 5 0 R "
               b"/Resources << /Font << /F1 7 0 R >> >> >>" % (WIDTH, HEIGHT),
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 6 0 R "
               b"/Resources << /Font << /F1 7 0 R >> >> >>" % (WIDTH, HEIGHT)]
    for number, content in enumerate(contents, start=5):
        sealed = _aes256(number, content)
        objects.append(b"<< /Length %d >>\nstream\n" % len(sealed) + sealed + b"\nendstream")
    objects += [b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", _encrypt_dict()]
    out, offsets = bytearray(b"%PDF-1.7\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    ids = b"/ID [<%s> <%s>]" % (FILE_ID.hex().encode(), FILE_ID.hex().encode())
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Encrypt 8 0 R %s >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, ids, xref))
    if not clear_text_update:
        return bytes(out)
    # The update writes plain strings although the file stays AES-256 encrypted.
    update = {
        4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 6 0 R "
           b"/Resources << /Font << /F1 7 0 R >> >> /Annots [10 0 R] >>" % (WIDTH, HEIGHT),
        9: b"<< /Title (The Lighthouse Keeper's Daughter) /Author (Margaret Ross) >>",
        10: b"<< /Type /Annot /Subtype /Link /Rect [72 100 300 120] /Contents (Publisher) "
            b"/A << /S /URI /URI (https://example.org/harbour) >> >>",
    }
    previous, offsets = xref, {}
    for number, body in update.items():
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n"
    for number, offset in offsets.items():
        out += b"%d 1\n%010d 00000 n \n" % (number, offset)
    out += (b"trailer\n<< /Size 11 /Root 1 0 R /Encrypt 8 0 R /Info 9 0 R %s /Prev %d >>\nstartxref\n%d\n%%%%EOF\n"
            % (ids, previous, xref))
    return bytes(out)


def test_fixture_opens_without_password_but_reproduces_the_pdfminer_failure(tmp_path):
    import pdfplumber
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    path = tmp_path / "restricted.pdf"
    path.write_bytes(_restricted_pdf())
    document = pdfium.PdfDocument(str(path))  # no password: owner-restricted only
    try:
        assert raw.FPDF_GetSecurityHandlerRevision(document.raw) == 6
        assert "quarter past six" in document[1].get_textpage().get_text_range()
    finally:
        document.close()
    # The original pdfminer path chokes on the clear-text strings.
    with pytest.raises(Exception, match="IV"):
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                page.annots  # noqa: B018 - lazily deciphered
    # Without the update pdfminer reads the encrypted base file itself.
    path.write_bytes(_restricted_pdf(clear_text_update=False))
    with pdfplumber.open(path) as pdf:
        assert "quarter past six" in pdf.pages[1].extract_text()


@pytest.mark.parametrize("clear_text_update", [True, False])
def test_owner_restricted_pdf_is_read_like_an_unencrypted_one(fake_engine, clear_text_update):
    fake_engine.job.source_pdf.write_bytes(_restricted_pdf(clear_text_update))

    pages = ingest.run(fake_engine)
    book = build_book(pages, "Restricted", "en")

    headings = [ch["heading"] for ch in book["chapters"] if ch["heading"]]
    # One printed title wrapped over two lines is one heading.
    # (Helvetica's StandardEncoding prints the ASCII apostrophe as a right quote.)
    assert headings == ["The Lighthouse Keeper\u2019s Daughter", "Chapter One: The Lamp"], headings
    text = " ".join(p["text"] for ch in book["chapters"] for p in ch["paragraphs"])
    assert "A short story by Margaret Ross" in text
    assert " ".join(BODY) in text
    # Nothing mis-decrypted (random bytes) reaches the book.
    assert all(ch.isascii() and ch.isprintable() for ch in text), text


def _plain_pdf(content: bytes) -> bytes:
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>" % (WIDTH, HEIGHT),
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_short_title_above_an_author_line_stays_separate(fake_engine):
    """Only a title that ran out of room continues on the next line."""
    page = (_text(175, 560, "Pride and Prejudice", 30) + _text(222, 524, "Jane Austen", 30)
            + _text(72, 400, "It is a truth universally acknowledged, that a single man in possession", 11))
    fake_engine.job.source_pdf.write_bytes(_plain_pdf(page))

    book = build_book(ingest.run(fake_engine), "Pride", "en")

    assert [ch["heading"] for ch in book["chapters"] if ch["heading"]] == ["Pride and Prejudice", "Jane Austen"]
