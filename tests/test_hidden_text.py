"""Native text a viewer never shows must not become book prose.

Fixture: hand-written Letter pages with visible English prose plus text that
Acrobat/Edge do not display: a German optional-content layer switched off by
default on the SAME baselines (and an off form XObject), a 0.1 pt licence
stamp inside a body line, white keywords on white paper, a slug outside the
media box and an overset note clipped to an empty rectangle. Controls that
ARE visible (a layer switched on, white lettering on a dark box) must stay.
"""
from __future__ import annotations

from booktr.engine import ingest

ENGLISH = [
    ["My first colony arrived in a wooden box on a cold",
     "morning in April. I had read every book in the village",
     "library, yet nothing prepared me for the low hum."],
    ["A small garden can feed a healthy hive if the owner",
     "plants with care. Lavender, thyme and borage flower",
     "for weeks, and an old apple tree offers more pollen."],
]
GERMAN = [
    ["Mein erstes Volk kam an einem kalten Aprilmorgen in",
     "einer Holzkiste. Ich hatte jedes Buch der Dorfbibliothek",
     "gelesen, doch nichts bereitete mich auf das Summen vor."],
    ["Ein kleiner Garten kann ein gesundes Volk ernaehren,",
     "wenn man mit Bedacht pflanzt. Lavendel und Thymian",
     "bluehen wochenlang, und ein Apfelbaum bietet Pollen."],
]
WATERMARK = "Licensed to M. Novakova, order 88213-4471. Unauthorized copying prohibited."
SEO = "bees beekeeping honey hive garden beginner guide ebook free download"
SLUG = "Bees_SmallGarden_FINAL.indd 1 11/02/2025 9:41:07 AM"
OVERSET = "Typesetter note: replace the photograph with the corrected scan."
FORM = "Hidden form layer text that only the print edition shows."
SHOWN_LAYER = "Readers see this sentence because its layer is switched on."
SIDEBAR = "White lettering printed on a dark box stays readable."


def _text(x, y, size, text, color=b"0 g"):
    return b"BT %s /F1 %s Tf 1 0 0 1 %d %d Tm (%s) Tj ET\n" % (
        color, str(size).encode(), x, y, text.encode("ascii"))


def _paragraphs(paragraphs, top):
    ops, y = b"", top
    for lines in paragraphs:
        for line in lines:
            ops += _text(72, y, 11, line)
            y -= 15
        y -= 14
    return ops


def _pdf(pages: list[bytes]) -> bytes:
    # 3: font, 4: OCG "Deutsch" (OFF), 5: OCG "Notes" (ON), 6: form on the OFF group
    form = _text(72, 250, 11, FORM)
    objects = [b"<< /Type /Catalog /Pages 2 0 R /OCProperties << /OCGs [4 0 R 5 0 R] "
               b"/D << /ON [5 0 R] /OFF [4 0 R] /Order [4 0 R 5 0 R] >> >> >>", None,
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /OCG /Name (Deutsch) >>",
               b"<< /Type /OCG /Name (Notes) >>",
               b"<< /Type /XObject /Subtype /Form /BBox [0 0 612 792] /OC 4 0 R "
               b"/Resources << /Font << /F1 3 0 R >> >> /Length %d >>\nstream\n" % len(form)
               + form + b"\nendstream"]
    kids = []
    for content in pages:
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /F1 3 0 R >> /XObject << /Fx 6 0 R >> "
                       b"/Properties << /MC0 4 0 R /MC1 5 0 R >> >> >>" % len(objects))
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


def _layered_page() -> bytes:
    return (_paragraphs(ENGLISH, 700)
            + b"/OC /MC0 BDC\n" + _paragraphs(GERMAN, 700) + b"EMC\n"
            + _text(112, 686, 0.1, WATERMARK)
            + _text(72, 520, 11, SEO, b"1 1 1 rg")
            + b"0.1 0.2 0.5 rg 60 410 400 30 re f\n" + _text(72, 421, 11, SIDEBAR, b"1 1 1 rg")
            + b"/OC /MC1 BDC\n" + _text(72, 360, 11, SHOWN_LAYER) + b"EMC\n"
            + b"q 72 330 0 0 re W n\n" + _text(72, 300, 11, OVERSET) + b"Q\n"
            + _text(72, -30, 8, SLUG)
            + b"/Fx Do\n")


def _plain_page() -> bytes:
    # Nothing but text objects: the PDFium fast path would accept this page.
    return (_paragraphs(ENGLISH, 700) + _text(72, 520, 11, SEO, b"1 1 1 rg")
            + b"q 72 330 0 0 re W n\n" + _text(72, 300, 11, OVERSET) + b"Q\n")


def _book_text(page: dict) -> str:
    return "\n".join(block["text"] for block in page["blocks"])


def test_only_visible_text_is_read(fake_engine):
    fake_engine.job.source_pdf.write_bytes(_pdf([_layered_page(), _plain_page()]))

    pages = ingest.run(fake_engine)

    assert fake_engine.api.call_count("OCR") == 0
    for page in pages:
        text = _book_text(page)
        for lines in ENGLISH:
            assert " ".join(lines) in text, text  # contiguous: nothing spliced in
        for hidden in [*(" ".join(g) for g in GERMAN), WATERMARK, SEO, SLUG, OVERSET, FORM]:
            assert hidden.split()[0] not in text.split(), (hidden, text)
        assert "Licensed" not in text and "Mein" not in text and "Typesetter" not in text
    layered = _book_text(pages[0])
    assert SHOWN_LAYER in layered
    assert SIDEBAR in layered
