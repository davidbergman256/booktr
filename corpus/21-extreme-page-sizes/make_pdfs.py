"""Generate extreme-page-size variants for case 21 (run with toolsvenv python).

A garden-club annual bulletin assembled from several sources (Word pages saved
as PDF, a poster exported from a design app, a business card, a banner):

  A: A4, A4, A0 poster (native text 34-120pt + vector flower art), business
     card (3.5x2in, native 6-9pt text), A4.
  B: business card FIRST (the PDF a phone "scan to PDF" app makes of the card
     stapled to the front), A4, 200x14in banner (native text + vector bunting),
     A4, A0 poster, A4.
  C: A4, A4, A0 *scanned* poster (image-only page, needs OCR), business-card
     page that is a scanned image (image-only), A4.
  D: (the corpus case) A4, business card (native text), A4, A0 poster scanned
     in colour on a large-format scanner at 120 dpi (image-only, paper texture,
     needs OCR), 200x14in banner (native text + 48 vector bunting pennants),
     A0 poster (native text + vector flowers), A4.
"""
import io
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import A4, A0
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONT = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
FONT_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
pdfmetrics.registerFont(TTFont("Serif", FONT))
pdfmetrics.registerFont(TTFont("Serif-Bold", FONT_B))
pdfmetrics.registerFont(TTFont("Sans", SANS))
pdfmetrics.registerFont(TTFont("Sans-Bold", SANS_B))

CARD = (252, 144)          # 3.5 x 2 in
BANNER = (14400, 1008)     # 200 x 14 in, the PDF maximum width

A4_PAGES = [
    ("Riverside Garden Club Annual Bulletin", [
        "Dear members, this bulletin gathers everything that happened in our gardens during the past season, "
        "from the first frost on the allotments to the long golden afternoons of the harvest supper.",
        "Our membership grew to one hundred and twelve households this year, and the waiting list for the "
        "riverside allotments now stretches well into next spring, which the committee takes as a compliment.",
        "We thank the parish council for repairing the water butts and the old greenhouse door, which had been "
        "tied shut with orange baler twine since the storm two winters ago.",
    ]),
    ("Notes from the Allotments", [
        "The broad beans were sown in November under fleece and came through the hard January without a single "
        "loss, although the pigeons discovered them in March and had to be discouraged with netting.",
        "Mrs Pemberton's heritage tomatoes again won the tasting competition, beating the newer hybrid varieties "
        "on flavour by a comfortable margin, and she has kindly promised seed to anyone who asks before April.",
        "Slugs remained the great enemy of every lettuce bed. The copper tape trial on plot nine gave mixed "
        "results, while the beer traps on plot fourteen mostly attracted hedgehogs, who seemed delighted.",
    ]),
    ("Looking Ahead", [
        "Next season we hope to plant a small orchard of old Somerset apple varieties along the eastern hedge, "
        "grafted by volunteers at the February workshop in the village hall.",
        "The committee also proposes a seed library in the porch of the clubhouse, where members can leave and "
        "borrow packets of open pollinated seed saved from their own plots.",
        "Finally, please remember that subscriptions fall due on the first of March and can be paid at any "
        "meeting or by post to the treasurer, whose address appears on the enclosed card.",
    ]),
]

POSTER_TITLE = "Spring Flower Show"
POSTER_PARAS = [
    "Saturday the twelfth of April in the Riverside village hall, doors open at ten in the morning.",
    "Classes for daffodils, tulips, primroses, forced hyacinths and the children's miniature garden in a seed tray.",
    "Teas and homemade cakes served all day by the Women's Institute, with a plant stall by the porch.",
]
CARD_LINES = [("Sans-Bold", 9, "Margaret Holloway"),
              ("Sans", 6.5, "Membership Secretary, Riverside Garden Club"),
              ("Sans", 6.5, "Call me about joining, plot rentals or the seed library."),
              ("Sans", 6.5, "Telephone 01632 960 418")]
MAP_PARAS = [
    "The allotments lie on the north bank of the river, reached by the footbridge behind the church.",
    "Plots one to twenty are nearest the gate; the composting area and the tool shed are beside plot twelve.",
    "Please close the gate behind you, because the vicar's goats have twice eaten the whole cabbage bed.",
]
BANNER_TEXT = "Welcome to the Riverside Garden Club Spring Show"
BANNER_SUB = "Please keep to the gravel paths and do not touch the exhibits on the judging tables."


def wrap(text, font, size, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if pdfmetrics.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    return lines


def a4_page(c, title, paras, folio):
    c.setPageSize(A4)
    w, h = A4
    y = h - 90
    c.setFont("Serif-Bold", 18)
    c.drawString(72, y, title)
    y -= 34
    for para in paras:
        for line in wrap(para, "Serif", 11.5, w - 144):
            c.setFont("Serif", 11.5)
            c.drawString(72, y, line)
            y -= 15
        y -= 9
    c.setFont("Serif", 9)
    c.drawCentredString(w / 2, 40, str(folio))
    c.showPage()


def flower(c, x, y, r):
    c.setFillColor(HexColor("#f2c14e"))
    for k in range(8):
        a = k * math.pi / 4
        c.circle(x + r * math.cos(a), y + r * math.sin(a), r * .55, stroke=0, fill=1)
    c.setFillColor(HexColor("#a0522d"))
    c.circle(x, y, r * .5, stroke=0, fill=1)
    c.setStrokeColor(HexColor("#2e7d32"))
    c.setLineWidth(r * .15)
    c.line(x, y - r * 1.2, x, y - r * 3.2)


def poster_page(c):
    c.setPageSize(A0)
    w, h = A0
    c.setFillColor(HexColor("#1b5e20"))
    c.setFont("Sans-Bold", 150)
    c.drawCentredString(w / 2, h - 400, POSTER_TITLE)
    flower(c, w * .3, h * .62, 140)
    flower(c, w * .5, h * .66, 170)
    flower(c, w * .7, h * .62, 140)
    c.setFillColor(Color(0, 0, 0))
    y = h * .42
    for para in POSTER_PARAS:
        for line in wrap(para, "Sans", 56, w - 500):
            c.setFont("Sans", 56)
            c.drawString(250, y, line)
            y -= 70
        y -= 60
    c.showPage()


def card_page(c):
    c.setPageSize(CARD)
    w, h = CARD
    c.setFillColor(HexColor("#2e7d32"))
    c.rect(0, h - 14, w, 14, stroke=0, fill=1)
    c.setFillColor(Color(0, 0, 0))
    y = h - 40
    for font, size, text in CARD_LINES:
        c.setFont(font, size)
        c.drawString(16, y, text)
        y -= size + 7
    c.showPage()


def banner_page(c):
    c.setPageSize(BANNER)
    w, h = BANNER
    # bunting: triangles all along the top
    for k in range(0, int(w), 300):
        c.setFillColor(HexColor(["#c62828", "#f9a825", "#1565c0", "#2e7d32"][(k // 300) % 4]))
        p = c.beginPath()
        p.moveTo(k + 20, h - 40)
        p.lineTo(k + 280, h - 40)
        p.lineTo(k + 150, h - 260)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
    c.setFillColor(Color(0, 0, 0))
    c.setFont("Sans-Bold", 260)
    c.drawCentredString(w / 2, h * .38, BANNER_TEXT)
    c.setFont("Sans", 90)
    c.drawCentredString(w / 2, h * .12, BANNER_SUB)
    c.showPage()


def raster(size_pt, dpi, draw_fn):
    px = (round(size_pt[0] / 72 * dpi), round(size_pt[1] / 72 * dpi))
    im = Image.new("L", px, 250)
    draw_fn(ImageDraw.Draw(im), px, dpi / 72)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=60)
    return ImageReader(io.BytesIO(buf.getvalue())), buf


def scanned_poster(c):
    def draw(d, px, k):
        f_title = ImageFont.truetype(SANS_B, int(150 * k))
        f = ImageFont.truetype(SANS, int(56 * k))
        d.text((px[0] / 2, 400 * k), POSTER_TITLE, font=f_title, fill=20, anchor="mm")
        for cx in (.3, .5, .7):
            d.ellipse((px[0] * cx - 150 * k, px[1] * .36 - 150 * k, px[0] * cx + 150 * k, px[1] * .36 + 150 * k), fill=120)
        y = px[1] * .58
        for para in POSTER_PARAS:
            for line in wrap(para, "Sans", 56, A0[0] - 500):
                d.text((250 * k, y), line, font=f, fill=10)
                y += 70 * k
            y += 60 * k
    img, _ = raster(A0, 100, draw)
    c.setPageSize(A0)
    c.drawImage(img, 0, 0, A0[0], A0[1])
    c.showPage()


def scanned_card(c):
    def draw(d, px, k):
        d.rectangle((0, 0, px[0], 14 * k), fill=90)
        y = 40 * k
        for font, size, text in CARD_LINES:
            d.text((16 * k, y), text, font=ImageFont.truetype(SANS_B if "Bold" in font else SANS, int(size * k)), fill=10)
            y += (size + 7) * k
    img, _ = raster(CARD, 300, draw)
    c.setPageSize(CARD)
    c.drawImage(img, 0, 0, CARD[0], CARD[1])
    c.showPage()


def scanned_poster_colour(c):
    """A0 poster scanned in colour at 120 dpi: cream paper, grain, slight blotches."""
    import numpy as np
    dpi = 120
    px = (round(A0[0] / 72 * dpi), round(A0[1] / 72 * dpi))
    rng = np.random.default_rng(21)
    base = np.empty((px[1], px[0], 3), np.float32)
    base[:] = (238, 230, 208)
    low = rng.normal(0, 1, (px[1] // 64 + 1, px[0] // 64 + 1)).astype(np.float32)
    low = np.kron(low, np.ones((64, 64), np.float32))[:px[1], :px[0]]
    base += low[..., None] * 6
    base += rng.normal(0, 13, base.shape).astype(np.float32)
    im = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), "RGB")
    d = ImageDraw.Draw(im)
    k = dpi / 72
    d.text((px[0] / 2, 380 * k), "Riverside Village Map", font=ImageFont.truetype(SANS_B, int(140 * k)), fill=(30, 60, 30), anchor="mm")
    d.rectangle((250 * k, 600 * k, px[0] - 250 * k, 1900 * k), outline=(60, 60, 60), width=int(6 * k))
    d.line((250 * k, 1300 * k, px[0] - 250 * k, 1100 * k), fill=(70, 110, 190), width=int(40 * k))
    for cx, cy in ((700, 900), (1500, 1500), (1100, 1650)):
        d.rectangle(((cx - 90) * k, (cy - 60) * k, (cx + 90) * k, (cy + 60) * k), fill=(170, 80, 60))
    f = ImageFont.truetype(SANS, int(54 * k))
    y = 2100 * k
    for para in MAP_PARAS:
        for line in wrap(para, "Sans", 54, A0[0] - 500):
            d.text((250 * k, y), line, font=f, fill=(25, 25, 25))
            y += 68 * k
        y += 60 * k
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=68, dpi=(dpi, dpi))
    c.setPageSize(A0)
    c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 0, 0, A0[0], A0[1])
    c.showPage()


def build(variant):
    out = HERE / f"extreme-sizes-{variant}.pdf"
    c = canvas.Canvas(str(out))
    c.setTitle("Riverside Garden Club Annual Bulletin")
    c.setAuthor("Riverside Garden Club")
    c.setCreator("Microsoft Word")
    if variant == "A":
        a4_page(c, *A4_PAGES[0], 1)
        a4_page(c, *A4_PAGES[1], 2)
        poster_page(c)
        card_page(c)
        a4_page(c, *A4_PAGES[2], 3)
    elif variant == "B":
        card_page(c)
        a4_page(c, *A4_PAGES[0], 1)
        banner_page(c)
        a4_page(c, *A4_PAGES[1], 2)
        poster_page(c)
        a4_page(c, *A4_PAGES[2], 3)
    elif variant == "C":
        a4_page(c, *A4_PAGES[0], 1)
        a4_page(c, *A4_PAGES[1], 2)
        scanned_poster(c)
        scanned_card(c)
        a4_page(c, *A4_PAGES[2], 3)
    elif variant == "D":
        a4_page(c, *A4_PAGES[0], 1)
        card_page(c)
        a4_page(c, *A4_PAGES[1], 2)
        scanned_poster_colour(c)
        banner_page(c)
        poster_page(c)
        a4_page(c, *A4_PAGES[2], 3)
    c.save()
    print(out, out.stat().st_size)


if __name__ == "__main__":
    for v in sys.argv[1:] or ["A", "B", "C", "D"]:
        build(v)
