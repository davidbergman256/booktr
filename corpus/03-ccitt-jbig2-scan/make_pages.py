"""Render 600 DPI bilevel book pages (mode '1') for the ccitt-jbig2-scan case."""
import random, textwrap, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

DPI = 600
W, H = int(8.5 * DPI), int(11 * DPI)
F = "/System/Library/Fonts/Supplemental/"
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
OUT.mkdir(parents=True, exist_ok=True)
random.seed(3)

def font(name, pt):
    return ImageFont.truetype(F + name, int(pt * DPI / 72))

BODY = [
    "The lighthouse keeper's log for the winter of 1887 records forty-one storms, each entered in the same "
    "careful hand, with the barometric reading, the direction of the wind and the number of ships sighted.",
    "Nobody on the island expected the supply boat before March. The keeper rationed the lamp oil, burned "
    "driftwood in the stove and taught his daughter to read the tide tables by candlelight.",
    "When the ice finally broke, the mainland newspapers called the rescue of the schooner Margaret a miracle. "
    "The log calls it a long night's work and nothing more.",
    "Historians have since compared the log with the harbour master's records and found that the keeper "
    "underreported his own part in nearly every rescue he ever described.",
    "His daughter kept the log after him for thirty years. Her entries are shorter, but she added a column "
    "for the birds that struck the lantern glass on foggy nights.",
    "The final volume ends in 1931, when the light was automated and the family moved to the town of "
    "Port Ellen, taking the books with them in a sea chest.",
]
TINY = ("Printed and bound by the Harbour Press. All rights reserved. No part of this publication may be "
        "reproduced, stored in a retrieval system, or transmitted in any form or by any means without the "
        "prior written permission of the publisher. A catalogue record for this book is available from the "
        "British Library. The paper used in this book is acid-free and comes from sustainable sources. "
        "First published 1952; this facsimile edition reproduces the original typesetting, including its "
        "errors, which are listed in the errata at the end of the volume.")

def page_number(d, n):
    f = font("Times New Roman.ttf", 10)
    d.text((W // 2, H - 600), str(n), font=f, fill=0, anchor="mm")

def body_page(paras, n, pt=11.5, header=None):
    im = Image.new("1", (W, H), 1)
    d = ImageDraw.Draw(im)
    f = font("Times New Roman.ttf", pt)
    y = 900
    if header:
        hf = font("Times New Roman Italic.ttf", 9)
        d.text((W // 2, 560), header, font=hf, fill=0, anchor="mm")
    width_chars = int(68 * 11.5 / pt)
    lh = int(pt * 1.35 * DPI / 72)
    for p in paras:
        lines = textwrap.wrap(p, width_chars)
        for i, line in enumerate(lines):
            d.text((750 + (250 if i == 0 else 0), y), line, font=f, fill=0)
            y += lh
        y += lh // 2
    page_number(d, n)
    return im, d, y

def speckle(im, n=4000):
    px = im.load()
    for _ in range(n):
        px[random.randrange(W), random.randrange(H)] = 0

pages = []
# 1: title page
im = Image.new("1", (W, H), 1)
d = ImageDraw.Draw(im)
d.text((W // 2, 1900), "THE KEEPER'S LOG", font=font("Times New Roman Bold.ttf", 30), fill=0, anchor="mm")
d.text((W // 2, 2500), "A History of the Skerry Light", font=font("Times New Roman Italic.ttf", 16), fill=0, anchor="mm")
d.text((W // 2, 3300), "MARGARET HALLORAN", font=font("Times New Roman.ttf", 14), fill=0, anchor="mm")
d.text((W // 2, 5600), "HARBOUR PRESS  ·  EDINBURGH", font=font("Times New Roman.ttf", 10), fill=0, anchor="mm")
speckle(im)
pages.append(im)
# 2: copyright page in tiny print (5.5 pt)
im = Image.new("1", (W, H), 1)
d = ImageDraw.Draw(im)
f = font("Times New Roman.ttf", 5.5)
y = 4200
for line in textwrap.wrap(TINY, 150):
    d.text((750, y), line, font=f, fill=0)
    y += int(5.5 * 1.3 * DPI / 72)
speckle(im)
pages.append(im)
# 2b: dedication page (no folio), a single centred italic line
im = Image.new("1", (W, H), 1)
d = ImageDraw.Draw(im)
d.text((W // 2, 2400), "For my mother, who kept the light burning.", font=font("Times New Roman Italic.ttf", 12), fill=0, anchor="mm")
speckle(im)
pages.append(im)
# 3-4: body text
im, d, _ = body_page(BODY[:3], 3, header="THE KEEPER'S LOG"); speckle(im); pages.append(im)
im, d, y = body_page(BODY[3:5], 4, header="THE KEEPER'S LOG")
# halftone line drawing (ordered dither) of a lighthouse = a bilevel illustration
art = Image.new("L", (2400, 2000), 255)
ad = ImageDraw.Draw(art)
for r in range(1000, 0, -40):
    ad.ellipse((1200 - r, 1000 - r, 1200 + r, 1000 + r), fill=int(255 * r / 1000))
ad.polygon([(1050, 1900), (1350, 1900), (1290, 500), (1110, 500)], fill=20)
ad.rectangle((1080, 380, 1320, 500), fill=230)
art = art.convert("1")  # Floyd-Steinberg dither, like a scanned halftone plate
im.paste(art, ((W - 2400) // 2, y + 150))
cap = font("Times New Roman Italic.ttf", 9)
d.text((W // 2, y + 2300), "Fig. 1. The Skerry Light, engraving after a photograph of 1889.", font=cap, fill=0, anchor="mm")
speckle(im); pages.append(im)
# 5: body text with small-print footnote block (7 pt)
im, d, y = body_page(BODY[5:], 5, header="THE KEEPER'S LOG")
d.line((750, 5500, 2400, 5500), fill=0, width=6)
nf = font("Times New Roman.ttf", 7)
note = ("* The sea chest and all eleven volumes of the log were donated to the National Library of Scotland in 1977, "
        "where they remain available to readers by appointment.")
yy = 5560
for line in textwrap.wrap(note, 120):
    d.text((750, yy), line, font=nf, fill=0); yy += int(7 * 1.3 * DPI / 72)
speckle(im); pages.append(im)
# 6: dense index in 6 pt, two columns
im = Image.new("1", (W, H), 1)
d = ImageDraw.Draw(im)
d.text((W // 2, 800), "INDEX", font=font("Times New Roman Bold.ttf", 12), fill=0, anchor="mm")
f = font("Times New Roman.ttf", 6)
words = ["barometer", "birds", "chest", "driftwood", "Ellen, Port", "fog", "harbour master", "ice", "lamp oil",
         "lantern glass", "log", "Margaret (schooner)", "rescue", "rations", "Skerry Light", "storms", "supply boat",
         "tide tables", "automation", "newspapers", "candles", "keeper", "daughter", "winter of 1887"]
y0 = 1100
for i, w in enumerate(sorted(words * 3)):
    col, row = divmod(i, 36)
    d.text((750 + col * 2400, y0 + row * 120), f"{w}, {random.randint(3, 220)}, {random.randint(3, 220)}", font=f, fill=0)
page_number(d, 6)
speckle(im); pages.append(im)

# 7: chapter-end page: a few lines only
im, d, y = body_page(["The keeper's last entry, dated the ninth of May 1931, reads in full: "
                      "Light extinguished at dawn. Wind light, south-westerly. No ships."], 7,
                     header="THE KEEPER'S LOG")
d.text((W // 2, y + 300), "*  *  *", font=font("Times New Roman.ttf", 12), fill=0, anchor="mm")
speckle(im); pages.append(im)

for i, p in enumerate(pages, 1):
    p.save(OUT / f"page{i}.png", dpi=(DPI, DPI))
print(len(pages), "pages", W, H)
