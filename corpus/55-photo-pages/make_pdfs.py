"""Generator for 55-photo-pages: photo-plate section of a scanned local-history book.

Usage: toolsvenv/bin/python make_pdfs.py OUTDIR [variant ...]
Variants: plates-large (case PDF), plates-bleed, plates-moderate (control), mixed
(exploration only: text pages, raster blank versos with show-through and an
ornament-only page; its OCR answers differ per page, so the harness's unordered
round-robin OCR mock assigns them to the wrong pages and it is not a gate case).
Writes harbour-lights-<variant>.pdf and harbour-lights-<variant>_truth.json (OCR
mock answers for the scanned pages in page order, in the JSON layout BookTr's
OCR prompt asks for; coordinates 0..1000).

Every scanned page is one full-page 150 dpi grayscale JPEG as written by flatbed
scanner software (Producer "EPSON Scan"), A5 portrait, no text layer.
"""
from __future__ import annotations

import io
import json
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

DPI = 150
PW, PH = 419.53, 595.28  # A5 in points
W, H = round(PW / 72 * DPI), round(PH / 72 * DPI)
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_I = "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"


def paper(seed: int) -> Image.Image:
    rnd = random.Random(seed)
    img = Image.new("L", (W, H), 236)
    px = img.load()
    for _ in range(2500):  # paper grain / dust specks
        x, y = rnd.randrange(W), rnd.randrange(H)
        px[x, y] = rnd.randint(205, 225)
    d = ImageDraw.Draw(img)
    # binding shadow on the gutter side
    for i in range(18):
        d.line([(i, 0), (i, H)], fill=200 + i * 2)
    return img


def photo(w: int, h: int, seed: int, kind: str) -> Image.Image:
    """A synthetic sepia-toned harbour photograph (grayscale)."""
    rnd = random.Random(seed)
    img = Image.new("L", (w, h))
    d = ImageDraw.Draw(img)
    horizon = int(h * rnd.uniform(.38, .5))
    for y in range(h):
        if y < horizon:
            v = int(175 + 50 * y / horizon)
        else:
            v = int(120 - 50 * (y - horizon) / max(1, h - horizon))
        d.line([(0, y), (w, y)], fill=v)
    # hills on the horizon
    pts = [(0, horizon)]
    for x in range(0, w + 40, 40):
        pts.append((x, horizon - rnd.randint(5, int(h * .08))))
    pts.append((w, horizon))
    d.polygon(pts, fill=140)
    if kind in ("harbour", "boats"):
        # pier
        d.polygon([(0, int(h * .7)), (int(w * .55), horizon + 12), (int(w * .58), horizon + 18),
                   (0, int(h * .82))], fill=70)
        for n in range(rnd.randint(4, 7)):  # boats with masts
            bx = rnd.randint(int(w * .3), w - 60)
            by = rnd.randint(horizon + 20, h - 40)
            s = rnd.uniform(.6, 1.4) * w / 12
            d.polygon([(bx, by), (bx + s, by), (bx + s * .8, by + s * .3), (bx + s * .15, by + s * .3)], fill=40)
            d.line([(bx + s * .5, by), (bx + s * .5, by - s * 1.4)], fill=35, width=3)
            if kind == "boats":
                d.polygon([(bx + s * .5, by - s * 1.3), (bx + s * .5, by - s * .1), (bx + s * 1.1, by - s * .2)],
                          fill=210)
    if kind == "cottages":
        for n in range(5):
            cx = 30 + n * (w - 60) // 5
            cy = horizon + 40
            d.rectangle([cx, cy, cx + w // 7, cy + h // 6], fill=215)
            d.polygon([(cx - 8, cy), (cx + w // 14, cy - h // 10), (cx + w // 7 + 8, cy)], fill=60)
            d.rectangle([cx + w // 20, cy + h // 12, cx + w // 20 + 18, cy + h // 6], fill=50)
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    px = img.load()
    for _ in range(w * h // 6):  # film grain
        x, y = rnd.randrange(w), rnd.randrange(h)
        px[x, y] = max(0, min(255, px[x, y] + rnd.randint(-25, 25)))
    return img


def ornament(size: int) -> Image.Image:
    """A symmetric printer's fleuron (black on transparent white)."""
    img = Image.new("L", (size, size), 255)
    d = ImageDraw.Draw(img)
    c = size / 2
    for k in range(8):
        a = k * math.pi / 4
        x, y = c + math.cos(a) * size * .28, c + math.sin(a) * size * .28
        r = size * .11
        d.ellipse([x - r, y - r * .55, x + r, y + r * .55], fill=20)
    d.ellipse([c - size * .12, c - size * .12, c + size * .12, c + size * .12], fill=20)
    d.ellipse([c - size * .06, c - size * .06, c + size * .06, c + size * .06], fill=255)
    for k in range(16):
        a = k * math.pi / 8 + math.pi / 16
        d.line([(c + math.cos(a) * size * .16, c + math.sin(a) * size * .16),
                (c + math.cos(a) * size * .46, c + math.sin(a) * size * .46)], fill=40, width=2)
    return img


def wrap(draw, text, font, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=font) <= width:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def norm_box(x0, y0, x1, y1):
    return [round(x0 * 1000 / W), round(y0 * 1000 / H), round(x1 * 1000 / W), round(y1 * 1000 / H)]


class Page:
    def __init__(self, seed):
        self.img = paper(seed)
        self.draw = ImageDraw.Draw(self.img)
        self.blocks, self.figures = [], []

    def text_block(self, text, y, *, size=17, font=SERIF, indent=True, align="justify", kind="paragraph",
                   left=95, right=W - 85, record=True):
        f = ImageFont.truetype(font, size)
        lines = wrap(self.draw, text, f, right - left - (24 if indent else 0))
        top = y
        for n, line in enumerate(lines):
            if align == "center":
                x = (left + right - self.draw.textlength(line, font=f)) / 2
            else:
                x = left + (24 if indent and n == 0 else 0)
            self.draw.text((x, y), line, font=f, fill=25)
            y += size * 1.38
        if record:
            self.blocks.append({"type": kind, "text": text, "bbox": norm_box(left, top - 2, right, y)})
        return y

    def place(self, picture, x, y, *, figure=True, overlay=None):
        self.img.paste(picture, (x, y))
        if figure:
            self.figures.append({"bbox": norm_box(x, y, x + picture.width, y + picture.height)})

    def folio(self, number):
        f = ImageFont.truetype(SERIF, 14)
        t = str(number)
        self.draw.text(((W - self.draw.textlength(t, font=f)) / 2, H - 70), t, font=f, fill=40)

    def truth(self):
        return json.dumps({"blocks": self.blocks, "footnotes": [], "footnote_continuations": [],
                           "figures": self.figures, "decorative_cover": False}, ensure_ascii=False)


PARAS = [
    "The fishing fleet of Kilmore Quay was never large, but in the herring seasons before the Great War "
    "more than forty boats worked out of the little harbour, and the quay was crowded from dawn until dusk.",
    "Most of the boats were open yawls of about twenty-five feet, built on the beach by the Furlong and "
    "Walsh families. They carried a lugsail and a mizzen, and in a good breeze they could reach the "
    "Saltee grounds in under an hour.",
    "The catch was landed in baskets, salted in barrels on the quay and carted to Wexford town on "
    "Saturdays. Older residents still remember the smell of the curing sheds in September.",
    "When the motor boats arrived in the nineteen-twenties the old yawls were hauled up behind the "
    "cottages, and within a generation only the photographs reproduced in this book remained.",
    "The pier itself was rebuilt twice, first in 1878 after the great storm and again in 1935, when the "
    "Board of Works added the inner basin that the lifeboat still uses today.",
    "Each plate in this chapter is reproduced from a glass negative lent by the parish archive; the "
    "captions give the date recorded on the original sleeve.",
]


def page_plate(seed, caption, folio, *, box, kind="harbour", caption_in_photo=False, label=None):
    p = Page(seed)
    x0, y0, x1, y1 = box
    pic = photo(x1 - x0, y1 - y0, seed * 7, kind)
    p.place(pic, x0, y0)
    if caption_in_photo:
        f = ImageFont.truetype(SERIF_I, 16)
        lines = wrap(p.draw, caption, f, x1 - x0 - 60)
        y = y1 - 30 - len(lines) * 22
        top = y
        for line in lines:
            p.draw.text(((x0 + x1 - p.draw.textlength(line, font=f)) / 2, y), line, font=f, fill=250)
            y += 22
        p.blocks.append({"type": "paragraph", "text": caption, "bbox": norm_box(x0 + 30, top - 2, x1 - 30, y)})
    else:
        p.text_block(caption, y1 + 14, size=15, font=SERIF_I, indent=False, align="center",
                     left=x0 + 20, right=x1 - 20)
    if folio:
        p.folio(folio)
    return p


def page_blank(seed, show_through=None):
    p = Page(seed)
    if show_through is not None:
        # faint mirrored show-through of the facing plate (thin plate paper)
        ghost = show_through.img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        p.img = Image.blend(p.img, ghost, .06)
        p.draw = ImageDraw.Draw(p.img)
    return p


def page_ornament(seed, size=300):
    p = Page(seed)
    orn = ornament(size)
    x, y = (W - size) // 2, (H - size) // 2 - 40
    p.img.paste(orn, (x, y))
    p.figures.append({"bbox": norm_box(x + size * .03, y + size * .03, x + size * .97, y + size * .97)})
    return p


def page_text(seed, folio, paras, heading=None, tailpiece=False):
    p = Page(seed)
    y = 110
    if heading:
        y = p.text_block(heading, 180, size=26, font=SERIF_B, indent=False, align="center", kind="heading") + 40
    for para in paras:
        y = p.text_block(para, y) + 6
    if tailpiece:
        orn = ornament(90)
        x = (W - 90) // 2
        p.img.paste(orn, (x, int(y) + 30))
        p.figures.append({"bbox": norm_box(x, int(y) + 30, x + 90, int(y) + 120)})
    p.folio(folio)
    return p


CAPTIONS = [
    ("harbour", "Frontispiece. The harbour at Kilmore Quay from the pier head, about 1905."),
    ("boats", "Plate II. Herring boats drying their nets in the outer harbour, 1911."),
    ("cottages", "Plate III. Thatched cottages above the quay, photographed by Father Walsh in 1898."),
]
# Photo boxes in scan pixels (W x H = 874 x 1240).
BOXES = {
    "large": (22, 28, W - 22, 1158),   # 950 x 911 of 1000: a photo book plate, ~87% of the leaf
    "bleed": (0, 0, W, H),             # full-bleed plate, caption printed in the photograph
    "moderate": (70, 90, W - 70, 980),  # control: ~66% of the leaf
}


def build(variant: str) -> list:
    """Uniform plate sections: every scanned leaf is a plate followed by a blank verso.

    Blank versos are empty pages (no image, empty content stream): scan clean-up with
    background removal (Acrobat "Enhance Scans", FineReader MRC) leaves nothing on a
    blank leaf. Every OCR'd page therefore has the same layout, so the OCR mock's
    round-robin answers (concurrent, unordered) only permute the captions.
    """
    if variant == "mixed":  # exploration only: OCR answers differ by page (non-deterministic under the mock)
        front = page_plate(1, CAPTIONS[0][1], None, box=BOXES["moderate"])
        plate = page_plate(7, CAPTIONS[1][1], None, box=BOXES["moderate"], kind="boats")
        return [front, page_blank(2, front),
                page_text(3, 1, PARAS[:3], heading="Chapter One. The Fishing Fleet"),
                page_text(4, 2, PARAS[3:5], tailpiece=True),
                page_ornament(5), page_blank(6),
                plate, page_blank(8, plate),
                page_text(9, 5, PARAS[5:])]
    box = BOXES[{"plates-large": "large", "plates-bleed": "bleed", "plates-moderate": "moderate"}[variant]]
    pages = []
    for n, (kind, caption) in enumerate(CAPTIONS):
        pages.append(page_plate(n + 1, caption, None, box=box, kind=kind, caption_in_photo=box == BOXES["bleed"]))
        pages.append(None)  # blank verso
    return pages


def write_pdf(pages: list[Page], path: Path):
    import pikepdf

    pdf = pikepdf.new()
    for p in pages:
        if p is None:  # blank verso: an empty page
            pdf.add_blank_page(page_size=(PW, PH))
            continue
        buf = io.BytesIO()
        p.img.save(buf, "JPEG", quality=55, dpi=(DPI, DPI))
        image = pikepdf.Stream(pdf, buf.getvalue())
        image.Type, image.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        image.Width, image.Height = W, H
        image.ColorSpace, image.BitsPerComponent = pikepdf.Name.DeviceGray, 8
        image.Filter = pikepdf.Name.DCTDecode
        content = pikepdf.Stream(pdf, f"q {PW:.2f} 0 0 {PH:.2f} 0 0 cm /Im0 Do Q".encode())
        page = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, PW, PH], Contents=content,
                                  Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=image)))
        pdf.pages.append(pikepdf.Page(page))
    pdf.docinfo["/Producer"] = "EPSON Scan"
    pdf.docinfo["/Creator"] = "EPSON Scan"
    pdf.save(path)


def main():
    out = Path(sys.argv[1])
    for variant in sys.argv[2:] or ["plates-large", "plates-bleed", "plates-moderate"]:
        pages = build(variant)
        write_pdf(pages, out / f"harbour-lights-{variant}.pdf")
        (out / f"harbour-lights-{variant}_truth.json").write_text(json.dumps([p.truth() for p in pages if p is not None], ensure_ascii=False, indent=0),
                                                  "utf-8")
        print(variant, (out / f"harbour-lights-{variant}.pdf").stat().st_size)


if __name__ == "__main__":
    main()
