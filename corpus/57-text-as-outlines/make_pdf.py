"""Generate the 57-text-as-outlines corpus PDFs (toolsvenv: reportlab + fonttools).

Theme: every glyph is a filled vector outline (no fonts, no images, no text
layer) as written by `gs -dNoOutputFonts`, Illustrator/InDesign "Create
Outlines" print-shop proofs, or "Flatten text to outlines" PDF exporters.
The page looks like an ordinary typeset article.

  outlined.pdf        (case PDF) 3-page article, all text outlined, Word-like
                      spacing (6 pt after paragraphs); page 2 has a vector bar
                      chart with outlined labels and an outlined caption.
  outlined-spaced.pdf the same with 14 pt paragraph spacing (each paragraph a
                      separate drawing cluster).
  outlined-mixed.pdf  pages 1 and 3 native text; page 2 (the chart page) is an
                      outlined insert from a design tool.

Each glyph is its own filled path, positioned with a cm matrix, like
Ghostscript's -dNoOutputFonts output.
"""
from __future__ import annotations

import json
from pathlib import Path

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont as RLFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = {
    "serif": "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "serif-bold": "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "sans": "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "sans-bold": "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
}

TITLE = "Granaries and Market Towns in Late Medieval Bohemia"
AUTHOR = "Helen M. Carver, Department of History, University of Leeds"
PAGES = [
    [
        ("h", "Abstract"),
        ("p", "This article examines how small market towns in southern Bohemia stored grain between 1380 and 1460. "
              "Using tithe registers, town books and the surviving fabric of three granaries, it argues that storage "
              "was organised by guilds of millers rather than by the lords who owned the land."),
        ("h", "1. Introduction"),
        ("p", "Historians of the medieval economy have long treated the granary as a symbol of lordship. The great "
              "barns of monastic estates dominate the literature, and the humbler storehouses of towns are rarely "
              "mentioned. Yet town councils in the region kept careful records of every cart that passed their gates."),
        ("p", "These records show that grain moved in small quantities and at short notice. A baker might buy two "
              "measures on Monday and return for three more on Thursday. Such a rhythm required storage close to the "
              "market square, protected from damp and from the rats that followed every harvest."),
        ("p", "The present study draws on the registers of three towns whose archives survived the fires of the "
              "fifteenth century. Each register lists the owner, the quantity and the place where the grain was kept, "
              "which allows the storage network to be reconstructed street by street."),
    ],
    [
        ("h", "2. The evidence of the registers"),
        ("p", "The registers record more than four thousand deliveries over eighty years. Most of them were small, "
              "and almost all were made in the weeks after the harvest. The figure below summarises the deliveries "
              "recorded in each decade for the three towns together."),
        ("fig", None),
        ("cap", "Figure 1. Grain deliveries recorded in the town registers, by decade (1380 to 1459)."),
        ("p", "The fall in the 1420s reflects the disorder of the Hussite wars, when several registers were not kept "
              "at all. The recovery after 1440 was rapid, and by the end of the period the number of deliveries had "
              "returned to the level of the 1390s."),
        ("p", "Millers appear in the registers far more often than lords or their stewards. In one town they account "
              "for nearly two thirds of all entries, and they are frequently named as the keepers of the granaries "
              "themselves."),
    ],
    [
        ("h", "3. Conclusion"),
        ("p", "The granaries of these market towns were not instruments of lordship. They were practical buildings, "
              "owned and managed by the people who handled grain every day. Their history deserves a place beside "
              "the better known story of the great estate barns."),
        ("p", "Further work in the archives of neighbouring towns may show whether the pattern described here was "
              "typical of the region or peculiar to these three communities."),
        ("h", "References"),
        ("p", "Klassen, J. (1978) The Nobility and the Making of the Hussite Revolution. New York: Columbia University Press."),
        ("p", "Graus, F. (1957) Dejiny venkovskeho lidu v Cechach v dobe predhusitske. Prague: Academia."),
    ],
]
CHART = [("1380s", 610), ("1390s", 720), ("1400s", 655), ("1410s", 540), ("1420s", 210),
         ("1430s", 330), ("1440s", 590), ("1450s", 700)]


class RLPen(BasePen):
    """fontTools pen drawing into a reportlab path, scaled to points."""

    def __init__(self, glyphset, path):
        super().__init__(glyphset)
        self.path = path

    def _moveTo(self, p):
        self.path.moveTo(*p)

    def _lineTo(self, p):
        self.path.lineTo(*p)

    def _curveToOne(self, p1, p2, p3):
        self.path.curveTo(*p1, *p2, *p3)

    def _closePath(self):
        self.path.close()


class Face:
    def __init__(self, key):
        self.font = TTFont(FONTS[key])
        self.glyphs = self.font.getGlyphSet()
        self.cmap = self.font.getBestCmap()
        self.upm = self.font["head"].unitsPerEm
        self.hmtx = self.font["hmtx"]
        self.rl = f"F-{key}"
        pdfmetrics.registerFont(RLFont(self.rl, FONTS[key]))

    def width(self, text, size):
        return sum(self.hmtx[self.cmap.get(ord(ch), ".notdef")][0] for ch in text) * size / self.upm


class Writer:
    def __init__(self, c, outline):
        self.c = c
        self.outline = outline
        self.faces = {k: Face(k) for k in FONTS}

    def text(self, x, y, s, key, size):
        face = self.faces[key]
        if not self.outline:
            self.c.setFont(face.rl, size)
            self.c.drawString(x, y, s)
            return
        scale = size / face.upm
        for ch in s:
            name = face.cmap.get(ord(ch), ".notdef")
            if not ch.isspace():
                self.c.saveState()
                # One filled path per glyph, placed by a cm matrix.
                self.c.transform(scale, 0, 0, scale, x, y)
                path = self.c.beginPath()
                face.glyphs[name].draw(RLPen(face.glyphs, path))
                self.c.drawPath(path, fill=1, stroke=0, fillMode=1)
                self.c.restoreState()
            x += face.hmtx[name][0] * scale

    def wrap(self, s, key, size, width):
        face, lines, line = self.faces[key], [], ""
        for word in s.split():
            trial = f"{line} {word}".strip()
            if face.width(trial, size) > width and line:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + [line]


def chart(w: Writer, x, y_top, width, height, outline):
    c = w.c
    base = y_top - height + 24
    c.setStrokeColorRGB(0, 0, 0)
    c.setLineWidth(.8)
    c.line(x + 30, base, x + width, base)
    c.line(x + 30, base, x + 30, y_top - 6)
    top = 800
    for tick in (0, 200, 400, 600, 800):
        ty = base + (height - 34) * tick / top
        c.line(x + 26, ty, x + 30, ty)
        w.text(x + 24 - w.faces["sans"].width(str(tick), 7.5), ty - 2.5, str(tick), "sans", 7.5)
    slot = (width - 40) / len(CHART)
    for n, (label, value) in enumerate(CHART):
        bx = x + 38 + n * slot
        bh = (height - 34) * value / top
        c.setFillColorRGB(.35, .45, .6)
        c.rect(bx, base, slot - 12, bh, fill=1, stroke=0)
        c.setFillColorRGB(0, 0, 0)
        lw = w.faces["sans"].width(label, 7.5)
        w.text(bx + (slot - 12 - lw) / 2, base - 11, label, "sans", 7.5)


def build(path: Path, *, after: float, outline_pages: set[int]):
    c = canvas.Canvas(str(path), pagesize=letter, pageCompression=1)
    c.setTitle("")
    c.setCreator("Adobe InDesign 18.5 (Windows)")
    c.setProducer("GPL Ghostscript 10.02.1")
    W, H = letter
    left, right, body, lead = 72, W - 72, 10.5, 13.5
    for n, page in enumerate(PAGES):
        w = Writer(c, n in outline_pages)
        y = H - 80
        if n == 0:
            for line in w.wrap(TITLE, "serif-bold", 18, right - left):
                w.text(left, y, line, "serif-bold", 18)
                y -= 22
            y -= 4
            w.text(left, y, AUTHOR, "serif", 11)
            y -= 30
        for kind, text in page:
            if kind == "h":
                y -= 4
                w.text(left, y, text, "serif-bold", 12)
                y -= 12 + after
            elif kind == "fig":
                chart(w, left + 40, y, right - left - 80, 190, n in outline_pages)
                y -= 196
            else:
                key, size = ("serif", 9.5) if kind == "cap" else ("serif", body)
                x0 = left + (20 if kind == "cap" else 0)
                for line in w.wrap(text, key, size, right - left - 2 * (x0 - left)):
                    w.text(x0, y, line, key, size)
                    y -= lead
                y -= after
        num = str(n + 1)
        w.text((W - w.faces["serif"].width(num, 9)) / 2, 40, num, "serif", 9)
        c.showPage()
    c.save()
    _strip_fonts(path, outline_pages)


def _strip_fonts(path: Path, outline_pages: set[int]):
    """Outlined pages carry no font resources and no text operators at all."""
    import re

    import pikepdf

    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for n, page in enumerate(pdf.pages):
            if n not in outline_pages:
                continue
            data = page.Contents.read_bytes()
            data = data.replace(b"BT /F1 12 Tf 14.4 TL ET", b"")
            data = re.sub(rb"cm\nn ", b"cm\n", data)
            assert b"BT" not in data and b"Tj" not in data
            page.Contents = pdf.make_stream(data)
            page.Resources = pikepdf.Dictionary(ProcSet=pikepdf.Array([pikepdf.Name.PDF]))
        pdf.save(path, compress_streams=True)


def main():
    build(HERE / "outlined.pdf", after=6, outline_pages={0, 1, 2})
    build(HERE / "outlined-spaced.pdf", after=14, outline_pages={0, 1, 2})
    build(HERE / "outlined-mixed.pdf", after=6, outline_pages={1})
    paragraphs = [[t for k, t in page if k in ("p", "cap", "h")] for page in PAGES]
    paragraphs[0].insert(0, TITLE)
    (HERE / "source-paragraphs.json").write_text(json.dumps(paragraphs, indent=1), "utf-8")


if __name__ == "__main__":
    main()
