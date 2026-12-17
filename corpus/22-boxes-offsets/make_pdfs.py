"""Build the 22-boxes-offsets variants (run with /home/user/harden/toolsvenv/bin/python).

One short English story (title page, three chapters, one illustration) is typeset with
reportlab on a 5.5x8.5in trade page, then the page geometry is rewritten with pikepdf so
that every variant RENDERS IDENTICALLY in Acrobat / Edge / Chrome / MuPDF:

  a_neg_origin.pdf   MediaBox centred on the origin, [-198 -306 198 306]; the content stream
                     draws in that centred user space (as PostScript-to-PDF converters and
                     some imposition tools emit).
  b_print_bleed.pdf  printer's file: MediaBox enlarged by a 0.75in slug area on every side,
                     BleedBox = trim + 9pt, TrimBox = the book page, CropBox = TrimBox (what a
                     library/e-book distributor ships: viewers show only the trimmed page).
                     Crop marks and an InDesign-style slug line are printed OUTSIDE the
                     CropBox (invisible to the reader); the cover art bleeds past the trim.
  c_userunit.pdf     /UserUnit 2: MediaBox [0 0 198 306] with everything drawn at half size;
                     PDF 1.6 viewers (Acrobat) show the page at 5.5x8.5in with 11pt text.
  d_mixed.pdf        pages taken from a, b and b-with-negative-origin assembled into one book
                     (as a "Combine files" tool does): page 1 from b, 2 from a, 3 from b with
                     its MediaBox moved to negative coordinates, 4 from a.
"""
import io
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, PageBreak, Image as RLImage

HERE = Path(__file__).resolve().parent
W, H = 396.0, 612.0  # 5.5 x 8.5 in

TITLE = "The Orchard at Hartwell"
AUTHOR = "Eleanor Whitcombe"
CHAPTERS = [
    ("Chapter One: The Frost", [
        "The first frost came to Hartwell in the second week of October, earlier than anyone in the valley could remember, and it silvered every branch in the old orchard before dawn.",
        "Thomas Avery walked between the rows with his lantern held low, counting the apples that still hung from the late trees and trying not to think about what the cold would do to them.",
        "His grandmother had planted the orchard in the year the railway reached the village, and every one of her trees still bore fruit, though some of them leaned now like tired old men.",
    ]),
    ("Chapter Two: The Visitor", [
        "On Saturday a woman in a grey coat arrived on the noon train and asked the stationmaster the way to the Avery farm, which caused a good deal of talk in the post office that afternoon.",
        "She introduced herself as Miss Clara Bell from the county agricultural society, and she said that she had come to see the oldest Bramley trees in the whole district with her own eyes.",
        "Thomas showed her the crooked tree by the stone wall, and she stood beneath it for a long while, writing in a small green notebook and sketching the shape of every branch.",
    ]),
    ("Chapter Three: The Harvest", [
        "By the end of the month the whole village had come to help with the picking, children on the low branches and the men on ladders, and the baskets filled faster than anyone expected.",
        "Miss Bell wrote to say that cuttings from the crooked tree would be grafted at the society nursery, so that the old Hartwell apple would grow in a hundred new orchards across the county.",
        "That winter Thomas pruned the trees as his grandmother had taught him, and in the spring the blossom was so thick that from the hill the orchard looked as though it were covered in snow.",
    ]),
]


def illustration() -> bytes:
    img = Image.new("RGB", (600, 400), (196, 222, 240))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 260, 600, 400], fill=(120, 170, 90))
    for i, x in enumerate(range(40, 600, 110)):
        d.rectangle([x + 22, 200, x + 34, 300], fill=(100, 70, 40))
        d.ellipse([x - 10, 130, x + 66, 230], fill=(60 + 10 * i, 130, 60))
        for k in range(5):
            d.ellipse([x + 5 + 9 * k, 160 + (k % 2) * 25, x + 15 + 9 * k, 170 + (k % 2) * 25], fill=(200, 40, 40))
    d.ellipse([480, 30, 550, 100], fill=(250, 230, 120))
    img = img.filter(ImageFilter.SMOOTH)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def cover_art() -> bytes:
    img = Image.new("RGB", (900, 500), (70, 110, 70))
    d = ImageDraw.Draw(img)
    for y in range(500):
        d.line([(0, y), (900, y)], fill=(70 + y // 8, 110 + y // 12, 70 + y // 10))
    for x in range(30, 900, 95):
        d.ellipse([x, 220, x + 80, 300], fill=(40, 90, 40))
        d.rectangle([x + 35, 290, x + 45, 360], fill=(80, 55, 30))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def base_pdf() -> bytes:
    font_dir = Path("/usr/share/fonts/truetype/dejavu")
    pdfmetrics.registerFont(TTFont("Serif", str(font_dir / "DejaVuSerif.ttf")))
    pdfmetrics.registerFont(TTFont("Serif-Bold", str(font_dir / "DejaVuSerif-Bold.ttf")))
    body = ParagraphStyle("body", fontName="Serif", fontSize=10.5, leading=14.5, alignment=TA_JUSTIFY,
                          firstLineIndent=14, spaceAfter=4)
    head = ParagraphStyle("head", fontName="Serif-Bold", fontSize=15, leading=19, alignment=TA_CENTER,
                          spaceBefore=30, spaceAfter=18)
    title = ParagraphStyle("title", fontName="Serif-Bold", fontSize=24, leading=30, alignment=TA_CENTER)
    author = ParagraphStyle("author", fontName="Serif", fontSize=13, leading=18, alignment=TA_CENTER)
    imgs = HERE / "_tmp"
    imgs.mkdir(exist_ok=True)
    (imgs / "ill.jpg").write_bytes(illustration())
    (imgs / "cover.jpg").write_bytes(cover_art())

    def page_deco(canvas, doc):
        n = canvas.getPageNumber()
        if n > 1:
            canvas.setFont("Serif", 8.5)
            canvas.drawCentredString(W / 2, 30, str(n))
            canvas.drawCentredString(W / 2, H - 32, TITLE)

    def cover_deco(canvas, doc):
        # Cover art printed to bleed: 9pt past the trim on three sides.
        canvas.drawImage(str(imgs / "cover.jpg"), -9, -9, W + 18, 230, preserveAspectRatio=False)

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=(W, H), leftMargin=48, rightMargin=48, topMargin=56, bottomMargin=54,
                          title=TITLE, author=AUTHOR, creator="Adobe InDesign 16.0 (Windows)",
                          producer="Adobe PDF Library 16.0")
    frame = Frame(48, 54, W - 96, H - 110, id="f")
    doc.addPageTemplates([PageTemplate("cover", [frame], onPage=cover_deco),
                          PageTemplate("body", [frame], onPage=page_deco)])
    story = [Spacer(1, 90), Paragraph(TITLE, title), Spacer(1, 16), Paragraph(AUTHOR, author)]
    from reportlab.platypus import NextPageTemplate
    story.append(NextPageTemplate("body"))
    for i, (name, paras) in enumerate(CHAPTERS):
        story.append(PageBreak())
        story.append(Paragraph(name, head))
        for j, p in enumerate(paras):
            story.append(Paragraph(p, body))
            if i == 1 and j == 0:
                story.append(Spacer(1, 6))
                story.append(RLImage(str(imgs / "ill.jpg"), width=240, height=160))
                story.append(Spacer(1, 8))
    doc.build(story)
    for f in imgs.iterdir():
        f.unlink()
    imgs.rmdir()
    return buf.getvalue()


def wrap(pdf, page, prefix: bytes, suffix: bytes = b""):
    pre = pikepdf.Stream(pdf, prefix)
    post = pikepdf.Stream(pdf, b"Q" + suffix)
    contents = page.obj.Contents
    items = list(contents) if isinstance(contents, pikepdf.Array) else [contents]
    page.obj.Contents = pikepdf.Array([pre, *items, post])


def neg_origin(pdf, page, ox=-W / 2, oy=-H / 2):
    # Same picture, user space shifted: content drawn at (x+ox, y+oy).
    wrap(pdf, page, f"q 1 0 0 1 {ox:g} {oy:g} cm\n".encode())
    page.obj.MediaBox = pikepdf.Array([ox, oy, ox + W, oy + H])


SLUG = 54.0


def print_bleed(pdf, page, number, ox=0.0, oy=0.0):
    font = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica,
                              Encoding=pikepdf.Name.WinAnsiEncoding)
    res = page.obj.Resources
    if "/Font" not in res:
        res.Font = pikepdf.Dictionary()
    res.Font.SlugF = font
    tx, ty = SLUG + ox, SLUG + oy
    marks = []
    L, B, R, T = ox, oy, ox + W + 2 * SLUG, oy + H + 2 * SLUG
    tl, tb, tr, tt = tx, ty, tx + W, ty + H
    for x in (tl, tr):
        marks.append(f"{x:g} {B + 6:g} m {x:g} {tb - 12:g} l S {x:g} {tt + 12:g} m {x:g} {T - 6:g} l S")
    for y in (tb, tt):
        marks.append(f"{L + 6:g} {y:g} m {tl - 12:g} {y:g} l S {tr + 12:g} {y:g} m {R - 6:g} {y:g} l S")
    slug = (f"BT /SlugF 7 Tf {tl:g} {B + 14:g} Td (Hartwell_Orchard_interior_v3.indd   {number}   "
            f"14/03/2019   10:22:41) Tj ET "
            f"BT /SlugF 7 Tf {tl:g} {T - 20:g} Td (PRINTER PROOF - Whitcombe - Orchard at Hartwell - "
            f"Black plate - Do not distribute) Tj ET")
    suffix = ("\nq 0.25 w 0 0 0 1 K " + " ".join(marks) + " Q q 0 g " + slug + " Q\n").encode()
    wrap(pdf, page, f"q 1 0 0 1 {tx:g} {ty:g} cm\n".encode(), suffix)
    page.obj.MediaBox = pikepdf.Array([L, B, R, T])
    page.obj.BleedBox = pikepdf.Array([tl - 9, tb - 9, tr + 9, tt + 9])
    page.obj.TrimBox = pikepdf.Array([tl, tb, tr, tt])
    page.obj.CropBox = pikepdf.Array([tl, tb, tr, tt])


def userunit(pdf, page):
    wrap(pdf, page, b"q 0.5 0 0 0.5 0 0 cm\n")
    page.obj.MediaBox = pikepdf.Array([0, 0, W / 2, H / 2])
    page.obj.UserUnit = 2


def build(name, transform):
    pdf = pikepdf.open(io.BytesIO(BASE))
    for i, page in enumerate(pdf.pages):
        transform(pdf, page, i)
    if pdf.pdf_version < "1.6":
        pdf.force_version = "1.6"
    pdf.save(HERE / name, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)


BASE = base_pdf()
if __name__ == "__main__":
    build("a_neg_origin.pdf", lambda pdf, page, i: neg_origin(pdf, page))
    build("b_print_bleed.pdf", lambda pdf, page, i: print_bleed(pdf, page, i + 1))
    build("c_userunit.pdf", lambda pdf, page, i: userunit(pdf, page))

    def mixed(pdf, page, i):
        if i == 0:
            print_bleed(pdf, page, 1)
        elif i == 2:
            print_bleed(pdf, page, 3, ox=-(W / 2 + SLUG), oy=-(H / 2 + SLUG))
        else:
            neg_origin(pdf, page)
    build("d_mixed.pdf", mixed)
