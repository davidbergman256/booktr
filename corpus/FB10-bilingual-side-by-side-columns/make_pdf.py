"""Generate Czech/English parallel-text PDFs (left column Czech, right English).

Variants:
  a  Word-table style parallel reader: each paragraph pair starts on one baseline,
     rows may break across pages (both sides continue at the top of the next page),
     ragged right, thin rule in the gutter, A4, Times-like 11 pt.
  b  Columns flow independently (each language runs on in its own column), justified,
     so the two columns go out of step and both break mid-paragraph at page turns.
  c  Word 2-column table without borders (default 0.19 cm cell margins = 10.8 pt
     between the texts), justified 12 pt large print, rows breaking across pages.
Writes <variant>.pdf and truth.json (shared).
"""
import json
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
from content import TITLE_CS, TITLE_EN, UNITS  # noqa: E402

FD = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("TNR", FD + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("TNRB", FD + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("TNRI", FD + "LiberationSerif-Italic.ttf"))

W, H = A4
ML, MR, MT, MB = 62, 62, 70, 70
SIZE, LEAD = 11, 13.6


def set_size(size):
    global SIZE, LEAD
    SIZE, LEAD = size, round(size * 1.2, 2)


def wrap(text, font, size, width):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}" if cur else word
        if pdfmetrics.stringWidth(trial, font, size) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_line(c, x, y, text, width, justify, last, font="TNR", size=SIZE):
    words = text.split()
    if not justify or last or len(words) < 2:
        c.setFont(font, size)
        c.drawString(x, y, text)
        return
    natural = sum(pdfmetrics.stringWidth(w, font, size) for w in words)
    gap = (width - natural) / (len(words) - 1)
    t = c.beginText(x, y)
    t.setFont(font, size)
    t.setWordSpace(gap - pdfmetrics.stringWidth(" ", font, size))
    t.textLine(text)
    t.setWordSpace(0)  # Tw persists across BT/ET
    c.drawText(t)


class Doc:
    def __init__(self, path, gutter, rule, justify):
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle(f"{TITLE_CS} / {TITLE_EN}")
        self.c.setAuthor("Paralelní četba")
        self.c.setCreator("Microsoft® Word pro Microsoft 365")
        self.c.setProducer("Microsoft® Word pro Microsoft 365")
        self.gutter, self.rule, self.justify = gutter, rule, justify
        self.colw = (W - ML - MR - gutter) / 2
        self.xs = (ML, ML + self.colw + gutter)
        self.page = 1
        self.top = H - MT
        self.start_page(first=True)

    def start_page(self, first=False):
        c = self.c
        if first:
            c.setFont("TNRB", 18)
            c.drawCentredString(W / 2, H - MT, f"{TITLE_CS}  \u2022  {TITLE_EN}")
            c.setFont("TNRI", 10)
            c.drawCentredString(W / 2, H - MT - 18, "Česko-anglické paralelní vydání / Czech–English parallel edition")
            self.y = H - MT - 50
        else:
            c.setFont("TNRI", 9)
            c.drawCentredString(W / 2, H - MT + 26, f"{TITLE_CS} / {TITLE_EN}")
            self.y = H - MT
        self.page_top = self.y + SIZE
        c.setFont("TNR", 10)
        c.drawCentredString(W / 2, MB - 30, str(self.page))

    def end_page(self):
        if self.rule:
            mid = ML + self.colw + self.gutter / 2
            self.c.setLineWidth(0.4)
            self.c.line(mid, MB - 4, mid, self.page_top)
        self.c.showPage()
        self.page += 1
        self.start_page()

    def pair(self, cs, en, heading=False):
        font, size, lead = ("TNRB", 13, 17) if heading else ("TNR", SIZE, LEAD)
        sides = [wrap(t, font, size, self.colw) for t in (cs, en)]
        if heading and self.y - 3 * LEAD < MB:
            self.end_page()
        idx = [0, 0]
        while idx[0] < len(sides[0]) or idx[1] < len(sides[1]):
            if self.y < MB:
                self.end_page()
            for s in (0, 1):
                if idx[s] < len(sides[s]):
                    n = idx[s]
                    draw_line(self.c, self.xs[s], self.y, sides[s][n], self.colw,
                              self.justify and not heading, n == len(sides[s]) - 1, font, size)
                    idx[s] += 1
            self.y -= lead
        self.y -= lead * (0.4 if heading else 0.6)

    def save(self):
        if self.rule:
            mid = ML + self.colw + self.gutter / 2
            self.c.setLineWidth(0.4)
            self.c.line(mid, max(self.y, MB - 4), mid, self.page_top)
        self.c.save()


def flow(path, gutter, rule, justify):
    """Each language flows on in its own column, independent of the other."""
    d = Doc(path, gutter, rule, justify)
    c = d.c
    streams = []
    for s in (0, 1):
        items = []
        for kind, cs, en in UNITS:
            text = (cs, en)[s]
            if kind == "h":
                items.append(("h", text))
            else:
                lines = wrap(text, "TNR", SIZE, d.colw)
                items.extend(("l", ln, i == len(lines) - 1) for i, ln in enumerate(lines))
                items.append(("gap",))
        streams.append(items)
    pos = [0, 0]
    while pos[0] < len(streams[0]) or pos[1] < len(streams[1]):
        top = d.y
        for s in (0, 1):
            y = top
            while pos[s] < len(streams[s]) and y >= MB:
                it = streams[s][pos[s]]
                if it[0] == "h":
                    if y - 3 * LEAD < MB:
                        break
                    y -= 4
                    c.setFont("TNRB", 13)
                    c.drawString(d.xs[s], y, it[1])
                    y -= 20
                elif it[0] == "gap":
                    y -= LEAD * .6
                else:
                    draw_line(c, d.xs[s], y, it[1], d.colw, justify, it[2])
                    y -= LEAD
                pos[s] += 1
        if pos[0] < len(streams[0]) or pos[1] < len(streams[1]):
            d.end_page()
        else:
            d.y = MB
    d.save()


def main():
    variants = sys.argv[1:] or ["a", "b", "c"]
    for v in variants:
        out = HERE / f"{v}.pdf"
        set_size(11.5)
        if v == "a":
            d = Doc(out, 16, True, False)
            for kind, cs, en in UNITS:
                d.pair(cs, en, heading=kind == "h")
            d.save()
        elif v == "b":
            set_size(11)
            flow(out, 16, True, True)
        elif v == "c":
            set_size(12)
            d = Doc(out, 10.8, False, True)
            for kind, cs, en in UNITS:
                d.pair(cs, en, heading=kind == "h")
            d.save()
        print("wrote", out)
    truth = {"title_cs": TITLE_CS, "title_en": TITLE_EN,
             "headings": [[cs, en] for k, cs, en in UNITS if k == "h"],
             "pairs": [[cs, en] for k, cs, en in UNITS if k == "p"]}
    (HERE / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
