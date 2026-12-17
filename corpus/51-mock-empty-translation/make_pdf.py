"""Generate 51-mock-empty-translation variants (run with the tools venv).

Clean, native-text control documents as Microsoft Word "Save as PDF" makes
them (A4, embedded Carlito = Calibri metrics with ToUnicode, page-number
footers, Producer "Microsoft(R) Word for Microsoft 365").  Nothing about the
PDF is hard; the niche is the MODEL: the harness runs with --mock empty, i.e.
every [TRANSLATE] answer maps each ID to "" (as a real model does when a
content filter, a refusal or an exhausted reasoning budget leaves no text).

var_a: 3-page how-to essay (title, 3 headings, 13 paragraphs, a numeric
       table row, a footnote, one small raster illustration).
var_b: one-page letter (fits the whole-book single-request path).
var_c: 12-page booklet, 6 chapters x 9 paragraphs (several translation
       chunks running concurrently -> bounded retries / clean stop).
Each variant writes <name>.pdf and <name>.json (truth: text units in order).
"""
from __future__ import annotations

import io
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
F = "/usr/share/fonts/truetype/crosextra"
pdfmetrics.registerFont(TTFont("Calibri", f"{F}/Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Calibri-Bold", f"{F}/Carlito-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Calibri-Light", f"{F}/Carlito-Italic.ttf"))

W, H = A4
M = 72  # 2.54 cm Word margins

SENTENCES = [
    "The first thing to understand is that every garden keeps a quiet record of the seasons that shaped it.",
    "Most gardeners never think about where their seeds come from until a favourite variety disappears from the catalogue.",
    "When that happens, the only reliable source is often a neighbour who kept a jar of dried pods on a kitchen shelf.",
    "Saving your own seed is not difficult, but it does reward patience and a little careful observation.",
    "Choose the healthiest plants in the row and mark them with a ribbon early in the summer so nobody pulls them by mistake.",
    "Let the fruit ripen well past the point at which you would normally pick it for the table.",
    "Beans and peas should rattle in their pods, and tomatoes should be soft enough to split under gentle pressure.",
    "Spread the seed on a plate in a dry room away from direct sunlight and turn it every day for about a week.",
    "Write the name, the date and the bed where it grew on the envelope before you forget which plate was which.",
    "Store the envelopes in a sealed tin in the coolest corner of the house, where the temperature hardly changes all year.",
    "In spring, test a few seeds on a damp paper towel to see how many of them still sprout before you sow the rest.",
    "If fewer than half germinate, sow more thickly than usual and plan to save a fresh batch at the end of the season.",
    "Over the years you will find that your saved seed adapts to your soil, your weather and your own habits as a gardener.",
    "That is the real reward: a variety that belongs to your garden and to nobody else in quite the same way.",
]


def para(rng, n=3):
    return " ".join(rng.sample(SENTENCES, n))


def illustration() -> ImageReader:
    img = Image.new("RGB", (360, 220), (250, 247, 238))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 150, 340, 200], fill=(120, 84, 50))
    for x in range(50, 330, 40):
        d.line([x, 150, x, 70], fill=(40, 120, 40), width=5)
        d.ellipse([x - 16, 50, x + 16, 82], fill=(70, 160, 60))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    buf.seek(0)
    return ImageReader(buf)


class Writer:
    def __init__(self, path, title):
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle(title)
        self.c.setAuthor("Helen Marsh")
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.c.setProducer("Microsoft\u00ae Word for Microsoft 365")
        self.page = 1
        self.y = H - M
        self.units: list[str] = []

    def footer(self):
        self.c.setFont("Calibri", 10)
        self.c.drawCentredString(W / 2, 40, str(self.page))

    def newpage(self):
        self.footer()
        self.c.showPage()
        self.page += 1
        self.y = H - M

    def need(self, h):
        if self.y - h < M:
            self.newpage()

    def lines(self, text, font, size, width):
        words, out, cur = text.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if pdfmetrics.stringWidth(t, font, size) > width and cur:
                out.append(cur)
                cur = w
            else:
                cur = t
        if cur:
            out.append(cur)
        return out

    def title(self, text):
        self.c.setFont("Calibri-Light", 26)
        self.c.drawString(M, self.y - 26, text)
        self.y -= 50
        self.units.append(text)

    def heading(self, text):
        self.need(60)
        self.y -= 10
        self.c.setFont("Calibri-Bold", 16)
        self.c.setFillColorRGB(0.18, 0.33, 0.59)
        self.c.drawString(M, self.y - 16, text)
        self.c.setFillColorRGB(0, 0, 0)
        self.y -= 30
        self.units.append(text)

    def para(self, text, indent=0, sup=None):
        size, lead = 11, 14.5
        ls = self.lines(text, "Calibri", size, W - 2 * M - indent - 10)
        for i, ln in enumerate(ls):
            self.need(lead)
            self.c.setFont("Calibri", size)
            self.c.drawString(M + indent, self.y - size, ln)
            if sup and i == len(ls) - 1:  # Word footnote reference: raised 7pt digit
                self.c.setFont("Calibri", 7)
                self.c.drawString(M + indent + pdfmetrics.stringWidth(ln, "Calibri", size) + 0.5,
                                  self.y - size + 4.5, sup)
            self.y -= lead
        self.y -= 8
        self.units.append(text)

    def table_row(self, cells):
        self.need(18)
        self.c.setFont("Calibri", 11)
        x = M
        for cell in cells:
            self.c.drawString(x, self.y - 11, cell)
            x += 110
        self.y -= 18

    def image(self, img):
        self.need(170)
        self.c.drawImage(img, M + 60, self.y - 160, 260, 160)
        self.y -= 175

    def footnote(self, mark, text):
        self.c.setLineWidth(0.5)
        self.c.line(M, 90, M + 140, 90)
        self.c.setFont("Calibri", 9)
        self.c.drawString(M, 78, f"{mark} {text}")
        self.units.append(text)

    def save(self):
        self.footer()
        self.c.save()


def var_a():
    rng = random.Random(51)
    w = Writer(HERE / "var_a.pdf", "Saving Seeds at Home")
    w.title("Saving Seeds at Home")
    w.para(para(rng, 3))
    w.para(para(rng, 3))
    w.heading("Choosing the Parent Plants")
    for _ in range(3):
        w.para(para(rng, 3))
    w.image(illustration())
    w.para("A row of bean plants marked for seed saving, photographed in late July.")
    w.heading("Drying and Storage")
    for _ in range(2):
        w.para(para(rng, 3))
    w.para("The table below gives rough drying times and how long the seed keeps.", sup="1")
    for row in (["Crop", "Days to dry", "Years viable"], ["Beans", "10", "3"], ["Tomatoes", "7", "4"]):
        w.table_row(row)
    w.heading("Testing Germination")
    for _ in range(3):
        w.para(para(rng, 3))
    w.footnote("1", "Seed viability figures are approximate and depend on storage conditions.")
    w.save()
    return w.units


def var_b():
    rng = random.Random(52)
    w = Writer(HERE / "var_b.pdf", "Letter to the allotment committee")
    w.para("Dear members of the allotment committee,")
    for _ in range(4):
        w.para(para(rng, 3))
    w.para("With kind regards,")
    w.para("Helen Marsh, plot 14")
    w.save()
    return w.units


def var_c():
    rng = random.Random(53)
    w = Writer(HERE / "var_c.pdf", "A Year in the Seed Garden")
    w.title("A Year in the Seed Garden")
    for i, name in enumerate(["January", "March", "May", "July", "September", "November"], 1):
        w.heading(f"Chapter {i}: {name}")
        for _ in range(9):
            w.para(para(rng, 4))
    w.save()
    return w.units


if __name__ == "__main__":
    for name, fn in (("var_a", var_a), ("var_b", var_b), ("var_c", var_c)):
        units = fn()
        (HERE / f"{name}.json").write_text(json.dumps({"units": units}, ensure_ascii=False, indent=1), "utf-8")
        print(name, len(units))
