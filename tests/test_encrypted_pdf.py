"""A PDF locked with an open password is refused honestly (corpus 16-encrypted-user-password).

The fixture is a hand-written PDF encrypted with the standard security handler (RC4, revision 3),
as Word's "Encrypt with password" or a library e-book produces it.
"""
import hashlib

import pytest

from booktr import strings_cs
from booktr.engine import Engine
from booktr.errors import BookTrError, categorize, friendly_message
from booktr.state import Job, list_unfinished
from mock_api import MockApi

PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")
FILE_ID = bytes(range(16))
PERMISSIONS = -4  # all rights


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256
        s[i], s[j] = s[j], s[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        out.append(byte ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def _padded(password: bytes) -> bytes:
    return (password + PAD)[:32]


def _rc4_rounds(key: bytes, data: bytes) -> bytes:
    for round_ in range(20):
        data = _rc4(bytes(b ^ round_ for b in key), data)
    return data


def _security(user: bytes, owner: bytes):
    """Standard security handler R3, 128-bit key (PDF 1.7, algorithms 2, 3 and 5)."""
    digest = hashlib.md5(_padded(owner)).digest()
    for _ in range(50):
        digest = hashlib.md5(digest).digest()
    o_value = _rc4_rounds(digest, _padded(user))
    digest = hashlib.md5(_padded(user) + o_value + PERMISSIONS.to_bytes(4, "little", signed=True)
                         + FILE_ID).digest()
    for _ in range(50):
        digest = hashlib.md5(digest).digest()
    key = digest
    u_value = _rc4_rounds(key, hashlib.md5(PAD + FILE_ID).digest()) + bytes(16)
    return key, o_value, u_value


def _locked_pdf(user: bytes = b"secret") -> bytes:
    key, o_value, u_value = _security(user, b"owner")
    text = b"BT /F1 12 Tf 72 720 Td (It was a dark and stormy night on the moor.) Tj ET"

    def encrypt(number, data):
        object_key = hashlib.md5(key + number.to_bytes(3, "little") + b"\0\0").digest()
        return _rc4(object_key, data)

    stream = encrypt(4, text)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Filter /Standard /V 2 /R 3 /Length 128 /P %d /O <%s> /U <%s> >>"
               % (PERMISSIONS, o_value.hex().encode(), u_value.hex().encode())]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += (b"trailer\n<< /Size %d /Root 1 0 R /Encrypt 6 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, FILE_ID.hex().encode(), FILE_ID.hex().encode(), xref))
    return bytes(out)


class _NoPaidWork(MockApi):
    def complete(self, *args, **kwargs):
        raise AssertionError("a locked PDF must not reach the paid API")


def _refusal(tmp_path, data: bytes, config) -> tuple[BookTrError, Job]:
    source = tmp_path / "Locked Novel.pdf"
    source.write_bytes(data)
    job = Job.from_pdf(source, base_dir=tmp_path / "jobs")
    config.output_dir = str(tmp_path / "out")
    with pytest.raises(BookTrError) as caught:
        Engine(job, _NoPaidWork(), config).run()
    return caught.value, job


def test_fixture_really_needs_the_password(tmp_path):
    import pypdfium2 as pdfium

    path = tmp_path / "locked.pdf"
    path.write_bytes(_locked_pdf())
    document = pdfium.PdfDocument(str(path), password="secret")
    try:
        assert "stormy night" in document[0].get_textpage().get_text_range()
    finally:
        document.close()
    with pytest.raises(pdfium.PdfiumError):
        pdfium.PdfDocument(str(path))


def test_password_locked_pdf_is_refused_with_a_password_message(tmp_path, config):
    err, job = _refusal(tmp_path, _locked_pdf(), config)
    assert err.code == "encrypted" and err.permanent
    message = friendly_message(err, config)
    assert "heslem" in message and "David" in message
    assert strings_cs.ERROR_ACTIONS["encrypted"] == strings_cs.PICK_OTHER
    # Never offered as an unfinished book on the next start.
    assert job.progress()["status"] == "refused"
    assert list_unfinished(tmp_path / "jobs") == []
    assert not list(tmp_path.rglob("Kniha*.pdf"))


def test_unreadable_file_is_not_resumable_either(tmp_path, config):
    err, job = _refusal(tmp_path, b"%PDF-1.4\nthis is not really a PDF\n", config)
    assert err.code == "bad_pdf" and err.permanent
    assert list_unfinished(tmp_path / "jobs") == []


def test_categorize_recognises_pdfium_password_errors():
    from pypdfium2 import PdfiumError

    assert categorize(PdfiumError("Failed to load document (PDFium: Incorrect password error).",
                                  err_code=4)).code == "encrypted"
    assert categorize(PdfiumError("Failed to load document (PDFium: Data format error).",
                                  err_code=3)).code == "bad_pdf"
    # Transient refusals stay resumable.
    assert not BookTrError("network", "offline").permanent
