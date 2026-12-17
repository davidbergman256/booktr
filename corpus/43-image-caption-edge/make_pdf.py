"""Generate the 43-image-caption-edge corpus PDFs (synthetic, deterministic).

A Word-style illustrated museum booklet (Letter, Liberation Serif, producer
"Microsoft Word for Microsoft 365"):
  * a washed-out picture watermark behind the body text of every page
    (Word header watermark, ~30% of the page),
  * figure 1 with a caption ABOVE and a source line BELOW,
  * figure 2, a large map (>35% of the page) whose labels and caption are
    live text printed INSIDE the picture,
  * plate I: a full-page plate (~88% of the page) with a one-line caption,
  * figure 3: one panorama split across two pages (bottom of p5, top of p6),
  * an afterword page printed over a full-page parchment background picture.
Every page has a visible, decodable text layer.

Usage: toolsvenv/bin/python make_pdf.py [OUTDIR]   -> painted-coast-guide.pdf, truth.json
"""
from __future__ import annotations

import io
import json
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("Serif", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SerifB", FONTS + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("SerifI", FONTS + "LiberationSerif-Italic.ttf"))
pdfmetrics.registerFont(TTFont("Sans", FONTS + "LiberationSans-Regular.ttf"))

W, H = letter
M = 72
rng = random.Random(43)


def jpeg(img: Image.Image, q=70) -> ImageReader:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=q)
    buf.seek(0)
    return ImageReader(buf)


def painting(w, h, seed, sky=(250, 200, 140), sea=(40, 80, 130)):
    r = random.Random(seed)
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    hor = int(h * .55)
    for y in range(h):
        if y < hor:
            t = y / hor
            c = tuple(int(sky[i] * (1 - t) + (120, 160, 210)[i] * t) for i in range(3))
        else:
            t = (y - hor) / (h - hor)
            c = tuple(int(sea[i] * (1 - t * .5)) for i in range(3))
        d.line([(0, y), (w, y)], fill=c)
    for _ in range(40):
        x, y = r.randrange(w), r.randrange(hor, h)
        d.line([(x, y), (x + r.randrange(10, 60), y)], fill=(200, 220, 240), width=2)
    # hills, boats, lighthouse
    d.polygon([(0, hor), (w * .3, hor - h * .15), (w * .55, hor)], fill=(70, 90, 60))
    for k in range(5):
        bx, by = r.randrange(w), r.randrange(hor + 10, h - 20)
        d.polygon([(bx, by), (bx + 40, by), (bx + 32, by + 10), (bx + 8, by + 10)], fill=(90, 50, 30))
        d.line([(bx + 20, by), (bx + 20, by - 35)], fill=(60, 40, 20), width=2)
        d.polygon([(bx + 21, by - 34), (bx + 21, by - 4), (bx + 38, by - 6)], fill=(235, 230, 210))
    lx = int(w * .8)
    d.rectangle([lx, hor - h * .3, lx + 18, hor], fill=(230, 230, 225))
    d.rectangle([lx - 3, hor - h * .33, lx + 21, hor - h * .3], fill=(180, 40, 30))
    return img.filter(ImageFilter.GaussianBlur(1.2))


def map_image(w, h):
    img = Image.new("RGB", (w, h), (236, 226, 196))
    d = ImageDraw.Draw(img)
    d.polygon([(0, h * .6), (w * .4, h * .5), (w * .7, h * .65), (w, h * .55), (w, h), (0, h)], fill=(150, 190, 215))
    for i in range(0, w, 40):
        d.line([(i, 0), (i, h * .5)], fill=(215, 205, 175))
    for (x, y) in [(.2, .3), (.45, .25), (.6, .4), (.3, .45)]:
        d.rectangle([w * x, h * y, w * x + 60, h * y + 40], fill=(170, 120, 90), outline=(90, 60, 40))
    d.line([(w * .45, h * .53), (w * .5, h * .75)], fill=(110, 80, 50), width=8)  # pier
    d.ellipse([w * .82 - 12, h * .42 - 12, w * .82 + 12, h * .42 + 12], fill=(200, 50, 40))
    # bottom strip where the caption is printed inside the picture
    d.rectangle([0, h * .9, w, h], fill=(250, 245, 230))
    return img


def watermark(w, h):
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    cx, cy = w / 2, h / 2
    for k in range(12):
        a = k * math.pi / 6
        d.line([(cx, cy), (cx + math.cos(a) * w * .45, cy + math.sin(a) * h * .45)], fill=(228, 232, 240), width=6)
    d.ellipse([cx - w * .3, cy - h * .3, cx + w * .3, cy + h * .3], outline=(222, 228, 238), width=14)
    d.ellipse([cx - w * .12, cy - h * .12, cx + w * .12, cy + h * .12], fill=(232, 236, 244))
    return img


def parchment(w, h):
    r = random.Random(7)
    img = Image.new("RGB", (w, h), (244, 232, 204))
    px = img.load()
    for _ in range(w * h // 6):
        x, y = r.randrange(w), r.randrange(h)
        v = r.randrange(-18, 8)
        c = px[x, y]
        px[x, y] = (max(0, c[0] + v), max(0, c[1] + v), max(0, c[2] + v))
    d = ImageDraw.Draw(img)
    d.rectangle([8, 8, w - 9, h - 9], outline=(160, 120, 70), width=5)
    return img.filter(ImageFilter.GaussianBlur(.8))


def wrap(c, text, font, size, width):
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


def para(c, text, y, font="Serif", size=12, lead=15.5, x=M, width=W - 2 * M, indent=18, after=8):
    lines = wrap(c, text, font, size, width - indent)
    c.setFont(font, size)
    for n, line in enumerate(lines):
        c.drawString(x + (indent if n == 0 else 0), y, line)
        y -= lead
    return y - after


def centered(c, text, y, font="SerifI", size=11):
    c.setFont(font, size)
    c.drawCentredString(W / 2, y, text)


WM = watermark(560, 560)


def page_start(c, n, wm=True):
    if wm:
        # Word picture watermark ("washout"): drawn first, behind the text.
        c.drawImage(jpeg(WM, 80), (W - 380) / 2, (H - 380) / 2, 380, 380)
    c.setFont("Serif", 9)
    c.drawCentredString(W / 2, 40, str(n))


TEXT = {
    "p1a": "This little guide accompanies the permanent collection of the Harbour Museum in Saltmere. It was written for visitors who prefer to walk slowly and read beside the paintings rather than listen to a recorded tour.",
    "p1b": "The museum occupies the former customs house on the quay. Its rooms are small, the floors creak, and the windows still look out over the boats that appear in many of the pictures described on the following pages.",
    "p2a": "Saltmere became a painters' town by accident. In the summer of 1872 a storm kept a group of students from the city academy in the harbour for three weeks, and they spent the days sketching the fishing fleet.",
    "p2b": "The earliest surviving canvas from that summer shows the harbour at first light. The fishermen are already at work, while the sky still holds the pale orange colour that the students would try to capture for decades.",
    "p2c": "Visitors often ask why the lighthouse looks taller than it does today. The answer is simple: the painter exaggerated it on purpose, because his teacher had told him that a picture needs one strong vertical line.",
    "p3a": "By the end of the century the old town had grown along the shore. The map below was drawn by the harbour master in 1890 and shows the buildings that the painters knew best.",
    "p3b": "Most of these buildings still stand. The fish market is now a cafe, and the old pier was rebuilt in stone after the great storm, but the lighthouse has never been moved from its rock.",
    "p5a": "The most ambitious work in the collection is a panorama of the whole bay. It was painted on a single long strip of canvas and was meant to hang around the walls of a circular room that was never built.",
    "p5b": "When the museum opened, the panorama had to be divided for the printed catalogue, which is why it appears here across two pages. In the gallery itself you can see it whole, mounted on a curved wall.",
    "p6a": "Look closely at the right-hand side of the panorama. The small figure in a red coat standing on the pier is believed to be the painter herself, who liked to hide a portrait of herself in every large picture.",
    "p7a": "Thank you for visiting the Harbour Museum. The collection continues to grow through the generosity of local families who keep finding forgotten sketches in their attics and cellars.",
    "p7b": "If you have a picture of Saltmere that you would like us to see, please leave a note at the front desk. Every painting, however small, adds another piece to the story of this harbour.",
}
CAPTIONS = {
    "fig1_above": "Figure 1. The harbour at dawn, painted in 1874.",
    "fig1_below": "Source: private collection, reproduced with kind permission of the owner.",
    "fig2_inside": "Figure 2. Map of the old town drawn by the harbour master.",
    "plate": "Plate I. The storm of 1881, oil on canvas.",
    "fig3": "Figure 3. Panorama of the bay, continued from the previous page.",
}
LABELS = ["Lighthouse", "Old pier", "Fish market", "Customs house"]


def build(path: Path):
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setAuthor("Harbour Museum Friends")
    c.setTitle("Harbour Museum guide")
    c.setCreator("Microsoft\u00ae Word for Microsoft 365")
    c.setProducer("Microsoft\u00ae Word for Microsoft 365")

    # Page 1: title page with body text over the watermark
    page_start(c, 1)
    c.setFont("SerifB", 24)
    c.drawCentredString(W / 2, H - 140, "The Painted Coast")
    c.setFont("SerifI", 15)
    c.drawCentredString(W / 2, H - 168, "A Short Guide to the Harbour Museum")
    c.setFont("Serif", 12)
    c.drawCentredString(W / 2, H - 200, "by Margaret Ellison")
    y = H - 270
    y = para(c, TEXT["p1a"], y)
    y = para(c, TEXT["p1b"], y)
    c.showPage()

    # Page 2: caption above and source line below a figure
    page_start(c, 2)
    c.setFont("SerifB", 16)
    c.drawString(M, H - M - 10, "Chapter One: The Harbour")
    y = H - M - 44
    y = para(c, TEXT["p2a"], y)
    y -= 4
    centered(c, CAPTIONS["fig1_above"], y)
    y -= 8
    ih = 210
    c.drawImage(jpeg(painting(600, 420, 1)), (W - 320) / 2, y - ih, 320, ih)
    y -= ih + 14
    centered(c, CAPTIONS["fig1_below"], y, size=9)
    y -= 26
    y = para(c, TEXT["p2b"], y)
    y = para(c, TEXT["p2c"], y)
    c.showPage()

    # Page 3: large map with live-text labels and caption inside the picture
    page_start(c, 3)
    y = H - M - 10
    y = para(c, TEXT["p3a"], y)
    mw, mh = 468, 372  # 36% of the page
    mx, my = M, y - mh - 4
    c.drawImage(jpeg(map_image(936, 744)), mx, my, mw, mh)
    c.setFont("Sans", 10)
    for label, (fx, fy) in zip(LABELS, [(.82, .42), (.5, .75), (.2, .3), (.6, .4)]):
        c.drawString(mx + fx * mw - 20, my + mh - fy * mh - 30, label)
    c.setFont("SerifI", 10.5)
    c.drawCentredString(mx + mw / 2, my + mh * .035, CAPTIONS["fig2_inside"])
    y = my - 22
    y = para(c, TEXT["p3b"], y)
    c.showPage()

    # Page 4: full-page plate with a short caption in the bottom margin
    page_start(c, 4, wm=False)
    c.drawImage(jpeg(painting(1160, 1480, 4, sky=(90, 100, 120), sea=(30, 50, 70))), 16, 46, 580, 730)
    centered(c, CAPTIONS["plate"], 26, size=10)
    c.showPage()

    # Page 5: top half of a panorama at the foot of the page
    pano = painting(1800, 600, 5)
    page_start(c, 5)
    c.setFont("SerifB", 16)
    c.drawString(M, H - M - 10, "Chapter Two: The Bay")
    y = H - M - 44
    y = para(c, TEXT["p5a"], y)
    y = para(c, TEXT["p5b"], y)
    left = pano.crop((0, 0, 900, 600))
    c.drawImage(jpeg(left), M, 60, 468, 312)
    c.showPage()

    # Page 6: second half at the top, caption below, then prose
    page_start(c, 6)
    right = pano.crop((900, 0, 1800, 600))
    c.drawImage(jpeg(right), M, H - M - 312, 468, 312)
    y = H - M - 312 - 18
    centered(c, CAPTIONS["fig3"], y)
    y -= 30
    y = para(c, TEXT["p6a"], y)
    c.showPage()

    # Page 7: afterword printed over a full-page parchment picture
    c.drawImage(jpeg(parchment(612, 792), 60), 0, 0, W, H)
    c.setFont("Serif", 9)
    c.drawCentredString(W / 2, 40, "7")
    c.setFont("SerifB", 16)
    c.drawString(M, H - M - 10, "Afterword")
    y = H - M - 44
    y = para(c, TEXT["p7a"], y)
    y = para(c, TEXT["p7b"], y)
    c.showPage()
    c.save()


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    build(out / "painted-coast-guide.pdf")
    (out / "truth.json").write_text(json.dumps({"paragraphs": TEXT, "captions": CAPTIONS, "labels": LABELS},
                                               indent=1), "utf-8")


if __name__ == "__main__":
    main()
