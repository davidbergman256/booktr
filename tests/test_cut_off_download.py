"""A download cut off inside the last object (corpus FA12-partial-download-midstream).

The file ends inside a page's content stream or a picture: no endstream/endobj, no
xref, no %%EOF. PDFium's repair silently drops the cut object, so the page came out
blank (and then vanished as an intentionally empty page) or its figure disappeared,
and the job reported plain success. MuPDF and Acrobat show the first lines of a cut
content stream. The fixtures are hand-written PDF bytes with a zlib content stream
and a Pillow JPEG, cut the way an interrupted download leaves them.
"""
import io
import zlib

import pytest
from PIL import Image, ImageDraw

from booktr.engine import ingest
from booktr.errors import BookTrError

LINES = [f"Line {n} of the journal chapter tells how the meadow changed in week {n}." for n in range(1, 41)]


def _escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _text(heading: str, lines: list[str], top: int = 760) -> bytes:
    out = b"BT /F1 16 Tf 72 %d Td (" % top + _escape(heading) + b") Tj ET\n"
    out += b"BT /F1 10 Tf 13 TL 72 %d Td" % (top - 30)
    for line in lines:
        out += b" (" + _escape(line) + b") '"
    return out + b" ET"


def _photo() -> bytes:
    picture = Image.new("RGB", (480, 320))
    draw = ImageDraw.Draw(picture)
    for y in range(320):
        draw.line([(0, y), (479, y)], fill=(40 + y // 2, 120 + (y * 7) % 100, 200 - y // 2))
    for x in range(0, 480, 24):
        draw.ellipse([x, 140 + (x * 13) % 90, x + 20, 160 + (x * 13) % 90], fill=(230, 220, 40))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


def _write(objects: dict[int, bytes], out: bytearray, prev: int | None = None) -> None:
    offsets = {}
    for number, body in objects.items():
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 1\n0000000000 65535 f \n"
    out += b"".join(b"%d 1\n%010d 00000 n \n" % (number, offset) for number, offset in offsets.items())
    size = max(objects) + 1 if prev is None else 11
    out += b"trailer\n<< /Size %d /Root 1 0 R%s >>\n" % (size, b"" if prev is None else b" /Prev %d" % prev)
    out += b"startxref\n%d\n%%%%EOF\n" % xref


def _book(last_page_picture: bool) -> tuple[bytes, int]:
    """Pages 1-2 are the original revision; page 3 was added by an incremental save
    (new page tree, page, content stream, picture) whose last object ends the file.
    Returns the PDF and the offset where that last object's stream data starts."""
    page3 = _text("3. Keeping a Journal", LINES[:12] if last_page_picture else LINES)
    if last_page_picture:
        page3 += b"\nq 300 0 0 200 150 200 cm /Im1 Do Q"

    def page(number: int, content: bytes, xobject: bytes = b"") -> dict[int, bytes]:
        packed = zlib.compress(content)
        return {number: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                        b"/Resources << /Font << /F1 3 0 R >>%s >> >>" % (number + 1, xobject),
                number + 1: b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(packed) + packed
                + b"\nendstream"}

    original = {1: b"<< /Type /Catalog /Pages 2 0 R >>",
                2: b"<< /Type /Pages /Kids [4 0 R 6 0 R] /Count 2 >>",
                3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                **page(4, _text("Field Notes", ["A Beginner's Guide to the Hillside"], 600)),
                **page(6, _text("1. Getting Started", LINES[:20]))}
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    _write(original, out)
    prev = int(out[out.rindex(b"startxref") + 10:].split()[0])
    update = {2: b"<< /Type /Pages /Kids [4 0 R 6 0 R 8 0 R] /Count 3 >>",
              **page(8, page3, b" /XObject << /Im1 10 0 R >>" if last_page_picture else b"")}
    if last_page_picture:
        photo = _photo()
        update[10] = (b"<< /Type /XObject /Subtype /Image /Width 480 /Height 320 /ColorSpace /DeviceRGB "
                      b"/BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % len(photo)
                      + photo + b"\nendstream")
    _write(update, out, prev)
    data = bytes(out)
    end = data.rindex(b"\nendstream")
    return data, data.rindex(b"stream\n", 0, end) + len(b"stream\n")


def _cut(data: bytes, start: int, share: float) -> bytes:
    """The download stopped `share` of the way into the last object's stream data."""
    end = data.rindex(b"\nendstream")
    return data[:start + int((end - start) * share)]


def _page_text(page: dict) -> str:
    return " ".join(" ".join(block["text"].split()) for block in page["blocks"])


def test_cut_off_object_is_found_only_in_a_cut_file(tmp_path):
    data, start = _book(last_page_picture=False)
    path = tmp_path / "book.pdf"
    path.write_bytes(data)
    assert ingest._cut_off_object(path) is None
    # Complete objects without xref/trailer (a crashed incremental save) lose nothing.
    path.write_bytes(data[:data.rindex(b"xref\n")])
    assert ingest._cut_off_object(path) is None
    path.write_bytes(_cut(data, start, .5))
    assert ingest._cut_off_object(path) == (9, True)


def test_cut_file_without_any_trailer_is_refused_cleanly(fake_engine):
    """A single-revision file cut mid-stream has no trailer at all: PDFium cannot
    find its catalog, so the job stops with bad_pdf before any paid call."""
    data, start = _book(last_page_picture=False)
    cut = _cut(data, start, .5)
    first = cut.index(b"xref\n")
    fake_engine.job.source_pdf.write_bytes(cut[:first] + cut[cut.index(b"%%EOF") + 6:])
    with pytest.raises(BookTrError) as error:
        ingest.run(fake_engine)
    assert error.value.code == "bad_pdf"
    assert fake_engine.api.calls == []


def test_cut_content_stream_keeps_first_lines_and_flags_the_page(fake_engine):
    data, start = _book(last_page_picture=False)
    fake_engine.job.source_pdf.write_bytes(_cut(data, start, .5))

    pages = ingest.run(fake_engine)

    assert len(pages) == 3 and fake_engine.api.calls == []
    assert "Line 5 of the journal" in _page_text(pages[1])
    last = _page_text(pages[2])
    # As MuPDF and Acrobat show it: the heading and the first lines survive.
    assert "Keeping a Journal" in last and LINES[0] in last
    assert LINES[-1] not in last
    assert any("page 3" in warning and "incomplete" in warning for warning in pages[2]["warnings"])
    report = fake_engine.job.read_json("extraction-report.json")
    assert any("page 3" in warning for warning in report["warnings"])
    notice = fake_engine.job.read_json("warnings.json")
    assert any("neúplný" in line for line in notice) and any("Strana 3" in line for line in notice)


def test_cut_picture_is_left_out_not_half_grey_and_flagged(fake_engine):
    data, start = _book(last_page_picture=True)
    fake_engine.job.source_pdf.write_bytes(_cut(data, start, .55))

    pages = ingest.run(fake_engine)

    assert len(pages) == 3
    assert all(line in _page_text(pages[2]) for line in LINES[:12])
    assert pages[2]["images"] == []
    assert any("page 3" in warning and "picture" in warning for warning in pages[2]["warnings"])
    assert any("obrázek" in line for line in fake_engine.job.read_json("warnings.json"))


@pytest.mark.parametrize("picture", [False, True])
def test_complete_file_has_no_cut_off_warning(fake_engine, picture):
    data, _ = _book(last_page_picture=picture)
    fake_engine.job.source_pdf.write_bytes(data)

    pages = ingest.run(fake_engine)

    assert LINES[11] in _page_text(pages[2])
    assert not any(page.get("warnings") for page in pages)
    assert not fake_engine.job.exists("warnings.json")
    if picture:
        assert len(pages[2]["images"]) == 1
