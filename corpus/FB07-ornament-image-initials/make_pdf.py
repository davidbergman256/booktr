"""Generate FB07 ornament-image-initials variants (synthetic, deterministic).

A small illustrated library e-book ("The Keeper of Gull Rock") laid out like a
browser print of a Project Gutenberg HTML edition: every chapter opens with a
decorated (historiated) initial -- a picture of the letter on an ornamental
ground, floated left beside the first three lines -- and the text layer starts
with the REST of the word ("he lamp ...", or nothing at all for "I" / "A").

  var_a.pdf  raster initials (PNG/JPEG pictures), tagged PDF: each initial is a
             /Figure structure element whose /Alt is the letter (Chrome / Word
             "Save as PDF" of an HTML/DOCX with alt text on the image).
  var_b.pdf  raster initials wrapped in /Span <</ActualText (T)>> BDC ... EMC
             marked content, untagged (LaTeX lettrine + accsupp, Prince).
  var_c.pdf  vector initials (letter converted to outlines on a drawn
             ornamental ground), tagged with /Figure /Alt (InDesign anchored
             graphic exported as tagged PDF).

Every variant also has one genuine raster illustration (the lighthouse plate,
with caption) that must survive exactly once, and a truth json per variant.

Run: /home/user/harden/toolsvenv/bin/python make_pdf.py
"""
from __future__ import annotations

import io
import json
import math
from pathlib import Path

import pikepdf
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont as RLTTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
pdfmetrics.registerFont(RLTTFont("Serif", str(FONTS / "LiberationSerif-Regular.ttf")))
pdfmetrics.registerFont(RLTTFont("Serif-Bold", str(FONTS / "LiberationSerif-Bold.ttf")))
pdfmetrics.registerFont(RLTTFont("Serif-Italic", str(FONTS / "LiberationSerif-Italic.ttf")))

W, H = 612, 792
MARGIN = 72
SIZE, LEAD = 11.5, 15.5
MEASURE = W - 2 * MARGIN

TITLE = ["THE KEEPER OF GULL ROCK", "A Tale of the Northern Light", "By Margaret Ellison Hale",
         "With Illustrations by the Author"]
CHAPTERS = [
    ("CHAPTER I", "The Lamp", [
        "The lamp had been lit every evening for forty-one years, and in all that time the keeper had never once "
        "let the flame go out. He climbed the iron stair at dusk with a can of oil in one hand and a rag in the "
        "other, counting the steps aloud as his father had taught him, and he did not stop counting until the "
        "great lens turned above his head.",
        "From the gallery he could see the whole of the bay: the fishing boats drawn up on the shingle, the "
        "chapel roof with its crooked weathervane, and the long grey road that wound away inland toward the "
        "market town. Nobody ever came along that road in winter.",
        "So when a cart appeared on it one November afternoon, bumping slowly through the ruts with a single "
        "passenger wrapped in a red shawl, he put down his telescope and went to fetch his coat.",
    ]),
    ("CHAPTER II", "The Visitor", [
        "I had never seen the sea before that winter, and I confess that my first sight of it frightened me more "
        "than anything I had read about in books. It was not blue at all but the colour of slate, and it moved "
        "as if something enormous were breathing underneath it.",
        "The keeper met me at the foot of the path. He was a tall, stooped man with a beard like a hedge and "
        "eyes that seemed to be looking at something far behind me, out over the water, even while he spoke.",
        "He carried my trunk up to the cottage without a word, set it down by the fire, and only then asked "
        "whether I had eaten. I said I had not, and he cut me a slice of bread so thick that I laughed aloud.",
    ]),
    ("CHAPTER III", "The Storm", [
        "A storm came out of the north on the third night of my stay, and by midnight the whole island seemed "
        "to shake. Spray burst over the gallery rail and ran down the tower windows in sheets, and the wind "
        "made a sound in the chimney like an organ played by someone who had never learned a tune.",
        "The keeper did not sleep at all. Every hour he climbed the stair to trim the wick and wipe the salt "
        "from the glass, and every hour he came down again a little greyer in the face.",
        "Toward dawn the wind dropped as suddenly as it had risen. We stood together at the window and watched "
        "a small brig limp into the bay under a scrap of sail, her crew waving their caps at the light.",
    ]),
]
CAPTION = "The lighthouse on Gull Rock, from a sketch made in the autumn of 1887."
PLATE_CHAPTER = 1  # the plate follows the first paragraph of chapter II


# ---------------------------------------------------------------- pictures
def initial_picture(letter: str, seed: int) -> Image.Image:
    """A historiated initial: red letter on a parchment ground with vines."""
    S = 240
    img = Image.new("RGB", (S, S), (236, 224, 196))
    d = ImageDraw.Draw(img)
    d.rectangle([4, 4, S - 5, S - 5], outline=(70, 50, 30), width=6)
    d.rectangle([16, 16, S - 17, S - 17], outline=(150, 110, 40), width=3)
    # vines: spirals and leaves in the corners and along the edges
    for k in range(10):
        cx = 30 + (k * 53 + seed * 17) % (S - 60)
        cy = 30 + (k * 97 + seed * 31) % (S - 60)
        for r in range(6, 30, 6):
            d.arc([cx - r, cy - r, cx + r, cy + r], start=(k * 40) % 360, end=(k * 40 + 220) % 360,
                  fill=(40, 110, 60), width=3)
        d.ellipse([cx + 14, cy - 6, cx + 34, cy + 4], fill=(70, 140, 70))
    for x in range(24, S - 24, 22):
        d.ellipse([x, 22, x + 8, 30], fill=(180, 140, 40))
        d.ellipse([x, S - 31, x + 8, S - 23], fill=(180, 140, 40))
    font = ImageFont.truetype(str(FONTS / "LiberationSerif-Bold.ttf"), 190)
    box = d.textbbox((0, 0), letter, font=font)
    lx = (S - (box[2] - box[0])) / 2 - box[0]
    ly = (S - (box[3] - box[1])) / 2 - box[1]
    d.text((lx + 4, ly + 4), letter, font=font, fill=(90, 60, 40))
    d.text((lx, ly), letter, font=font, fill=(170, 25, 30))
    return img


def plate_picture() -> Image.Image:
    """The lighthouse plate: an engraving-like scene."""
    w, h = 600, 400
    img = Image.new("L", (w, h), 235)
    d = ImageDraw.Draw(img)
    for y in range(0, 230, 4):  # sky hatching
        d.line([(0, y), (w, y + 6)], fill=200 - y // 6, width=1)
    for y in range(260, h, 5):  # sea
        d.line([(0, y), (w, y - 3 + (y % 11))], fill=90 + (y % 40), width=2)
    d.polygon([(120, 270), (260, 200), (420, 210), (520, 275)], fill=70)  # rock
    d.polygon([(300, 210), (330, 70), (360, 70), (390, 210)], fill=225, outline=20)  # tower
    for y in range(90, 210, 22):
        d.line([(332 - (y - 90) * .05, y), (358 + (y - 90) * .05, y)], fill=30, width=6)
    d.rectangle([322, 45, 368, 72], fill=250, outline=10, width=3)
    d.polygon([(318, 45), (345, 22), (372, 45)], fill=30)
    for a in range(-30, 31, 12):
        x = 345 + 260 * math.cos(math.radians(a + 180))
        d.line([(345, 58), (x, 58 + 260 * math.sin(math.radians(a)) * .3)], fill=245, width=2)
    d.polygon([(80, 300), (150, 300), (140, 318), (90, 318)], fill=40)  # brig
    d.line([(115, 300), (115, 240)], fill=30, width=3)
    d.polygon([(117, 245), (145, 280), (117, 290)], fill=210, outline=40)
    return img.filter(ImageFilter.SMOOTH)


def encoded(img: Image.Image, fmt: str) -> ImageReader:
    buf = io.BytesIO()
    img.save(buf, fmt, **({"quality": 88} if fmt == "JPEG" else {}))
    buf.seek(0)
    return ImageReader(buf)


# ---------------------------------------------------------------- vector initial
class _RLPen(BasePen):
    def __init__(self, glyphset, path, scale, ox, oy):
        super().__init__(glyphset)
        self.p, self.s, self.ox, self.oy = path, scale, ox, oy

    def _t(self, pt):
        return self.ox + pt[0] * self.s, self.oy + pt[1] * self.s

    def _moveTo(self, pt):
        self.p.moveTo(*self._t(pt))

    def _lineTo(self, pt):
        self.p.lineTo(*self._t(pt))

    def _curveToOne(self, a, b, c):
        self.p.curveTo(*self._t(a), *self._t(b), *self._t(c))

    def _closePath(self):
        self.p.close()


_TT = TTFont(str(FONTS / "LiberationSerif-Bold.ttf"))


def draw_vector_initial(c: canvas.Canvas, letter: str, x: float, y: float, side: float, seed: int) -> None:
    c.saveState()
    c.setFillColorRGB(.925, .878, .769)
    c.setStrokeColorRGB(.27, .2, .12)
    c.setLineWidth(1.2)
    c.rect(x, y, side, side, fill=1, stroke=1)
    c.setStrokeColorRGB(.59, .43, .16)
    c.setLineWidth(.6)
    c.rect(x + 2.5, y + 2.5, side - 5, side - 5, fill=0, stroke=1)
    c.setStrokeColorRGB(.16, .43, .24)
    c.setLineWidth(.7)
    for k in range(8):  # vine curls
        cx = x + 6 + ((k * 13 + seed * 7) % int(side - 12))
        cy = y + 6 + ((k * 23 + seed * 11) % int(side - 12))
        for r in (1.5, 3, 4.5):
            p = c.beginPath()
            p.arc(cx - r, cy - r, cx + r, cy + r, startAng=k * 40, extent=220)
            c.drawPath(p, stroke=1, fill=0)
        c.setFillColorRGB(.27, .55, .27)
        c.ellipse(cx + 3, cy - 1, cx + 7, cy + 1.2, fill=1, stroke=0)
    gs = _TT.getGlyphSet()
    name = _TT.getBestCmap()[ord(letter)]
    scale = side * .78 / _TT["head"].unitsPerEm
    glyph = gs[name]
    bounds_pen = __import__("fontTools.pens.boundsPen", fromlist=["BoundsPen"]).BoundsPen(gs)
    glyph.draw(bounds_pen)
    gx0, gy0, gx1, gy1 = bounds_pen.bounds
    ox = x + (side - (gx1 - gx0) * scale) / 2 - gx0 * scale
    oy = y + (side - (gy1 - gy0) * scale) / 2 - gy0 * scale
    for dx, dy, rgb in ((.8, -.8, (.35, .24, .16)), (0, 0, (.67, .1, .12))):
        path = c.beginPath()
        glyph.draw(_RLPen(gs, path, scale, ox + dx, oy + dy))
        c.setFillColorRGB(*rgb)
        c.drawPath(path, stroke=0, fill=1, fillMode=1)
    c.restoreState()


# ---------------------------------------------------------------- layout
def wrap(words: list[str], widths: list[float], font: str = "Serif", size: float = SIZE) -> list[str]:
    lines, cur, n = [], [], 0
    for word in words:
        trial = " ".join(cur + [word])
        limit = widths[min(n, len(widths) - 1)]
        if cur and pdfmetrics.stringWidth(trial, font, size) > limit:
            lines.append(" ".join(cur))
            cur, n = [word], n + 1
        else:
            cur.append(word)
    if cur:
        lines.append(" ".join(cur))
    return lines


class Tagger:
    """Collect MCID marked content per page for a minimal structure tree."""

    def __init__(self, c: canvas.Canvas, mode: str):
        self.c, self.mode = c, mode
        self.pages: list[list[dict]] = [[]]

    def begin(self, tag: str, alt: str | None = None) -> None:
        if self.mode != "tagged":
            return
        mcid = len(self.pages[-1])
        self.pages[-1].append({"tag": tag, "alt": alt})
        self.c._code.append(f"/{tag} <</MCID {mcid}>> BDC")

    def end(self) -> None:
        if self.mode == "tagged":
            self.c._code.append("EMC")

    def artifact(self) -> None:
        if self.mode == "tagged":
            self.c._code.append("/Artifact BMC")

    def next_page(self) -> None:
        self.c.showPage()
        self.pages.append([])


def build(variant: str) -> dict:
    raster = variant in ("a", "b")
    mode = "tagged" if variant in ("a", "c") else "actualtext"
    out = HERE / f"var_{variant}.pdf"
    c = canvas.Canvas(str(out), pagesize=(W, H), pageCompression=1)
    c.setTitle("The Keeper of Gull Rock")
    c.setAuthor("Margaret Ellison Hale")
    c.setCreator("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0")
    c.setProducer("Skia/PDF m131")
    tg = Tagger(c, mode)
    units: list[str] = []
    dropcap_units: list[str] = []
    folio = [0]

    def footer() -> None:
        folio[0] += 1
        if folio[0] > 1:
            tg.artifact()
            c.setFont("Serif", 9)
            c.drawCentredString(W / 2, 40, str(folio[0]))
            c.drawString(MARGIN, H - 40, "The Keeper of Gull Rock, by Margaret Ellison Hale")
            c._code.append("EMC") if mode == "tagged" else None

    # title page
    y = H - 230
    for i, line in enumerate(TITLE):
        font, size = (("Serif-Bold", 24), ("Serif-Italic", 15), ("Serif", 13), ("Serif-Italic", 11))[i]
        tg.begin("H1" if i == 0 else "P")
        c.setFont(font, size)
        c.drawCentredString(W / 2, y, line)
        tg.end()
        units.append(line)
        y -= (60, 70, 30, 30)[i]
    footer()
    tg.next_page()

    for ci, (label, name, paras) in enumerate(CHAPTERS):
        y = H - 150
        tg.begin("H2")
        c.setFont("Serif-Bold", 16)
        c.drawCentredString(W / 2, y, label)
        y -= 26
        c.setFont("Serif-Italic", 14)
        c.drawCentredString(W / 2, y, name)
        tg.end()
        units += [label, name]
        y -= 50
        for pi, para in enumerate(paras):
            words = para.split()
            if pi == 0:
                letter = para[0]
                rest = words[0][1:]
                body_words = ([rest] if rest else []) + words[1:]
                side = 2 * LEAD + SIZE * .66
                indent = side + 6
                lines = wrap(body_words, [MEASURE - indent] * 3 + [MEASURE])
                top = y + SIZE * .66
                tg.begin("Figure", alt=letter)
                if mode == "actualtext":
                    c._code.append(f"/Span <</ActualText ({letter})>> BDC")
                if raster:
                    pic = initial_picture(letter, ci)
                    c.drawImage(encoded(pic, "PNG" if ci % 2 == 0 else "JPEG"), MARGIN, top - side, side, side)
                else:
                    draw_vector_initial(c, letter, MARGIN, top - side, side, ci)
                if mode == "actualtext":
                    c._code.append("EMC")
                tg.end()
                dropcap_units.append(para)
            else:
                indent = 0
                lines = wrap(words, [MEASURE - 18, MEASURE])
            tg.begin("P")
            for li, line in enumerate(lines):
                x = MARGIN + (indent if (pi == 0 and li < 3) else (18 if (pi and li == 0) else 0))
                c.setFont("Serif", SIZE)
                c.drawString(x, y, line)
                y -= LEAD
            tg.end()
            units.append(para)
            y -= 6
            if ci == PLATE_CHAPTER and pi == 0:
                y -= 10
                pw, ph = 330, 220
                tg.begin("Figure", alt="The lighthouse on Gull Rock")
                c.drawImage(encoded(plate_picture(), "JPEG"), (W - pw) / 2, y - ph, pw, ph)
                tg.end()
                y -= ph + 16
                tg.begin("Caption")
                c.setFont("Serif-Italic", 10)
                c.drawCentredString(W / 2, y, CAPTION)
                tg.end()
                units.append(CAPTION)
                y -= 30
        footer()
        tg.next_page()
    c.save()
    pages_marks = tg.pages
    if mode == "tagged":
        add_structure(out, pages_marks)
    else:
        with pikepdf.open(out, allow_overwriting_input=True) as pdf:
            pdf.save(out)
    truth = {"units": units, "dropcap_paragraphs": dropcap_units, "caption": CAPTION,
             "initial_letters": [p[0] for p in dropcap_units], "plates": 1, "variant": variant}
    (HERE / f"var_{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    return truth


def add_structure(path: Path, pages_marks: list[list[dict]]) -> None:
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root
        doc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document))
        tree = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=doc))
        doc.P = tree
        kids = pikepdf.Array()
        nums = pikepdf.Array()
        for index, (page, marks) in enumerate(zip(pdf.pages, pages_marks)):
            page.obj.StructParents = index
            page.obj.Tabs = pikepdf.Name.S
            parents = pikepdf.Array()
            for mcid, mark in enumerate(marks):
                elem = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name("/" + mark["tag"]),
                                          P=doc, Pg=page.obj, K=mcid)
                if mark["alt"]:
                    elem.Alt = pikepdf.String(mark["alt"])
                elem = pdf.make_indirect(elem)
                kids.append(elem)
                parents.append(elem)
            nums.append(index)
            nums.append(pdf.make_indirect(parents))
        doc.K = kids
        tree.ParentTree = pdf.make_indirect(pikepdf.Dictionary(Nums=nums))
        tree.ParentTreeNextKey = len(pdf.pages)
        root.StructTreeRoot = tree
        root.MarkInfo = pikepdf.Dictionary(Marked=True)
        root.Lang = pikepdf.String("en-US")
        root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
        pdf.save(path)


if __name__ == "__main__":
    for v in "abc":
        build(v)
        print(v, (HERE / f"var_{v}.pdf").stat().st_size)
