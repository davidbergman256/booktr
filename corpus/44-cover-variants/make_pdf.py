"""Generate the 44-cover-variants corpus PDFs (synthetic, deterministic).

Usage: toolsvenv/bin/python make_pdf.py OUTDIR

A self-published 6x9in novel exported from Word with all of its front and back
matter: front cover, half-title page, frontispiece plate facing the title page,
title page, copyright page, dedication, two chapters, and the back cover with a
blurb, review quotes, ISBN and a barcode.

Variants (front cover / back cover):
  a  text-only cover: live text on an inset navy panel (Word shape behind text);
     back cover blurb on an inset tinted panel
  b  image cover: full-bleed painting with live title text overlaid;
     back cover blurb printed over a full-bleed photo background
  c  text-only cover whose display title was converted to outlines (vector
     glyph paths, no text layer) while tagline and author stay live text;
     back cover as in a
Writes keeper-<variant>.pdf and truth.json (text that must survive).
"""
from __future__ import annotations

import io
import json
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

W, H = 432.0, 648.0  # 6 x 9 in
FONTS = "/usr/share/fonts/truetype/crosextra/"
pdfmetrics.registerFont(TTFont("Caladea", FONTS + "Caladea-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Caladea-Bold", FONTS + "Caladea-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Caladea-Italic", FONTS + "Caladea-Italic.ttf"))
pdfmetrics.registerFont(TTFont("Carlito", FONTS + "Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", FONTS + "Carlito-Bold.ttf"))

TITLE = "The Keeper of Gull Rock"
AUTHOR = "Margaret Ellery"
TAGLINE = "One light. One winter. One secret the sea would not keep."
FRONTIS_CAPTION = "The light at Gull Rock as it stood in the winter of 1887, from a drawing by the author."
COPYRIGHT = [
    "Copyright 2021 by Margaret Ellery. All rights reserved.",
    "No part of this book may be reproduced in any form without written permission from the publisher, "
    "except for brief quotations in a review.",
    "This is a work of fiction. Names, characters and places are products of the author's imagination.",
    "First edition. Printed in the United States of America.",
]
DEDICATION = "For my father, who kept the lamp burning when the rest of us were asleep."
CHAPTERS = [
    ("Chapter One", [
        "The supply boat came only twice a month, and in November it often did not come at all. Thomas Hale "
        "had learned to measure the season by the coal heap behind the oil house, which shrank a little every "
        "evening while the light above it burned on.",
        "He kept a log in a ledger bound in green cloth. Each night he wrote the hour the lamp was lit, the "
        "state of the wind, and the ships that passed close enough to read. Most nights there were none, and "
        "he wrote that down as well, because his father had taught him that an empty page was still a record.",
        "On the ninth of the month the fog came in so thick that he could not see the gallery rail from the "
        "lantern room. He wound the fog bell by hand until his shoulders burned, counting the strokes aloud so "
        "that he would not lose the rhythm in the dark.",
        "When the fog lifted at dawn there was a small boat drawn up on the shingle below the tower. Nobody had "
        "rowed it there that he could see, and nobody answered when he called down from the rocks.",
    ]),
    ("Chapter Two", [
        "The boat was painted a faded blue, with a name on the transom that the salt had nearly taken. Thomas "
        "could make out only three letters, and he copied them into the ledger as carefully as he could.",
        "Inside it he found a canvas bag, a tin of ship's biscuit, and a letter wrapped in oilcloth. The letter "
        "was addressed to the keeper of Gull Rock, though it did not give his name, and it was dated a year "
        "before he had taken the post.",
        "He did not open it that morning. He set it on the shelf beside the barometer and went about his "
        "work, trimming the wicks and polishing the great lens, but all day he felt the letter watching him "
        "from across the room.",
        "That night the light failed for the first time in eleven years. It was out for less than a minute, "
        "and when it caught again he told himself it was the wind, though there was no wind at all.",
    ]),
]
BLURB = [
    "In the winter of 1887, Thomas Hale takes the loneliest post on the Maine coast: a granite tower on a "
    "rock twelve miles from shore, with no company but the gulls and a ledger left by the keeper before him.",
    "When an empty boat washes up below the light, carrying a letter addressed to the keeper of Gull Rock "
    "and dated a year before his arrival, Thomas begins to suspect that his predecessor did not simply leave.",
    "A haunting story of duty, grief and the stubborn hope that keeps a lamp burning through the longest night.",
]
QUOTES = [
    ("Quiet, salt-stung and impossible to put down.", "The Portland Review"),
    ("Ellery writes the sea as if she had kept a light herself.", "Coastal Books Quarterly"),
]
ISBN = "ISBN 978-1-7391-0442-6"


def painting(width: int, height: int, seed: int, dawn: bool = True) -> Image.Image:
    """A painterly seascape with a lighthouse (deterministic)."""
    rnd = random.Random(seed)
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    horizon = int(height * .62)
    for y in range(horizon):
        t = y / horizon
        top, bottom = ((38, 52, 96), (236, 168, 120)) if dawn else ((18, 30, 58), (92, 120, 150))
        draw.line([(0, y), (width, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    for y in range(horizon, height):
        t = (y - horizon) / (height - horizon)
        draw.line([(0, y), (width, y)], fill=(int(40 - 20 * t), int(70 - 30 * t), int(100 - 40 * t)))
    for _ in range(400):
        x, y = rnd.randrange(width), rnd.randrange(horizon, height)
        draw.line([(x, y), (x + rnd.randrange(8, 40), y)], fill=(120, 150, 175), width=1)
    rock = [(int(width * .48), height), (int(width * .55), int(height * .70)), (int(width * .66), int(height * .66)),
            (int(width * .80), int(height * .71)), (int(width * .90), height)]
    draw.polygon(rock, fill=(46, 40, 38))
    bx, by, bw, bh = int(width * .64), int(height * .36), int(width * .06), int(height * .31)
    draw.polygon([(bx, by + bh), (bx + bw, by + bh), (bx + int(bw * .8), by), (bx + int(bw * .2), by)],
                 fill=(232, 228, 220))
    for k in range(3):
        yy = by + int(bh * (.25 + .25 * k))
        draw.rectangle([bx, yy, bx + bw, yy + int(bh * .06)], fill=(160, 40, 36))
    draw.rectangle([bx + int(bw * .15), by - int(bh * .12), bx + int(bw * .85), by], fill=(250, 220, 120))
    cx, cy = bx + bw // 2, by - int(bh * .06)
    for angle in (-.2, .1):
        draw.polygon([(cx, cy), (0, int(cy + math.tan(angle) * cx) - 30), (0, int(cy + math.tan(angle) * cx) + 30)],
                     fill=(250, 236, 170))
    for _ in range(14):
        x, y = rnd.randrange(width), rnd.randrange(int(height * .1), int(height * .5))
        draw.arc([x, y, x + 24, y + 12], 200, 340, fill=(30, 30, 40), width=2)
    return img.filter(ImageFilter.GaussianBlur(1.2))


def jpeg(img: Image.Image, quality: int = 72) -> ImageReader:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    buf.seek(0)
    return ImageReader(buf)


def centered(c, text, y, font, size, color=None):
    c.setFont(font, size)
    if color is not None:
        c.setFillColor(color)
    c.drawCentredString(W / 2, y, text)


def wrap(text, font, size, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if pdfmetrics.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def paragraph(c, text, x, y, width, font="Caladea", size=11, leading=15.5, indent=18, color=None, align="left"):
    if color is not None:
        c.setFillColor(color)
    lines = wrap(text, font, size, width - indent)
    c.setFont(font, size)
    for n, line in enumerate(lines):
        if align == "center":
            c.drawCentredString(x + width / 2, y, line)
        else:
            c.drawString(x + (indent if n == 0 else 0), y, line)
        y -= leading
    return y


def outlined_title(c, lines, y0, size, color):
    """Draw display lettering as filled glyph outlines (no text layer)."""
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.ttLib import TTFont as FT

    font = FT(FONTS + "Caladea-Bold.ttf")
    glyphs, cmap, upem = font.getGlyphSet(), font.getBestCmap(), font["head"].unitsPerEm
    hmtx = font["hmtx"]
    scale = size / upem
    c.setFillColor(color)
    y = y0
    for line in lines:
        total = sum(hmtx[cmap[ord(ch)]][0] for ch in line) * scale
        x = (W - total) / 2
        for ch in line:
            name = cmap[ord(ch)]
            pen = RecordingPen()
            glyphs[name].draw(pen)
            path = c.beginPath()
            current = None
            for op, pts in pen.value:
                pts = [(x + px * scale, y + py * scale) for px, py in pts]
                if op == "moveTo":
                    path.moveTo(*pts[0]); current = pts[0]
                elif op == "lineTo":
                    path.lineTo(*pts[0]); current = pts[0]
                elif op == "qCurveTo":
                    # quadratic B-spline -> cubic segments
                    q = list(pts)
                    start = current
                    for i in range(len(q) - 1):
                        ctrl = q[i]
                        end = q[i + 1] if i == len(q) - 2 else ((q[i][0] + q[i + 1][0]) / 2, (q[i][1] + q[i + 1][1]) / 2)
                        c1 = (start[0] + 2 / 3 * (ctrl[0] - start[0]), start[1] + 2 / 3 * (ctrl[1] - start[1]))
                        c2 = (end[0] + 2 / 3 * (ctrl[0] - end[0]), end[1] + 2 / 3 * (ctrl[1] - end[1]))
                        path.curveTo(*c1, *c2, *end)
                        start = end
                    current = start
                elif op == "curveTo":
                    path.curveTo(*pts[0], *pts[1], *pts[2]); current = pts[2]
                elif op in ("closePath", "endPath"):
                    path.close()
            c.drawPath(path, stroke=0, fill=1)
            x += hmtx[name][0] * scale
        y -= size * 1.12


NAVY, GOLD, CREAM = HexColor("#1d2a4a"), HexColor("#c9a54a"), HexColor("#f4efe4")


def front_cover(c, variant):
    if variant == "b":
        c.drawImage(jpeg(painting(900, 1350, 7)), 0, 0, W, H)
        centered(c, "THE KEEPER", H - 120, "Caladea-Bold", 44, white)
        centered(c, "OF GULL ROCK", H - 166, "Caladea-Bold", 44, white)
        centered(c, TAGLINE, H - 200, "Caladea-Italic", 12, white)
        centered(c, "MARGARET ELLERY", 54, "Carlito-Bold", 20, white)
        return
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(NAVY)
    c.rect(30, 30, W - 60, H - 60, stroke=0, fill=1)
    c.setStrokeColor(GOLD)
    c.setLineWidth(1.5)
    c.rect(42, 42, W - 84, H - 84, stroke=1, fill=0)
    if variant == "c":
        outlined_title(c, ["THE KEEPER", "OF GULL", "ROCK"], H - 170, 50, white)
    else:
        centered(c, "THE KEEPER", H - 170, "Caladea-Bold", 50, white)
        centered(c, "OF GULL", H - 226, "Caladea-Bold", 50, white)
        centered(c, "ROCK", H - 282, "Caladea-Bold", 50, white)
    c.setStrokeColor(GOLD)
    c.line(W / 2 - 60, H - 315, W / 2 + 60, H - 315)
    centered(c, "A NOVEL", H - 345, "Carlito", 14, GOLD)
    c.setFillColor(white)
    paragraph(c, TAGLINE, 70, H - 400, W - 140, font="Caladea-Italic", size=13, leading=18, indent=0, align="center")
    centered(c, "MARGARET ELLERY", 80, "Carlito-Bold", 20, GOLD)


def back_cover(c, variant):
    if variant == "b":
        c.drawImage(jpeg(painting(900, 1350, 11, dawn=False)), 0, 0, W, H)
        ink = white
    else:
        c.setFillColor(CREAM)
        c.rect(0, 0, W, H, stroke=0, fill=1)
        c.setFillColor(HexColor("#dfe6ee"))
        c.rect(30, 120, W - 60, H - 150, stroke=0, fill=1)
        ink = NAVY
    y = H - 80
    for text in BLURB:
        y = paragraph(c, text, 54, y, W - 108, font="Caladea", size=12, leading=16.5, indent=0, color=ink) - 10
    y -= 6
    for quote, source in QUOTES:
        c.setFillColor(ink)
        centered(c, f"\u201c{quote}\u201d", y, "Caladea-Italic", 11.5)
        centered(c, f"\u2014 {source}", y - 15, "Carlito", 10)
        y -= 40
    # barcode box (white) with vector bars, ISBN and price
    c.setFillColor(white)
    c.rect(W - 190, 36, 150, 74, stroke=0, fill=1)
    rnd = random.Random(3)
    x = W - 180
    c.setFillColor(HexColor("#000000"))
    while x < W - 54:
        w = rnd.choice([0.9, 0.9, 1.8, 2.7])
        c.rect(x, 52, w, 46, stroke=0, fill=1)
        x += w + rnd.choice([0.9, 1.8, 2.7])
    c.setFont("Carlito", 7)
    c.drawString(W - 180, 42, ISBN)
    c.setFillColor(ink)
    c.setFont("Carlito-Bold", 10)
    c.drawString(44, 60, "FICTION / Historical")
    c.drawString(44, 46, "US $16.99")


def folio(c, n):
    c.setFont("Caladea", 9.5)
    c.setFillColor(HexColor("#000000"))
    c.drawCentredString(W / 2, 36, str(n))


def build(variant: str, out: Path) -> None:
    c = canvas.Canvas(str(out), pagesize=(W, H), pageCompression=1)
    c.setTitle(TITLE)
    c.setAuthor(AUTHOR)
    c.setCreator("Microsoft\u00ae Word for Microsoft 365")
    c.setProducer("Microsoft\u00ae Word for Microsoft 365")
    black = HexColor("#000000")
    # 1 front cover
    front_cover(c, variant)
    c.showPage()
    # 2 half-title
    centered(c, TITLE, H * .66, "Caladea", 18, black)
    c.showPage()
    # 3 frontispiece facing the title page
    c.drawImage(jpeg(painting(700, 930, 5)), 54, 150, W - 108, (W - 108) * 930 / 700)
    c.setFillColor(black)
    paragraph(c, FRONTIS_CAPTION, 60, 122, W - 120, font="Caladea-Italic", size=10, leading=13, indent=0, align="center")
    c.showPage()
    # 4 title page
    centered(c, "THE KEEPER", H - 170, "Caladea-Bold", 30, black)
    centered(c, "OF GULL ROCK", H - 206, "Caladea-Bold", 30, black)
    centered(c, "A Novel", H - 246, "Caladea-Italic", 15)
    centered(c, "Margaret Ellery", H - 330, "Caladea", 16)
    centered(c, "Harbour Light Press", 90, "Carlito", 11)
    centered(c, "Portland, Maine", 76, "Carlito", 10)
    c.showPage()
    # 5 copyright page
    y = 220
    for text in COPYRIGHT:
        y = paragraph(c, text, 54, y, W - 108, font="Caladea", size=9, leading=12, indent=0, color=black) - 8
    c.drawString(54, y - 4, ISBN)
    c.showPage()
    # 6 dedication
    paragraph(c, DEDICATION, 80, H * .68, W - 160, font="Caladea-Italic", size=12, leading=16, indent=0,
              color=black, align="center")
    c.showPage()
    # chapters
    n = 1
    for heading, paras in CHAPTERS:
        centered(c, heading, H - 150, "Caladea-Bold", 20, black)
        y = H - 200
        for text in paras:
            lines = wrap(text, "Caladea", 11, W - 108 - 18)
            if y - len(lines) * 15.5 < 60:
                folio(c, n); n += 1
                c.showPage()
                y = H - 60
            y = paragraph(c, text, 54, y, W - 108, color=black) - 2
        folio(c, n); n += 1
        c.showPage()
    back_cover(c, variant)
    c.showPage()
    c.save()


def main() -> int:
    outdir = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    variants = sys.argv[2:] or ["a", "b", "c"]
    for variant in variants:
        build(variant, outdir / f"keeper-{variant}.pdf")
    truth = {
        "title": TITLE, "author": AUTHOR,
        "body": {f"ch{i + 1}-p{k + 1}": p for i, (_, ps) in enumerate(CHAPTERS) for k, p in enumerate(ps)},
        "front": {"tagline": TAGLINE, "frontispiece_caption": FRONTIS_CAPTION, "dedication": DEDICATION,
                  **{f"copyright{k + 1}": p for k, p in enumerate(COPYRIGHT)}},
        "back": {**{f"blurb{k + 1}": p for k, p in enumerate(BLURB)},
                 **{f"quote{k + 1}": q for k, (q, _) in enumerate(QUOTES)}},
        "headings": [h for h, _ in CHAPTERS],
    }
    (outdir / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
