"""Build the intact source book: an illustrated 8-page English field guide.

Usage: make_book.py OUT.pdf TRUTH.json [LAST]   (LAST: none|photo|pngphoto, picture on the last chapter)

Digital text (embedded TrueType subset with ToUnicode, like Word's Save as PDF),
three JPEG photographs and one Flate (PNG-like) diagram. The text of every page
is written to TRUTH.json so the oracle knows what each page holds.
"""
import io
import json
import random
import sys

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer)

FONT = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
FONT_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
pdfmetrics.registerFont(TTFont("Body", FONT))
pdfmetrics.registerFont(TTFont("BodyB", FONT_B))

body = ParagraphStyle("body", fontName="Body", fontSize=10.5, leading=14, spaceAfter=7, firstLineIndent=12)
head = ParagraphStyle("head", fontName="BodyB", fontSize=16, leading=20, spaceAfter=10, spaceBefore=4)
title = ParagraphStyle("title", fontName="BodyB", fontSize=26, leading=32, alignment=1, spaceAfter=18)
sub = ParagraphStyle("sub", fontName="Body", fontSize=13, leading=18, alignment=1)
cap = ParagraphStyle("cap", fontName="Body", fontSize=8.5, leading=11, alignment=1, spaceAfter=8)

rnd = random.Random(12)


def photo(seed: int, w=1400, h=950) -> bytes:
    """A noisy landscape-like photograph; JPEG baseline, ~200-300 KB."""
    r = random.Random(seed)
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    sky = (r.randint(90, 140), r.randint(140, 190), r.randint(200, 240))
    for y in range(h):
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(sky[0] * (1 - t) + 60 * t), int(sky[1] * (1 - t) + 110 * t),
                                        int(sky[2] * (1 - t) + 50 * t)))
    for _ in range(40):
        x, y = r.randint(0, w), r.randint(h // 3, h)
        rad = r.randint(30, 160)
        d.ellipse([x - rad, y - rad, x + rad, y + rad // 2],
                  fill=(r.randint(20, 90), r.randint(70, 150), r.randint(20, 70)))
    noise = Image.effect_noise((w, h), 40).convert("RGB")
    img = Image.blend(img, noise, 0.18).filter(ImageFilter.GaussianBlur(0.6))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return out.getvalue()


def diagram() -> bytes:
    """A line-art life-cycle diagram (stored Flate by reportlab)."""
    img = Image.new("RGB", (900, 600), "white")
    d = ImageDraw.Draw(img)
    for i, (x, y) in enumerate([(150, 300), (450, 120), (750, 300), (450, 480)]):
        d.ellipse([x - 90, y - 55, x + 90, y + 55], outline=(30, 60, 140), width=6,
                  fill=(220, 230, 250 - 20 * i))
    for a, b in [((240, 270), (360, 150)), ((540, 150), (660, 270)), ((660, 330), (540, 450)),
                 ((360, 450), (240, 330))]:
        d.line([a, b], fill=(140, 30, 30), width=8)
    for k in range(0, 900, 30):
        d.line([(k, 590), (k + 15, 590)], fill=(100, 100, 100), width=3)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


SENT = [
    "The {a} meadow wakes slowly in late spring, when the soil has finally lost the cold of winter.",
    "Careful observers learn to recognise the {a} plants by the shape of their leaves rather than their flowers.",
    "Most visitors walk straight past the small {a} beetles that live under the loose stones by the path.",
    "In a dry summer the {a} grasses turn golden within a fortnight and the birds move to the river.",
    "Our grandparents gathered {a} herbs here every July and dried them in bundles under the roof.",
    "A notebook, a pencil and a hand lens are all the equipment a beginner really needs.",
    "Patience matters more than expensive binoculars, because animals return once they stop noticing you.",
    "The old shepherd's track still crosses the {a} slope, although it is now overgrown with brambles.",
    "Every season brings a different set of colours, sounds and smells to the {a} hillside.",
    "Children often notice the details that adults overlook, such as a snail shell or a fallen feather.",
]
ADJ = ["northern", "quiet", "eastern", "wild", "upper", "sunny", "flooded", "rocky", "hidden", "wide"]


def para() -> str:
    return " ".join(rnd.choice(SENT).format(a=rnd.choice(ADJ)) for _ in range(rnd.randint(4, 6)))


def main(out_pdf: str, truth_json: str, last: str = "none") -> None:
    last = None if last == "none" else last
    pages: list[list[str]] = []
    story = []
    cur: list[str] = []

    def add(kind, text, style):
        story.append(Paragraph(text, style))
        cur.append(text)

    def brk():
        nonlocal cur
        story.append(PageBreak())
        pages.append(cur)
        cur = []

    add("title", "Field Notes from the Meadow", title)
    add("sub", "A Beginner's Guide to the Living Hillside", sub)
    story.append(Spacer(1, 30))
    add("sub", "Margaret Ellison", sub)
    brk()
    chapters = [("1. Getting Started", None), ("2. Spring Flowers", "photo"),
                ("3. The Life of a Beetle", "diagram"), ("4. Summer on the Slope", "photo"),
                ("5. Birds by the River", "photo"), ("6. Autumn Colours", None), ("7. Keeping a Journal", last)]
    photos = 0
    for n, (name, pic) in enumerate(chapters):
        add("head", name, head)
        add("p", para(), body)
        if pic in ("photo", "pngphoto"):
            photos += 1
            data = photo(100 + n)
            if pic == "pngphoto":  # the same picture pasted as PNG: Word stores it /FlateDecode
                buf = io.BytesIO()
                Image.open(io.BytesIO(data)).resize((700, 475)).save(buf, "PNG")
                data = buf.getvalue()
            story.append(RLImage(io.BytesIO(data), width=110 * mm, height=110 * mm * 950 / 1400))
            add("cap", f"Figure {n + 1}. The hillside photographed in the {['morning', 'evening', 'rain', 'snow'][photos - 1]}.", cap)
        elif pic == "diagram":
            story.append(RLImage(io.BytesIO(diagram()), width=100 * mm, height=100 * mm * 600 / 900))
            add("cap", f"Figure {n + 1}. The four stages in the life of a meadow beetle.", cap)
        add("p", para(), body)
        if pic is None:
            add("p", para(), body)
        brk()
    pages.append(cur) if cur else None
    doc = SimpleDocTemplate(out_pdf, pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm, title="Field Notes from the Meadow",
                            author="Margaret Ellison", creator="Microsoft® Word for Microsoft 365")
    doc.build(story)
    json.dump({"pages": pages}, open(truth_json, "w"), indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:4])
