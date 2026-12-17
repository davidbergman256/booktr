"""Optional-content layers no viewer displays must not reach the book.

Fixture: hand-written Letter pages exported "with Acrobat layers". The reader
sees plain English prose and one green-framed figure. The file also carries:
a German layer on the SAME baselines whose /D state is ON but whose Layer
Properties say "Never visible" (/Usage /View /ViewState /OFF, applied by the
/D /AS auto-state for the View event), with a blue-framed German copy of the
figure over the English one; a print-only "review copy" notice (View OFF,
Print ON); and a plainly /OFF layer holding a page-sized scan of an old
edition under the re-typeset text of page 2 (plus an image XObject with its
own /OC). Acrobat, PDFium and MuPDF show none of them.
"""
from __future__ import annotations

import io

from PIL import Image

from booktr.engine import ingest

ENGLISH = [
    ["Every kitchen garden has its regulars. Long before the first lettuce",
     "is ready, a robin will have claimed the vegetable beds and followed",
     "the spade along every row in search of worms and grubs."],
    ["This little book describes the birds you are most likely to meet",
     "among the cabbages, how to tell them apart, and what each of them",
     "does for the gardener in return for a little patience."],
]
GERMAN = [
    ["Jeder Kuechengarten hat seine Stammgaeste. Lange bevor der erste",
     "Salat reif ist, hat ein Rotkehlchen die Beete erobert und folgt",
     "dem Spaten auf der Suche nach Wuermern durch jede Reihe."],
    ["Dieses kleine Buch beschreibt die Voegel, denen man zwischen den",
     "Kohlkoepfen am ehesten begegnet, wie man sie unterscheidet und",
     "was jeder von ihnen fuer den geduldigen Gaertner tut."],
]
NOTICE = "Review copy for booksellers. Not for resale. Printed copies must carry this notice."
GREEN, BLUE = (20, 140, 40), (30, 40, 160)


def _jpeg(color, size=(300, 170)) -> bytes:
    picture = Image.new("RGB", size, (250, 248, 240))
    picture.paste(color, (0, 0, size[0], 12))
    picture.paste(color, (0, size[1] - 12, size[0], size[1]))
    buffer = io.BytesIO()
    picture.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def _image(data: bytes, size, extra: bytes = b"") -> bytes:
    return (b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB "
            b"/BitsPerComponent 8 /Filter /DCTDecode%s /Length %d >>\nstream\n" % (size[0], size[1], extra, len(data))
            + data + b"\nendstream")


def _text(x, y, size, text):
    return b"BT /F1 %s Tf 1 0 0 1 %d %d Tm (%s) Tj ET\n" % (str(size).encode(), x, y, text.encode("ascii"))


def _paragraphs(paragraphs, top):
    ops, y = b"", top
    for lines in paragraphs:
        for line in lines:
            ops += _text(72, y, 11, line)
            y -= 15
        y -= 14
    return ops


def _pdf() -> bytes:
    # 3 font, 4 English (ON), 5 Deutsch (ON in /D, never visible), 6 Scan (OFF),
    # 7 Review copy (print only), 8-11 images.
    scan = Image.new("L", (850, 1100), 214)
    buffer = io.BytesIO()
    scan.convert("RGB").save(buffer, "JPEG", quality=50)
    images = {"ImEn": (_jpeg(GREEN), (300, 170), b""), "ImDe": (_jpeg(BLUE), (300, 170), b""),
              "ImScan": (buffer.getvalue(), (850, 1100), b""),
              "ImOld": (_jpeg((120, 20, 20)), (300, 170), b" /OC 6 0 R")}
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /OCProperties << /OCGs [4 0 R 5 0 R 6 0 R 7 0 R] "
        b"/D << /ON [4 0 R 5 0 R 7 0 R] /OFF [6 0 R] /Order [4 0 R 5 0 R 6 0 R 7 0 R] "
        b"/AS [<< /Event /View /Category [/View] /OCGs [5 0 R 7 0 R] >> "
        b"<< /Event /Print /Category [/Print] /OCGs [5 0 R 7 0 R] >>] >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /OCG /Name (English) >>",
        b"<< /Type /OCG /Name (Deutsch) /Usage << /View << /ViewState /OFF >> "
        b"/Print << /PrintState /OFF >> >> >>",
        b"<< /Type /OCG /Name (Original scan 1987) >>",
        b"<< /Type /OCG /Name (Review copy) /Usage << /View << /ViewState /OFF >> "
        b"/Print << /PrintState /ON >> /PageElement << /Subtype /W >> >> >>",
    ]
    xobjects = b""
    for name, (data, size, extra) in images.items():
        objects.append(_image(data, size, extra))
        xobjects += b"/%s %d 0 R " % (name.encode(), len(objects))
    notice = b"/OC /MC3 BDC\n" + _text(72, 60, 9, NOTICE) + b"EMC\n"
    figure = (b"/OC /MC0 BDC q 300 0 0 170 156 260 cm /ImEn Do Q EMC\n"
              b"/OC /MC1 BDC q 300 0 0 170 156 260 cm /ImDe Do Q EMC\n")
    pages = [
        b"/OC /MC0 BDC\n" + _paragraphs(ENGLISH, 700) + b"EMC\n"
        + b"/OC /MC1 BDC\n" + _paragraphs(GERMAN, 700) + b"EMC\n" + figure + notice,
        b"/OC /MC2 BDC q 612 0 0 792 0 0 cm /ImScan Do Q EMC\n"
        + b"q 300 0 0 170 156 200 cm /ImOld Do Q\n"
        + _paragraphs(ENGLISH[::-1], 700) + notice,
    ]
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> /XObject << %s>> "
                       b"/Properties << /MC0 4 0 R /MC1 5 0 R /MC2 6 0 R /MC3 7 0 R >> >> >>"
                       % (len(objects), xobjects))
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


def test_never_visible_and_off_layers_stay_out(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf())

    pages = ingest.run(fake_engine)

    # The hidden 1987 scan under page 2 does not make it a scanned page.
    assert fake_engine.api.call_count("OCR") == 0
    for page in pages:
        text = "\n".join(block["text"] for block in page["blocks"])
        for lines in ENGLISH:
            assert " ".join(lines) in text, text  # contiguous: no German letters spliced in
        assert "Jeder" not in text and "Dieses" not in text and "Review" not in text, text
        assert not any(image["role"] == "scan_background" for image in page["images"]), page["images"]
    # Only the English figure the reader sees, once; no German copy, no off layer pictures.
    first = [image for image in pages[0]["images"] if not image["id"].startswith("figure-")]
    assert len(first) == 1, first
    with Image.open(fake_engine.job.dir / first[0]["path"]) as picture:
        red, green, blue = picture.convert("RGB").getpixel((150, 4))
    assert green > red + 60 and green > blue + 60, (red, green, blue)
    assert not [image for image in pages[1]["images"] if not image["id"].startswith("figure-")]


def _states(catalog_ocproperties: bytes):
    from booktr.engine.fontsubst import open_layout_pdf
    from booktr.engine.visibility import ocg_states

    objects = [b"<< /Type /Catalog /Pages 2 0 R /OCProperties " + catalog_ocproperties + b" >>",
               b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
               b"<< /Type /OCG /Name (A) /Usage << /View << /ViewState /OFF >> >> >>",
               b"<< /Type /OCG /Name (B) /Usage << /View << /ViewState /ON >> >> >>",
               b"<< /Type /OCG /Name (C) >>"]
    out, offsets = bytearray(b"%PDF-1.5\n"), []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    with open_layout_pdf(io.BytesIO(bytes(out))) as pdf:
        return ocg_states(pdf)


def test_view_usage_state():
    # ViewState OFF hides a group /D lists ON (PDFium does so even without /AS).
    assert _states(b"<< /OCGs [4 0 R 5 0 R 6 0 R] /D << /ON [4 0 R] /OFF [5 0 R] >> >>") == {
        4: False, 5: False, 6: True}
    # With the View auto-state, ViewState ON shows a group /D lists OFF.
    assert _states(b"<< /OCGs [4 0 R 5 0 R 6 0 R] /D << /OFF [5 0 R 6 0 R] "
                   b"/AS [<< /Event /View /Category [/View] /OCGs [4 0 R 5 0 R] >>] >> >>") == {
        4: False, 5: True, 6: False}
    # A print-event auto-state does not change what the screen shows.
    assert _states(b"<< /OCGs [5 0 R 6 0 R] /D << /OFF [5 0 R] "
                   b"/AS [<< /Event /Print /Category [/Print] /OCGs [5 0 R] >>] >> >>") == {5: False, 6: True}
    assert _states(b"<< /OCGs [5 0 R 6 0 R] /D << >> >>") is None
