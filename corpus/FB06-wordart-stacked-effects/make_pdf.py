"""Generate FB06-wordart-stacked-effects variants.

A 3-page garden-club newsletter as exported from Publisher / Word "Save as
PDF": headings are WordArt, which the exporter writes as a stack of 5-8 copies
of the same text object:
  * a soft grey drop shadow (+3 pt right, -3 pt down),
  * a "glow": 4 copies in a pale colour, fill+stroke (render mode 2) with a
    thick line, at 1-4 pt offsets around the text,
  * the reflection: a vertically mirrored copy (text matrix d < 0) hanging
    below the line, faded with a constant alpha,
  * the main fill (render mode 0),
  * an outline (render mode 1) on top.
Body paragraphs are ordinary single-copy text.

var_a: big titles (34/24 pt), reflection mirrored 1:1 (d = -1).
var_b: smaller headings (15-18 pt) where 4 pt glow offsets are a large
       fraction of the em; reflection squashed to 60 % (d = -0.6).
var_c: like var_b but the exporter positions every glyph with its own Tm
       (print-driver style) and the reflection sits 6 pt below the line.

Usage: python make_pdf.py  (writes var_a.pdf var_b.pdf var_c.pdf + .json truth)
"""
from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib.pagesizes import A5
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FD = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("Body", FD + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Art", FD + "LiberationSans-Bold.ttf"))

PAGES = [
    {
        "title": "Spring Blossoms",
        "sub": "Willowbrook Garden Club Newsletter",
        "paras": [
            "Welcome back, friends! After a long and muddy winter the first crocuses have finally opened along the lane, and the club greenhouse is already crowded with seed trays waiting for warmer nights.",
            "This issue brings the planting calendar for April, a short report from our February meeting, and a few words from members who tried growing sweet peas in buckets on their balconies last summer.",
            "As always, the tool library behind the village hall is open every Saturday morning. Please return the long-handled loppers by the end of the month, because three members are waiting for them.",
        ],
    },
    {
        "title": "Planting Calendar",
        "paras": [
            "Early April is the time to sow hardy annuals straight into the ground. Marigolds, cornflowers and love-in-a-mist all germinate well once the soil no longer feels cold to the back of your hand.",
            "Potatoes can go in during the second week of the month. Set them about a hand's width deep and earth them up as soon as the green shoots appear, so that a late frost cannot reach the leaves.",
            "Tomatoes and peppers should stay indoors until the middle of May. Keep them on a bright windowsill, turn the pots every day, and resist the temptation to feed them before the first flowers show.",
        ],
    },
    {
        "title": "Members' Corner",
        "paras": [
            "Margaret from Orchard Row writes that her bucket sweet peas flowered from June until the first storms of September. Her secret was a handful of comfrey leaves pushed into the compost every fortnight.",
            "Thomas reminds everyone that the plant swap will be held on the village green on the last Sunday of April. Bring labelled cuttings, spare seedlings, or simply a cake for the refreshment table.",
        ],
        "closing": "See You in May!",
    },
]

VARIANTS = {
    "var_a": {"title_size": 34, "head_size": 24, "refl_d": -1.0, "refl_gap": 2.0, "per_glyph": False},
    "var_b": {"title_size": 18, "head_size": 15, "refl_d": -0.6, "refl_gap": 2.0, "per_glyph": False},
    "var_c": {"title_size": 18, "head_size": 15, "refl_d": -0.6, "refl_gap": 6.0, "per_glyph": True},
}

GLOW = [(-4.0, 1.0), (4.0, -1.0), (-1.5, -4.0), (1.5, 4.0)]  # glow copies, pt


def text_copy(c: canvas.Canvas, txt: str, size: float, x: float, y: float, *, mode: int = 0,
              d: float = 1.0, per_glyph: bool = False) -> None:
    t = c.beginText()
    t.setFont("Art", size)
    t.setTextRenderMode(mode)
    if not per_glyph:
        t.setTextTransform(1, 0, 0, d, x, y)
        t.textOut(txt)
    else:
        cx = x
        for ch in txt:
            t.setTextTransform(1, 0, 0, d, cx, y)
            t.textOut(ch)
            cx += pdfmetrics.stringWidth(ch, "Art", size)
    c.drawText(t)


def wordart(c: canvas.Canvas, txt: str, size: float, y: float, v: dict, width: float,
            fill=(0.13, 0.45, 0.20), glow=(1.0, 0.92, 0.55)) -> float:
    """Draw one WordArt heading centred at baseline y; return y below reflection."""
    w = pdfmetrics.stringWidth(txt, "Art", size)
    x = (width - w) / 2
    pg = v["per_glyph"]
    # 1. shadow
    c.saveState()
    c.setFillAlpha(0.45)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    text_copy(c, txt, size, x + 3, y - 3, per_glyph=pg)
    c.restoreState()
    # 2-5. glow (fill+stroke, thick pale line)
    for dx, dy in GLOW:
        c.saveState()
        c.setFillAlpha(0.6)
        c.setStrokeAlpha(0.6)
        c.setFillColorRGB(*glow)
        c.setStrokeColorRGB(*glow)
        c.setLineWidth(3)
        c.setLineJoin(1)
        text_copy(c, txt, size, x + dx, y + dy, mode=2, per_glyph=pg)
        c.restoreState()
    # 6. reflection: mirrored about the descender line, faded
    desc = size * 0.212
    ry = y - desc - v["refl_gap"] - desc * abs(v["refl_d"])
    c.saveState()
    c.setFillAlpha(0.3)
    c.setFillColorRGB(*fill)
    text_copy(c, txt, size, x, ry, d=v["refl_d"], per_glyph=pg)
    c.restoreState()
    # 7. main fill
    c.saveState()
    c.setFillColorRGB(*fill)
    text_copy(c, txt, size, x, y, per_glyph=pg)
    c.restoreState()
    # 8. outline
    c.saveState()
    c.setStrokeColorRGB(0.05, 0.25, 0.10)
    c.setLineWidth(0.6)
    text_copy(c, txt, size, x, y, mode=1, per_glyph=pg)
    c.restoreState()
    return ry - size * abs(v["refl_d"]) * 0.75 - 14


def body(c: canvas.Canvas, paras: list[str], y: float, width: float, margin: float) -> float:
    for p in paras:
        lines = simpleSplit(p, "Body", 10.5, width - 2 * margin)
        for i, line in enumerate(lines):
            c.setFont("Body", 10.5)
            c.drawString(margin + (14 if i == 0 else 0), y, line)
            y -= 14
        y -= 6
    return y


def build(name: str, v: dict) -> None:
    out = HERE / f"{name}.pdf"
    width, height = A5
    margin = 46
    c = canvas.Canvas(str(out), pagesize=A5, pageCompression=1)
    c.setTitle("Willowbrook Garden Club Newsletter")
    c.setAuthor("Willowbrook Garden Club")
    c.setCreator("Microsoft\u00ae Publisher 2016")
    c.setProducer("Microsoft\u00ae Publisher 2016")
    units: list[str] = []
    for n, page in enumerate(PAGES):
        y = height - 70
        size = v["title_size"] if n == 0 else v["head_size"]
        y = wordart(c, page["title"], size, y, v, width)
        units.append(page["title"])
        if page.get("sub"):
            c.setFont("Body", 12)
            c.setFillColorRGB(0.2, 0.2, 0.2)
            sw = pdfmetrics.stringWidth(page["sub"], "Body", 12)
            c.drawString((width - sw) / 2, y, page["sub"])
            units.append(page["sub"])
            y -= 26
        c.setFillColorRGB(0, 0, 0)
        y = body(c, page["paras"], y, width, margin)
        units.extend(page["paras"])
        if page.get("closing"):
            y -= 18
            wordart(c, page["closing"], v["head_size"], y, v, width,
                    fill=(0.55, 0.15, 0.45), glow=(0.85, 0.95, 1.0))
            units.append(page["closing"])
        c.setFont("Body", 9)
        c.setFillColorRGB(0, 0, 0)
        c.drawCentredString(width / 2, 28, str(n + 1))
        c.showPage()
    c.save()
    (HERE / f"{name}.json").write_text(json.dumps({"units": units, "variant": v}, indent=1), "utf-8")


if __name__ == "__main__":
    for name, v in VARIANTS.items():
        build(name, v)
        print(name)
