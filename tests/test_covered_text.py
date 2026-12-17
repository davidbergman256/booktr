"""Text a family "redacted" by drawing over it is not read (corpus FB03-covered-fake-redaction).

Ordinary Windows users hide a name or a paragraph by covering it, not by
removing it: a black Word "Rounded Rectangle" shape (Bezier path), a thick
line shape or Edge pen stroke, a black picture pasted "in front of text", a
yellow Word sticky-note shape with its own text, Ink and Stamp comments.
Every viewer shows only the cover, but the text layer underneath kept the
names, so they were translated into the Czech book, the note's text was mixed
letter by letter into the covered paragraph, and the bars and the note were
reprinted as pictures. Fixtures are hand-written PDF bytes and Pillow images.
"""
from PIL import Image, ImageDraw, ImageFont
import pdfplumber
import pytest
import pypdfium2 as pdfium

from booktr.engine import ingest
from booktr.engine.visibility import reader_page

K = 0.5523  # Bezier circle constant


def _rounded(x0, y0, x1, y1, r) -> bytes:
    k = r * K
    return (f"{x0 + r} {y0} m {x1 - r} {y0} l {x1 - r + k} {y0} {x1} {y0 + r - k} {x1} {y0 + r} c "
            f"{x1} {y1 - r} l {x1} {y1 - r + k} {x1 - r + k} {y1} {x1 - r} {y1} c {x0 + r} {y1} l "
            f"{x0 + r - k} {y1} {x0} {y1 - r + k} {x0} {y1 - r} c {x0} {y0 + r} l "
            f"{x0} {y0 + r - k} {x0 + r - k} {y0} {x0 + r} {y0} c h").encode()


LINES = [
    (740, "Our neighbour was Thaddeus Quillfeather and he kept bees."),
    (710, "My grandmother wrote to Ambrose Vanterpool all winter."),
    (680, "We walked the rows with Cornelius Abernathy that day."),
    (650, "The letters were posted to Wilhelmina Kesterwick in May."),
    (620, "The quartermaster smuggled zeppelin parts through the harbour."),
    (605, "The family fortune came from that business in Brindlecombe."),
    (560, "Words inside the frame stay readable for everyone."),
    (530, "A translucent pen over Gwendolyn Marchbanks hides nothing."),
    (500, "A dashed rule over Bartholomew Pennyworth hides nothing."),
    (470, "A see-through sticker over Philippa Honeysett hides nothing."),
    (440, "A highlight over Augustina Fairweather hides nothing."),
    (410, "An underlined Leopold Ravenscroft stays readable."),
    (380, "The stamp hides Rosalind Pettigrew completely."),
]
COVERS = (
    b"q 0 g " + _rounded(166, 735, 278, 751, 3) + b" f Q\n"  # Word rounded rectangle (Bezier)
    b"q 0 G 14 w 0 J 195 713.5 m 300 713.5 l S Q\n"  # Word line shape, stroked, flat caps
    b"q 104 0 0 14 194 676 cm /Im1 Do Q\n"  # black picture "in front of text"
    # sticky note: yellow rounded shape with its own live text over two lines
    b"q 1 0.92 0.5 rg 0.78 0.67 0.16 RG 1 w " + _rounded(68, 598, 540, 634, 8) + b" B Q\n"
    b"BT /F2 11 Tf 0.35 0.24 0.04 rg 84 612 Td (Paragraph withheld at the family's request.) Tj ET\n"
    # a frame (even-odd ring) drawn after the text hides nothing inside it
    b"q 0 g 60 545 m 560 545 l 560 580 l 60 580 l h 64 549 m 556 549 l 556 576 l 64 576 l h f* Q\n"
    b"q /GSa gs 0 G 14 w 180 533.5 m 310 533.5 l S Q\n"  # translucent marker
    b"q [3 3] 0 d 0 G 14 w 165 503.5 m 295 503.5 l S Q\n"  # dashed (see-through) stroke
    b"q 98 0 0 13 200 467 cm /Im2 Do Q\n"  # picture with a soft mask
    b"q 0 G 0.8 w 140 407 m 246 407 l S Q\n"  # underline
)
STAMPED = (154, 250)
INK_AP = b"q 0 0 0 RG 13 w 1 J 15 7.5 m 118 7.8 l S Q"
STAMP_AP = b"q 130 0 0 14 0 0 cm /S0 Do Q"


def _pdf() -> bytes:
    text = b"".join(b"BT /F1 11 Tf 72 %d Td (%s) Tj ET\n" % (y, line.encode()) for y, line in LINES)
    content = text + COVERS
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
           b"/Resources << /Font << /F1 5 0 R /F2 6 0 R >> /XObject << /Im1 7 0 R /Im2 8 0 R >> "
           b"/ExtGState << /GSa << /CA 0.4 >> >> >> /Annots [10 0 R 12 0 R 14 0 R 16 0 R] >>",
        4: b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        6: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Oblique /Encoding /WinAnsiEncoding >>",
        7: b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB "
           b"/BitsPerComponent 8 /Length 3 >>\nstream\n\x00\x00\x00\nendstream",
        8: b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB "
           b"/BitsPerComponent 8 /SMask 9 0 R /Length 3 >>\nstream\n\xff\xee\x80\nendstream",
        9: b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray "
           b"/BitsPerComponent 8 /Length 1 >>\nstream\n\x30\nendstream",
        # Edge "Draw": a 13 pt black pen stroke over a name (Ink comment)
        10: b"<< /Type /Annot /Subtype /Ink /Rect [190 646 322 661] /F 4 /C [0 0 0] "
            b"/InkList [[205 653.5 308 653.8]] /AP << /N 11 0 R >> >>",
        11: b"<< /Type /XObject /Subtype /Form /BBox [0 0 132 15] /Length %d >>\nstream\n" % len(INK_AP)
            + INK_AP + b"\nendstream",
        # A highlight comment is markup, not a cover
        12: b"<< /Type /Annot /Subtype /Highlight /Rect [148 436 264 452] /F 4 /C [1 1 0] "
            b"/QuadPoints [148 452 264 452 148 436 264 436] /AP << /N 13 0 R >> >>",
        13: b"<< /Type /XObject /Subtype /Form /BBox [0 0 160 16] /Length 27 >>\nstream\n"
            b"q 1 1 0 rg 0 0 160 16 re f Q\nendstream",
        # A translucent stamp over an underlined name hides nothing
        14: b"<< /Type /Annot /Subtype /Stamp /Rect [140 406 270 420] /F 4 /AP << /N 15 0 R >> /CA 0.5 >>",
        15: b"<< /Type /XObject /Subtype /Form /BBox [0 0 130 14] /Resources << /XObject << /S0 7 0 R >> >> "
            b"/Length %d >>\nstream\n" % len(STAMP_AP) + STAMP_AP + b"\nendstream",
        # An opaque custom stamp (a picture) over a name hides it
        16: b"<< /Type /Annot /Subtype /Stamp /Rect [%d 377 %d 391] /F 4 /AP << /N 15 0 R >> >>" % STAMPED,
    }
    out = bytearray(b"%PDF-1.7\n")
    offsets = []
    for number in sorted(objects):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _visible(path):
    with pdfplumber.open(path) as pl:
        pdf = pdfium.PdfDocument(str(path))
        try:
            page = reader_page(pl.pages[0], pdf[0], None)
            return page.extract_text(), page._booktr_covers
        finally:
            pdf.close()


def test_covered_names_and_paragraph_are_not_read(tmp_path):
    path = tmp_path / "redacted.pdf"
    path.write_bytes(_pdf())
    text, covers = _visible(path)
    lines = text.splitlines()
    for gone in ("Thaddeus", "Quillfeather", "Ambrose", "Vanterpool", "Cornelius", "Abernathy",
                 "Wilhelmina", "Kesterwick", "Rosalind", "Pettigrew", "quartermaster", "zeppelin", "fortune", "Brindlecombe"):
        assert gone not in text
    # Visible words on both sides of each cover stay in order; the note's own
    # text is read once, without letters of the paragraph it covers.
    for line in ("Our neighbour was and he kept bees.", "My grandmother wrote to all winter.",
                 "We walked the rows with that day.", "The letters were posted to in May.",
                 "The stamp hides completely."):
        assert " ".join(line.split()) in " ".join(text.split())
    assert "Paragraph withheld at the family's request." in lines
    # A ring drawn after text, translucent, dashed or masked paint, thin rules,
    # highlights and translucent stamps hide nothing.
    for kept in ("Words inside the frame stay readable for everyone.",
                 "A translucent pen over Gwendolyn Marchbanks hides nothing.",
                 "A dashed rule over Bartholomew Pennyworth hides nothing.",
                 "A see-through sticker over Philippa Honeysett hides nothing.",
                 "A highlight over Augustina Fairweather hides nothing.",
                 "An underlined Leopold Ravenscroft stays readable."):
        assert kept in lines
    kinds = sorted(cover["kind"] for cover in covers)
    assert kinds == ["image", "path", "path", "path"]  # comments are not page artwork
    for cover in covers:  # in the displayed frame (top-left origin)
        assert 40 <= cover["bbox"][1] < cover["bbox"][3] <= 200


def test_covers_are_not_reprinted_as_pictures(tmp_path):
    (tmp_path / "assets").mkdir()
    Image.new("RGB", (40, 12), (0, 0, 0)).save(tmp_path / "assets/bar.png")
    photo = Image.new("RGB", (40, 12))
    photo.putdata([((x * 37) % 256, (y * 53 + x * 11) % 256, (x * y * 7) % 256) for y in range(12) for x in range(40)])
    photo.save(tmp_path / "assets/photo.png")
    (tmp_path / "assets/note.png").write_bytes(b"")
    try:
        font = ImageFont.load_default(size=22)
    except TypeError:  # Pillow without the scalable default font
        pytest.skip("Pillow lacks a scalable default font")
    clip = Image.new("L", (900, 900), 244)  # a scanned clip of prose pasted over old text
    draw = ImageDraw.Draw(clip)
    for row in range(4):  # mostly paper, like a black bar mostly one colour
        draw.text((30, 300 + row * 42), "the cloth was soaked in water and fuller's earth before heavy hammers",
                  fill=25, font=font)
    clip.save(tmp_path / "assets/clip.png")
    covers = [{"bbox": [196, 102, 302, 115], "kind": "image"}, {"bbox": [400, 102, 506, 115], "kind": "image"},
              {"bbox": [68, 158, 540, 194], "kind": "path"}, {"bbox": [0, 0, 612, 792], "kind": "image"},
              {"bbox": [72, 500, 342, 620], "kind": "image"}]
    bar = {"id": "bar", "path": "assets/bar.png", "bbox": [196, 102, 302, 115], "role": "illustration"}
    photo_asset = {"id": "photo", "path": "assets/photo.png", "bbox": [400, 102, 506, 115], "role": "illustration"}
    note = {"id": "note", "path": "assets/note.png", "bbox": [67, 157, 541, 195], "role": "illustration"}
    figure = {"id": "fig", "path": "assets/fig.png", "bbox": [100, 300, 400, 500], "role": "illustration"}
    scan = {"id": "scan", "path": "assets/scan.png", "bbox": [0, 0, 612, 792], "role": "scan_background"}
    printed = {"id": "clip", "path": "assets/clip.png", "bbox": [72, 500, 342, 620], "role": "illustration"}
    assets = [bar, photo_asset, note, figure, scan, printed]
    found = ingest._cover_assets(assets, covers, [bar, photo_asset, scan, printed], tmp_path)
    # A flat black bar and a drawn note shape are covers; a photo or a clip of
    # printed prose pasted over text, a figure under a page-sized cover and a
    # scan stay.
    assert [asset["id"] for asset in found] == ["bar", "note"]
