"""Generate a Word-style textbook chapter with vector flowcharts (25-vector-diagram-labels).

Usage: toolsvenv/bin/python make_pdf.py OUTDIR [variant]
Writes OUTDIR/<name>.pdf and OUTDIR/truth.json (body paragraphs, captions, diagram labels).
Every page has a decodable text layer; each figure is drawn with vector boxes,
diamonds, ovals and arrows, its labels are live text (Arial-metric) inside the
shapes and next to the arrows, between Times-metric prose paragraphs.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("Serif", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SerifB", FONTS + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Sans", FONTS + "LiberationSans-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SansB", FONTS + "LiberationSans-Bold.ttf"))

W, H = LETTER
LM, RM, TOP, BOTTOM = 72, 72, 72, 72
MEASURE = W - LM - RM

PARAS = [
    "Every organisation that handles customer orders eventually discovers that the hard part is not the happy path. "
    "Orders arrive incomplete, stock levels drift away from what the database believes, and payments fail at the worst "
    "possible moment. A workflow that only describes the ideal case will collapse the first time reality disagrees with it.",
    "The simplest way to reason about such a process is to draw it. A flowchart forces the designer to name every decision "
    "and to say explicitly what happens on each branch. The diagram below shows the order handling process used by a small "
    "online bookshop during its first year of trading.",
    "Notice that the diagram contains a loop. When an item is out of stock the order does not simply fail; it waits in a "
    "back-order queue and is checked again when the next delivery arrives. Loops like this one are where most real bugs hide, "
    "because nobody remembers to ask how many times the loop may run before a human should be told.",
    "A second useful picture is the data pipeline. Where the flowchart shows decisions, the pipeline shows transformations: "
    "each stage takes the output of the previous one, changes it in a well defined way, and hands it on. The labels on the "
    "arrows name the data that flows between the stages.",
    "Pipelines are easy to test one stage at a time. If the cleaned records look wrong, the fault lies in the cleaning step or "
    "in the raw export, and nowhere else. This property alone justifies drawing the pipeline before writing any code.",
    "Finally, it helps to show who is responsible for each step. The swimlane diagram assigns every activity to one of three "
    "teams. Arrows that cross a lane boundary are hand-offs, and hand-offs are where work most often gets lost or delayed.",
    "When the bookshop redrew its process this way, it found that a refund needed four hand-offs between the warehouse and the "
    "accounts team. Merging two of the steps cut the average refund time from nine days to three, without hiring anyone.",
    "The lesson of this chapter is modest but durable. Draw the process, name every decision, label every hand-off, and only "
    "then automate it. The drawing is cheap, and it is far easier to argue about a box on a page than about a bug in production.",
]
CAPTIONS = [
    "Figure 3.1: Order handling process with a back-order loop.",
    "Figure 3.2: The nightly sales data pipeline.",
    "Figure 3.3: Refund process across three teams.",
]
LABELS: list[str] = []
FIGURES: list[list[float]] = []  # per figure: [top, bottom] in PDF y-up points, filled by build()
UPPER = False  # variant b: Visio-style ALL-CAPS labels
BODY_LABELS = False  # variant c: labels in the body font (Word SmartArt), figure right under a colon lead-in


class Doc:
    def __init__(self, path: Path):
        self.c = canvas.Canvas(str(path), pagesize=LETTER, pageCompression=1)
        self.c.setTitle("Chapter 3 - Designing Reliable Workflows")
        self.c.setAuthor("Jana Novak")
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.y = H - TOP
        self.page = 1

    def newpage(self):
        self.footer()
        self.c.showPage()
        self.y = H - TOP
        self.page += 1

    def footer(self):
        self.c.setFont("Serif", 10)
        self.c.drawCentredString(W / 2, 40, str(self.page))

    def heading(self, text, size=18):
        self.c.setFont("SerifB", size)
        self.c.drawString(LM, self.y - size, text)
        self.y -= size * 2.2

    def para(self, text, size=11, lead=15.5, indent=0):
        words, lines, line = text.split(), [], ""
        for w in words:
            trial = (line + " " + w).strip()
            if pdfmetrics.stringWidth(trial, "Serif", size) > MEASURE:
                lines.append(line)
                line = w
            else:
                line = trial
        lines.append(line)
        if self.y - lead * len(lines) < BOTTOM:
            self.newpage()
        self.c.setFont("Serif", size)
        for line in lines:
            self.c.drawString(LM, self.y - size, line)
            self.y -= lead
        self.y -= 8

    def caption(self, text):
        self.c.setFont("SerifB", 10)
        self.c.drawCentredString(W / 2, self.y - 10, text)
        self.y -= 30

    def need(self, height):
        if self.y - height < BOTTOM:
            self.newpage()


UNITS: list[str] = []  # whole labels: a shape's lines joined, an arrow label, a lane name


def label(c, x, y, text, size=8.5, font="Sans", centre=True, unit=True):
    if UPPER:
        text = text.upper()
    if BODY_LABELS:
        font, size = "Serif", 10
    LABELS.append(text)
    if unit:
        UNITS.append(text)
    c.setFont(font, size)
    c.setFillColorRGB(0, 0, 0)
    (c.drawCentredString if centre else c.drawString)(x, y, text)


def box(c, cx, cy, w, h, lines, fill=(0.87, 0.92, 0.98), size=8.5):
    c.setStrokeColorRGB(0.18, 0.33, 0.59)
    c.setLineWidth(0.75)
    c.setFillColorRGB(*fill)
    c.rect(cx - w / 2, cy - h / 2, w, h, fill=1, stroke=1)
    top = cy + (len(lines) - 1) * (size + 1.5) / 2 - size * .35
    for i, t in enumerate(lines):
        label(c, cx, top - i * (size + 1.5), t, size, unit=False)
    UNITS.append(" ".join(t.upper() if UPPER else t for t in lines))


def oval(c, cx, cy, w, h, text, size=8.5):
    c.setStrokeColorRGB(0.18, 0.33, 0.59)
    c.setLineWidth(0.75)
    c.setFillColorRGB(0.85, 0.94, 0.85)
    c.ellipse(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, fill=1, stroke=1)
    label(c, cx, cy - size * .35, text, size)


def diamond(c, cx, cy, w, h, text, size=8.5):
    c.setStrokeColorRGB(0.18, 0.33, 0.59)
    c.setLineWidth(0.75)
    c.setFillColorRGB(1, 0.95, 0.8)
    p = c.beginPath()
    p.moveTo(cx, cy + h / 2); p.lineTo(cx + w / 2, cy); p.lineTo(cx, cy - h / 2); p.lineTo(cx - w / 2, cy); p.close()
    c.drawPath(p, fill=1, stroke=1)
    label(c, cx, cy - size * .35, text, size)


def arrow(c, pts, text=None, tpos=None, size=7.5):
    c.setStrokeColorRGB(0.2, 0.2, 0.2)
    c.setLineWidth(0.75)
    p = c.beginPath()
    p.moveTo(*pts[0])
    for pt in pts[1:]:
        p.lineTo(*pt)
    c.drawPath(p, fill=0, stroke=1)
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    import math
    a = math.atan2(y1 - y0, x1 - x0)
    head = c.beginPath()
    head.moveTo(x1, y1)
    head.lineTo(x1 - 6 * math.cos(a) + 3 * math.sin(a), y1 - 6 * math.sin(a) - 3 * math.cos(a))
    head.lineTo(x1 - 6 * math.cos(a) - 3 * math.sin(a), y1 - 6 * math.sin(a) + 3 * math.cos(a))
    head.close()
    c.setFillColorRGB(0.2, 0.2, 0.2)
    c.drawPath(head, fill=1, stroke=0)
    if text:
        label(c, tpos[0], tpos[1], text, size, font="Sans")


def figure1(d: Doc):
    c, top = d.c, d.y
    cx = W / 2 - 40
    y = lambda dy: top - dy
    oval(c, cx, y(18), 90, 26, "Start")
    arrow(c, [(cx, y(31)), (cx, y(52))])
    box(c, cx, y(66), 130, 28, ["Receive order", "from website"])
    arrow(c, [(cx, y(80)), (cx, y(100))])
    diamond(c, cx, y(124), 120, 48, "Item in stock?")
    arrow(c, [(cx, y(148)), (cx, y(174))], "Yes", (cx + 14, y(164)))
    box(c, cx, y(190), 130, 30, ["Take payment", "and print label"])
    arrow(c, [(cx, y(205)), (cx, y(226))])
    oval(c, cx, y(240), 90, 26, "Ship order")
    xr = cx + 175
    arrow(c, [(cx + 60, y(124)), (xr - 60, y(124))], "No", (cx + 80, y(118)))
    box(c, xr, y(124), 120, 40, ["Add to back-order", "queue and email", "the customer"])
    arrow(c, [(xr, y(104)), (xr, y(66)), (cx + 65, y(66))], "Next delivery", (xr + 46, y(88)))
    d.y = top - 268


def figure2(d: Doc):
    c, top = d.c, d.y
    names = [["Shop", "database"], ["Export", "job"], ["Clean and", "deduplicate"], ["Aggregate", "by title"], ["Sales", "dashboard"]]
    flows = ["raw orders", "CSV file", "clean rows", "totals"]
    bw, gap = 72, 26
    x0 = LM + (MEASURE - (5 * bw + 4 * gap)) / 2
    cy = top - 36
    for i, n in enumerate(names):
        box(c, x0 + bw / 2 + i * (bw + gap), cy, bw, 34, n, fill=(0.93, 0.93, 0.93))
    for i, f in enumerate(flows):
        xa = x0 + bw + i * (bw + gap)
        arrow(c, [(xa, cy), (xa + gap, cy)], f, (xa + gap / 2, cy + 22), size=7)
    d.y = top - 80


def figure3(d: Doc):
    c, top = d.c, d.y
    lanes = ["Customer", "Warehouse", "Accounts"]
    lh, lx = 62, LM
    c.setLineWidth(0.5)
    for i, name in enumerate(lanes):
        yb = top - (i + 1) * lh
        c.setStrokeColorRGB(0.5, 0.5, 0.5)
        c.setFillColorRGB(0.97, 0.97, 0.97) if i % 2 == 0 else c.setFillColorRGB(1, 1, 1)
        c.rect(lx, yb, MEASURE, lh, fill=1, stroke=1)
        c.saveState()
        c.translate(lx + 12, yb + lh / 2)
        c.rotate(90)
        label(c, 0, -3, name, 8, font="SansB")
        c.restoreState()
    def mid(i):
        return top - i * lh - lh / 2
    steps = [
        (0, 70, ["Request", "refund"]), (1, 160, ["Receive", "returned book"]), (1, 250, ["Inspect", "condition"]),
        (2, 250, ["Approve", "refund"]), (2, 340, ["Issue credit", "to card"]), (0, 400, ["Receive", "confirmation"]),
    ]
    pos = []
    for lane, x, lines in steps:
        box(c, lx + x, mid(lane), 72, 32, lines, fill=(1, 1, 1), size=7.5)
        pos.append((lx + x, mid(lane)))
    arrow(c, [(pos[0][0] + 36, pos[0][1]), (pos[1][0], pos[0][1]), (pos[1][0], pos[1][1] + 16)], "posts parcel", (pos[0][0] + 70, pos[0][1] + 4), size=7)
    arrow(c, [(pos[1][0] + 36, pos[1][1]), (pos[2][0] - 36, pos[2][1])])
    arrow(c, [(pos[2][0], pos[2][1] - 16), (pos[3][0], pos[3][1] + 16)], "if undamaged", (pos[2][0] + 26, mid(1) - lh / 2 + 2), size=7)
    arrow(c, [(pos[3][0] + 36, pos[3][1]), (pos[4][0] - 36, pos[4][1])])
    arrow(c, [(pos[4][0] + 36, pos[4][1]), (pos[5][0], pos[4][1]), (pos[5][0], pos[5][1] - 16)], "email receipt", (pos[5][0] + 30, mid(1)), size=7)
    d.y = top - 3 * lh - 14


def fig(d: Doc, draw, page_figs):
    top = d.y
    UNITS.clear()
    draw(d)
    page_figs.append((d.page, top, d.y, list(UNITS)))


def build(outdir: Path, variant: str = "a") -> Path:
    global UPPER
    global BODY_LABELS
    UPPER = variant == "b"
    BODY_LABELS = variant == "c"
    paras = list(PARAS)
    if BODY_LABELS:
        paras[1] = paras[1][:-1] + " in the following steps:"
    LABELS.clear()
    figs = []
    path = outdir / ("workflow-chapter.pdf" if variant == "a" else f"workflow-chapter-{variant}.pdf")
    d = Doc(path)
    d.heading("Chapter 3")
    d.heading("Designing Reliable Workflows", 16)
    d.para(paras[0]); d.para(paras[1])
    if BODY_LABELS:
        d.y += 10
    d.need(300); fig(d, figure1, figs); d.caption(CAPTIONS[0])
    d.para(PARAS[2])
    d.para(PARAS[3])
    d.need(120); fig(d, figure2, figs); d.caption(CAPTIONS[1])
    d.para(PARAS[4]); d.para(PARAS[5])
    d.need(220); fig(d, figure3, figs); d.caption(CAPTIONS[2])
    d.para(PARAS[6]); d.para(PARAS[7])
    d.footer()
    d.c.save()
    import pymupdf  # figure extent = union of its drawings and label words (top-left frame)
    doc = pymupdf.open(str(path))
    boxes = []
    for page_no, top, bottom, units in figs:
        page = doc[page_no - 1]
        y0, y1 = H - top, H - bottom
        rects = [dr["rect"] for dr in page.get_drawings() if y0 - 1 <= dr["rect"].y0 and dr["rect"].y1 <= y1 + 1]
        rects += [pymupdf.Rect(w[:4]) for w in page.get_text("words") if y0 - 1 <= w[1] and w[3] <= y1 + 1]
        u = rects[0]
        for r in rects[1:]:
            u = u | r
        boxes.append({"page": page_no, "bbox": [round(v, 1) for v in u], "labels": units})
    (outdir / "truth.json").write_text(json.dumps({"paragraphs": paras, "captions": CAPTIONS, "labels": LABELS, "figures": boxes, "figure_after_paragraph": [1, 3, 5], "variant": variant,
                                                   "headings": ["Chapter 3", "Designing Reliable Workflows"]},
                                                  indent=1), "utf-8")
    return path


if __name__ == "__main__":
    print(build(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "a"))
