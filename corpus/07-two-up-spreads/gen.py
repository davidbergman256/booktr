import os
"""Generate two-up book spread PDFs (landscape, two A5 book pages per PDF page).

Modes:
  native   - vector text spreads, gutter shadow as an axial shading (flipbook / 2-up export)
  rastershadow - vector text spreads, gutter shadow as a semi-transparent raster strip
  scan     - image-only scanned spreads (JPEG with gutter shadow), no text layer
  scanocr  - scanned spreads plus invisible OCR text layer (render mode 3)

Writes PDF and a sidecar truth JSON with the book lines/paragraphs in reading order.
"""
import io
import json
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

mode, out = sys.argv[1], sys.argv[2]
FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"
FONTB = "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"
pdfmetrics.registerFont(TTFont("TNR", FONT))
pdfmetrics.registerFont(TTFont("TNRB", FONTB))

PW, PH = 420.0, 595.0          # one A5 book page
SW, SH = 2 * PW, PH            # spread
ML, MR, MT, MB = 52.0, 48.0, 70.0, 62.0
SIZE, LEAD = 11.0, 14.2
COLW = PW - ML - MR

rng = random.Random(7)
subjects = ["The keeper", "Old Marta", "The boy from the harbour", "Her brother Tomas", "The ferryman",
            "A stranger in a grey coat", "The schoolmistress", "The lighthouse inspector", "Little Ada",
            "The fisherman's widow", "The priest of Saint Brendan", "Captain Ormsby"]
verbs = ["climbed the narrow stair towards", "spoke quietly about", "had never forgotten", "walked slowly along",
         "kept a careful record of", "listened for news from", "dreamed every winter of", "refused to talk about",
         "painted a small picture of", "argued all evening over"]
objects = ["the lamp room above the rocks", "the wreck of the Margaret Ellen", "the long winter of the storms",
           "the gulls nesting on the cliff", "the letters that never arrived", "the old chapel bell",
           "the copper kettle on the stove", "the tide tables pinned by the door", "the road to Kilmore",
           "the mainland lights across the bay", "the brass telescope", "the ledger of passing ships"]
tails = ["before the fog came in.", "while the kettle sang.", "as the wind turned to the north.",
         "and nobody answered.", "long after midnight.", "with a patience that surprised everyone.",
         "though the sea was rising.", "until the last boat had gone.", "in the grey hour before dawn."]


def sentence():
    return f"{rng.choice(subjects)} {rng.choice(verbs)} {rng.choice(objects)} {rng.choice(tails)}"


paragraphs = []
for n in range(30):
    count = rng.randint(2, 5)
    text = " ".join(sentence() for _ in range(count))
    if n == 5:
        text += " On the lintel someone had carved the Greek word λόγος and the date 1873."
    paragraphs.append(text)


def wrap(text, width, indent):
    words, lines, cur = text.split(), [], ""
    first = True
    for w in words:
        trial = (cur + " " + w).strip()
        avail = width - (indent if first else 0)
        if pdfmetrics.stringWidth(trial, "TNR", SIZE) <= avail or not cur:
            cur = trial
        else:
            lines.append((cur, first))
            first, cur = False, w
    lines.append((cur, first))
    return lines


# Lay paragraphs out on book pages (each holds N lines). Book page 1 = epigraph, page 2 = chapter opening.
lines_per_page = int((PH - MT - MB) // LEAD)
book_pages = []  # each: list of (kind, text, para_index, first_line)
book_pages.append([("epigraph", "For those who kept the lights burning.", -1, True),
                   ("epigraph", "And for Eliska, who read every page.", -1, True)])
page = [("chapter", "CHAPTER ONE", -1, True), ("title", "The Lamp at Hollow Point", -1, True)]
capacity = lines_per_page - 6
illustration_page = None
for pi, ptext in enumerate(paragraphs):
    if pi == 14 and illustration_page is None:
        # Reserve space for a plate on the current page.
        if capacity < 14:
            book_pages.append(page)
            page, capacity = [], lines_per_page
        if True:
            page.append(("plate", "", -1, True))
            capacity -= 12
            illustration_page = len(book_pages)
            page.append(("caption", "Figure 1. The lamp room at Hollow Point, 1891.", -2, True))
            capacity -= 2
    for line, first in wrap(ptext, COLW, 16):
        if capacity <= 0:
            book_pages.append(page)
            page, capacity = [], lines_per_page
        page.append(("body", line, pi, first))
        capacity -= 1
book_pages.append(page)
if len(book_pages) % 2:
    book_pages.append([])

FIRST_FOLIO = 6
spreads = [(book_pages[i], book_pages[i + 1]) for i in range(0, len(book_pages), 2)]


def layout(bp, folio):
    """Return list of draw items (kind, x, baseline_y_from_top, text, font, size) for one book page at x=0."""
    items = []
    y = MT
    if bp and bp[0][0] == "chapter":
        y = MT + 70
    for kind, text, pi, first in bp:
        if kind == "epigraph":
            y += 120 if y == MT else 0
            w = pdfmetrics.stringWidth(text, "TNR", SIZE)
            items.append(("text", (PW - w) / 2, y, text, "TNR", SIZE))
            y += LEAD * 1.6
        elif kind == "chapter":
            w = pdfmetrics.stringWidth(text, "TNRB", 13)
            items.append(("text", (PW - w) / 2, y, text, "TNRB", 13))
            y += 26
        elif kind == "title":
            w = pdfmetrics.stringWidth(text, "TNRB", 18)
            items.append(("text", (PW - w) / 2, y, text, "TNRB", 18))
            y += 40
        elif kind == "plate":
            items.append(("plate", ML + 40, y, "", "", 0))
            y += 12 * LEAD
        elif kind == "caption":
            w = pdfmetrics.stringWidth(text, "TNR", 9.5)
            items.append(("text", (PW - w) / 2, y + 2, text, "TNR", 9.5))
            y += 2 * LEAD
        else:
            items.append(("text", ML + (16 if first else 0), y, text, "TNR", SIZE))
            y += LEAD
    is_left = folio % 2 == 0
    if bp and not (bp[0][0] in ("chapter", "epigraph")):
        head = "THE KEEPER OF HOLLOW POINT" if is_left else "THE LAMP AT HOLLOW POINT"
        w = pdfmetrics.stringWidth(head, "TNR", 8.5)
        items.append(("text", (PW - w) / 2, 38, head, "TNR", 8.5))
    if bp:
        f = str(folio)
        import os
        fs = float(os.environ.get("FOLIO_SIZE", "10"))
        w = pdfmetrics.stringWidth(f, "TNR", fs)
        fx = ML - 10 if is_left else PW - MR - w + 10
        items.append(("text", fx, PH - 26, f, "TNR", fs))
    return items


def plate_image():
    img = Image.new("RGB", (600, 340), (236, 228, 210))
    d = ImageDraw.Draw(img)
    d.polygon([(260, 330), (340, 330), (320, 90), (280, 90)], fill=(220, 220, 215), outline=(40, 40, 40))
    d.rectangle([272, 55, 328, 90], fill=(250, 210, 90), outline=(40, 40, 40))
    d.polygon([(265, 55), (335, 55), (300, 25)], fill=(120, 30, 30))
    for k in range(6):
        d.line([(300, 70), (600 if k < 3 else 0, 40 + k * 18)], fill=(250, 230, 150), width=2)
    d.rectangle([0, 300, 600, 340], fill=(60, 90, 120))
    return img


PLATE = plate_image()
PLATE_W, PLATE_H = COLW - 80, 12 * LEAD - 10

truth = {"paragraphs": paragraphs, "illustration_book_page": illustration_page, "spreads": len(spreads),
         "lines": [t for bp in book_pages for k, t, pi, f in bp if k == "body"],
         "headings": ["CHAPTER ONE", "The Lamp at Hollow Point"],
         "epigraph": ["For those who kept the lights burning.", "And for Eliska, who read every page."],
         "caption": "Figure 1. The lamp room at Hollow Point, 1891."}


def render_spread_raster(left_items, right_items, dpi=200, seed=0):
    s = dpi / 72.0
    img = Image.new("L", (int(SW * s), int(SH * s)), 238)
    d = ImageDraw.Draw(img)
    fonts = {}
    plate_boxes = []
    for off, items in ((0, left_items), (PW, right_items)):
        for kind, x, y, text, font, size in items:
            if kind == "plate":
                plate_boxes.append((off + x, y, PLATE_W, PLATE_H))
                continue
            key = (font, size)
            if key not in fonts:
                fonts[key] = ImageFont.truetype(FONTB if font == "TNRB" else FONT, int(round(size * s)))
            asc = fonts[key].getmetrics()[0]
            d.text(((off + x) * s, y * s - asc), text, fill=28, font=fonts[key])
    rgb = Image.merge("RGB", (img, img, img))
    for (x, y, w, h) in plate_boxes:
        p = PLATE.resize((int(w * s), int(h * s)))
        rgb.paste(p, (int(x * s), int((y - LEAD + 4) * s)))
    # gutter shadow + page edge darkening + paper tint
    shade = Image.new("L", rgb.size, 0)
    sd = ImageDraw.Draw(shade)
    cx = rgb.size[0] // 2
    for dx in range(int(60 * s)):
        v = int(150 * (1 - dx / (60 * s)) ** 2)
        sd.line([(cx - dx, 0), (cx - dx, rgb.size[1])], fill=v)
        sd.line([(cx + dx, 0), (cx + dx, rgb.size[1])], fill=v)
    for dx in range(int(12 * s)):
        v = int(90 * (1 - dx / (12 * s)))
        sd.line([(dx, 0), (dx, rgb.size[1])], fill=v)
        sd.line([(rgb.size[0] - 1 - dx, 0), (rgb.size[0] - 1 - dx, rgb.size[1])], fill=v)
    dark = Image.new("RGB", rgb.size, (20, 18, 15))
    rgb = Image.composite(dark, rgb, shade)
    tint = Image.new("RGB", rgb.size, (255, 246, 225))
    rgb = Image.blend(rgb, Image.eval(rgb, lambda v: v).convert("RGB"), 0)
    r, g, b = rgb.split()
    rgb = Image.merge("RGB", (r, g.point(lambda v: int(v * .975)), b.point(lambda v: int(v * .92))))
    rgb = rgb.rotate(0.35 * (1 if seed % 2 else -1), resample=Image.BICUBIC, fillcolor=(40, 38, 35))
    rgb = rgb.filter(ImageFilter.GaussianBlur(0.5))
    buf = io.BytesIO()
    rgb.save(buf, "JPEG", quality=72)
    buf.seek(0)
    return buf


c = canvas.Canvas(out, pagesize=(SW, SH))
c.setTitle("The Keeper of Hollow Point (scanned spreads)" if mode.startswith("scan") else "The Keeper of Hollow Point")
c.setCreator("Epson Scan 2" if mode.startswith("scan") else "FlipBuilder PDF Export")
c.setProducer("Epson Scan 2 / PDF" if mode.startswith("scan") else "Microsoft: Print To PDF")
plate_reader = None
for si, (lp, rp) in enumerate(spreads):
    lf, rf = FIRST_FOLIO + 2 * si, FIRST_FOLIO + 2 * si + 1
    li, ri = layout(lp, lf), layout(rp, rf)
    if mode.startswith("scan"):
        buf = render_spread_raster(li, ri, seed=si)
        c.drawImage(ImageReader(buf), 0, 0, SW, SH)
        if mode == "scanocr":
            for off, items in ((0, li), (PW, ri)):
                for kind, x, y, text, font, size in items:
                    if kind != "text":
                        continue
                    t = c.beginText()
                    t.setTextRenderMode(3)
                    t.setFont(font, size)
                    t.setTextOrigin(off + x, SH - y)
                    t.textOut(text)
                    c.drawText(t)
    else:
        c.setFillColorRGB(1, 0.985, 0.955)
        c.rect(0, 0, SW, SH, stroke=0, fill=1)
        if mode == "native":
            c.saveState()
            p = c.beginPath()
            p.rect(PW - 34, 0, 68, SH)
            c.clipPath(p, stroke=0, fill=0)
            from reportlab.lib.colors import Color
            c.linearGradient(PW - 34, 0, PW + 34, 0,
                             (Color(1, .985, .955), Color(.55, .53, .5), Color(1, .985, .955)),
                             positions=(0, .5, 1), extend=False)
            c.restoreState()
        else:
            strip = Image.new("RGBA", (136, 8), (0, 0, 0, 0))
            for x in range(136):
                a = int(140 * (1 - abs(x - 67.5) / 68) ** 2)
                for y in range(8):
                    strip.putpixel((x, y), (40, 36, 30, a))
            c.drawImage(ImageReader(strip), PW - 34, 0, 68, SH, mask="auto")
        for off, items in ((0, li), (PW, ri)):
            for kind, x, y, text, font, size in items:
                if kind == "plate":
                    if plate_reader is None:
                        b = io.BytesIO(); PLATE.save(b, "JPEG", quality=90); b.seek(0)
                        plate_reader = ImageReader(b)
                    c.drawImage(plate_reader, off + x, SH - (y - LEAD + 4) - PLATE_H, PLATE_W, PLATE_H)
                    continue
                c.setFillColorRGB(.08, .08, .08)
                c.setFont(font, size)
                c.drawString(off + x, SH - y, text)
    c.showPage()
c.save()
json.dump(truth, open(out.rsplit(".", 1)[0] + ".truth.json", "w"), ensure_ascii=False, indent=1)
print(out, len(spreads), "spreads", len(book_pages), "book pages; plate on book page", illustration_page)
