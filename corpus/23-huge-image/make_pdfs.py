"""Generate huge-image variants for case 23-huge-image (synthetic, deterministic).

A 3-page Word-style parish history booklet (native text, Liberation Serif) whose
page 2 carries one enormous embedded picture between paragraphs:
  A: 12000 x 9000 RGB baseline JPEG (a 108 MP phone photo pasted into Word,
     saved with "Do not compress images in file"), placed ~ 6.2 x 4.65 in.
  B: 20000 x 20000 1-bit FlateDecode line drawing (a 2400 dpi plotter/scanner
     export of a survey map) placed ~ 6 x 6 in... with text above/below.
  C: 12000 x 9000 RGB FlateDecode + 8-bit SMask (a PNG screenshot/diagram with
     transparency pasted into Word), placed half page.
  D: 16320 x 12240 RGB baseline JPEG (a 200 MP phone photo, e.g. Galaxy S23 Ultra
     full resolution, pasted into Word without compression), placed 400 x 300 pt.
Usage: python make_pdfs.py A|B|C|D [out.pdf]
"""
import io
import sys
import zlib

import pikepdf
from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, Frame
from reportlab.pdfgen import canvas

FONT = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
FONTB = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
pdfmetrics.registerFont(TTFont("LS", FONT))
pdfmetrics.registerFont(TTFont("LSB", FONTB))
BODY = ParagraphStyle("b", fontName="LS", fontSize=11.5, leading=15, spaceAfter=8)
HEAD = ParagraphStyle("h", fontName="LSB", fontSize=17, leading=21, spaceAfter=10)
CAP = ParagraphStyle("c", fontName="LS", fontSize=9.5, leading=12, alignment=1)

P1 = ("A Short History of Saint Brannock's Church", [
    "The parish of Saint Brannock lies where the old drovers' road crosses the river Taw, and for "
    "nine centuries its tower has guided travellers across the marsh. This booklet was prepared by "
    "the heritage committee for the visitors who find our door open on summer afternoons.",
    "The first stone church was consecrated in 1132 by Bishop Warelwast, replacing a timber chapel "
    "whose post holes were uncovered when the vestry floor was relaid in 1987. Fragments of a carved "
    "lintel from that chapel are kept in the glass case beside the font.",
    "During the fifteenth century the wool merchants of the valley paid for the south aisle and the "
    "remarkable wagon roof, whose bosses show green men, pelicans and the arms of the Courtenay family.",
])
P2 = ("The Churchyard and its Yew", [
    "The great yew to the north of the porch is thought to be older than the church itself. In 1999 "
    "the Conservation Foundation measured its girth at more than eleven metres and issued a certificate "
    "that now hangs beneath the bell tower.",
    "The photograph below was taken by a parishioner on the morning after the storm of October 2023, "
    "when the lower limb of the yew came down across the lych gate without damaging a single headstone.",
])
P2_AFTER = [
    "Volunteers from the Young Farmers cleared the timber within a week, and the wood has since been "
    "turned into collection plates, a lectern rest and two hundred small crosses sold for the roof fund.",
]
CAPTION = "The fallen yew limb across the lych gate, 29 October 2023."
P3 = ("Visiting and Bell Ringing", [
    "The church is open daily from ten until four between Easter and Michaelmas. Guided tours of the "
    "tower can be arranged through the parish office, although the ladder to the ringing chamber is "
    "steep and unsuitable for small children.",
    "Our band of eight ringers practises on Thursday evenings and welcomes learners of every age. The "
    "tenor bell, cast in 1749 by Thomas Bilbie of Chew Stoke, weighs a little over eighteen hundredweight.",
    "Donations towards the upkeep of the building may be left in the wall safe by the south door or "
    "given online through the diocesan giving page. Thank you for visiting Saint Brannock's.",
])

W, H = letter
M = 72


def flow(c, items, top, bottom=M):
    frame = Frame(M, bottom, W - 2 * M, top - bottom, showBoundary=0, leftPadding=0, rightPadding=0,
                  topPadding=0, bottomPadding=0)
    frame.addFromList(list(items), c)


def footer(c, n):
    c.setFont("LS", 9)
    c.drawCentredString(W / 2, 40, str(n))


def text_pdf(img_box, caption_y, caption=CAPTION):
    """Native text pages; page 2 leaves a gap at img_box (x, y, w, h)."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Saint Brannock's Church")
    flow(c, [Paragraph(P1[0], HEAD)] + [Paragraph(t, BODY) for t in P1[1]], H - M)
    footer(c, 1); c.showPage()
    x, y, w, h = img_box
    flow(c, [Paragraph(P2[0], HEAD)] + [Paragraph(t, BODY) for t in P2[1]], H - M, y + h + 6)
    flow(c, [Paragraph(caption, CAP)], caption_y, caption_y - 16)
    flow(c, [Paragraph(t, BODY) for t in P2_AFTER], caption_y - 22)
    footer(c, 2); c.showPage()
    flow(c, [Paragraph(P3[0], HEAD)] + [Paragraph(t, BODY) for t in P3[1]], H - M)
    footer(c, 3); c.showPage()
    c.save()
    return buf.getvalue()


def photo(w, h):
    """Photo-like low-detail scene (sky gradient, hills, gate, branch)."""
    small = Image.new("RGB", (w // 8, h // 8))
    d = ImageDraw.Draw(small)
    sw, sh = small.size
    for yy in range(sh):
        t = yy / sh
        d.line([(0, yy), (sw, yy)], fill=(int(150 + 60 * t), int(180 + 40 * t), int(220 - 30 * t)))
    d.polygon([(0, sh * .55), (sw * .3, sh * .45), (sw * .7, sh * .58), (sw, sh * .5), (sw, sh), (0, sh)],
              fill=(70, 110, 60))
    for k in range(9):  # headstones
        x = sw * (.08 + k * .1)
        d.rectangle([x, sh * .62, x + sw * .035, sh * .78], fill=(140, 140, 135))
    d.rectangle([sw * .38, sh * .35, sw * .62, sh * .8], outline=(90, 60, 40), width=max(2, sw // 150))
    d.line([(sw * .05, sh * .3), (sw * .95, sh * .7)], fill=(60, 40, 25), width=sw // 30)
    for k in range(40):
        x = sw * (.1 + k * .02)
        d.ellipse([x, sh * (.3 + k * .009), x + sw * .05, sh * (.36 + k * .009)], fill=(30, 70, 35))
    small = small.filter(ImageFilter.GaussianBlur(2))
    return small.resize((w, h), Image.Resampling.BICUBIC)


def add_image(data, xobj_dict, box, mask=None):
    pdf = pikepdf.open(io.BytesIO(data))
    page = pdf.pages[1]
    image = pikepdf.Stream(pdf, xobj_dict.pop("_data"), **xobj_dict)
    if mask is not None:
        image.SMask = pikepdf.Stream(pdf, mask.pop("_data"), **mask)
    if "/XObject" not in page.Resources:
        page.Resources.XObject = pikepdf.Dictionary()
    page.Resources.XObject["/ImHuge"] = image
    x, y, w, h = box
    # Painted first, like Word: the picture, then the text.
    page.contents_add(pikepdf.Stream(pdf, f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {y:.2f} cm /ImHuge Do Q\n".encode()),
                      prepend=True)
    out = io.BytesIO()
    pdf.save(out, compress_streams=False)
    return out.getvalue()


def variant_a():
    w, h = 12000, 9000
    box = (M + 34, 250, 400, 400 * h / w)
    buf = io.BytesIO()
    photo(w, h).save(buf, "JPEG", quality=70, optimize=True)
    return add_image(text_pdf(box, box[1] - 6), dict(
        _data=buf.getvalue(), Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=w, Height=h,
        ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8, Filter=pikepdf.Name.DCTDecode), box)


def variant_d():
    w, h = 16320, 12240  # 200 MP phone camera (e.g. Galaxy S23 Ultra full resolution)
    box = (M + 34, 250, 400, 400 * h / w)
    buf = io.BytesIO()
    photo(w, h).save(buf, "JPEG", quality=70, optimize=True)
    return add_image(text_pdf(box, box[1] - 6), dict(
        _data=buf.getvalue(), Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=w, Height=h,
        ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8, Filter=pikepdf.Name.DCTDecode), box)


def drawing(n):
    """1-bit line drawing: survey map of the churchyard (black lines on white)."""
    im = Image.new("1", (n, n), 1)
    d = ImageDraw.Draw(im)
    lw = n // 800
    d.rectangle([n * .05, n * .05, n * .95, n * .95], outline=0, width=lw * 2)
    d.rectangle([n * .3, n * .2, n * .7, n * .55], outline=0, width=lw)   # church
    d.rectangle([n * .62, n * .12, n * .72, n * .22], outline=0, width=lw)  # tower
    d.ellipse([n * .15, n * .6, n * .35, n * .8], outline=0, width=lw)  # yew
    for k in range(60):  # graves grid
        x, y = n * (.42 + (k % 10) * .05), n * (.62 + (k // 10) * .05)
        d.rectangle([x, y, x + n * .02, y + n * .03], outline=0, width=max(1, lw // 2))
    for k in range(0, n, n // 25):  # contour hatching
        d.line([(k, n * .9), (k + n * .03, n * .93)], fill=0, width=max(1, lw // 2))
    return im


def variant_b():
    n = 20000
    box = (M + 54, 200, 350, 350)
    raw = drawing(n).tobytes()  # 1 bit/px, 1 = white
    caption = "Survey plan of the churchyard showing the yew, the porch and the lych gate (1:200)."
    return add_image(text_pdf(box, box[1] - 6, caption), dict(
        _data=zlib.compress(raw, 9), Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=n, Height=n,
        ColorSpace=pikepdf.Name.DeviceGray, BitsPerComponent=1, Filter=pikepdf.Name.FlateDecode), box)


def variant_c():
    w, h = 12000, 9000
    box = (M + 34, 250, 400, 400 * h / w)
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    cols = [(196, 64, 52), (52, 120, 196), (80, 160, 80), (230, 180, 40)]
    for k in range(4):  # bar chart of roof-fund donations
        d.rectangle([w * (.12 + k * .2), h * (.8 - .15 * (k + 1)), w * (.25 + k * .2), h * .8], fill=cols[k])
    d.line([(w * .08, h * .8), (w * .95, h * .8)], fill=(0, 0, 0), width=30)
    alpha = Image.new("L", (w, h), 255)
    ImageDraw.Draw(alpha).rounded_rectangle([0, 0, w - 1, h - 1], radius=900, fill=255, outline=0, width=200)
    return add_image(text_pdf(box, box[1] - 6), dict(
        _data=zlib.compress(im.tobytes(), 6), Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image,
        Width=w, Height=h, ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8,
        Filter=pikepdf.Name.FlateDecode), box,
        mask=dict(_data=zlib.compress(alpha.tobytes(), 6), Type=pikepdf.Name.XObject,
                  Subtype=pikepdf.Name.Image, Width=w, Height=h, ColorSpace=pikepdf.Name.DeviceGray,
                  BitsPerComponent=8, Filter=pikepdf.Name.FlateDecode))


if __name__ == "__main__":
    v = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else f"huge-image-{v}.pdf"
    data = {"A": variant_a, "B": variant_b, "C": variant_c, "D": variant_d}[v]()
    open(out, "wb").write(data)
    print(out, len(data))
