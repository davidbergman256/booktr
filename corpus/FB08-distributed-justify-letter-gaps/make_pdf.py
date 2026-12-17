"""Generate FB08-distributed-justify-letter-gaps variants (synthetic, deterministic).

A 3-page English Word report ("Notes on the Upland Orchard") whose BODY
paragraphs use Word's "Distributed" alignment (Format > Paragraph > Alignment:
Distributed, Ctrl+Shift+J): every line, INCLUDING the last line of each
paragraph, is stretched to the full measure by adding the same extra space
after every character. Short last lines therefore have letter gaps of one to
several em ("o r c h a r d ."), long lines of 0.1-0.4 em. The title and
headings are centred and untracked. Embedded Carlito (Calibri metrics),
TrueType subset with ToUnicode, as Word's "Save as PDF" writes it.

  var_a  each line: one BT ... Tc ... Tj with real space glyphs (character
         spacing operator carries the distribution);
  var_b  each line: one TJ array, one glyph per string, the distribution as
         kerning numbers between EVERY pair of glyphs; NO space glyphs --
         word spaces exist only as wider kerning gaps (space advance + 2x
         the per-character extra);
  var_c  like var_b, plus Word's East-Asian "character grid" behaviour: the
         per-character extra is quantised to whole 1/8 pt and the remainder
         is pushed into the word gaps first, so on long lines the letter gaps
         are UNEQUAL (two widths alternate) -- the tracking quartile is the
         smaller one.
Every viewer shows normal (if airy) paragraphs. Truth = <stem>.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONT_DIR = Path("/usr/share/fonts/truetype/crosextra")
pdfmetrics.registerFont(TTFont("Carlito", str(FONT_DIR / "Carlito-Regular.ttf")))
pdfmetrics.registerFont(TTFont("Carlito-Bold", str(FONT_DIR / "Carlito-Bold.ttf")))

TITLE = "Notes on the Upland Orchard"
SUBTITLE = "A Report for the Village Society"
SECTIONS = [
    ("How the Orchard Began", [
        "The orchard above the village was planted in the spring after the great flood, when the river had taken the lower fields and the families needed something that would grow on the slope. Nobody remembers who chose apples, but the first trees came from a nursery two valleys away and were carried up the hill on a borrowed cart.",
        "For many years the trees were tended by whoever had time. Children picked the fruit in autumn, the baker paid for what he used, and the rest was pressed for cider in the barn behind the chapel.",
        "By the time the society was formed there were more than two hundred trees, a stone wall around three sides and a gate that never quite closed.",
        "Some of the oldest trees still stand.",
        "Nobody could say when the last pear tree died, only that the old men who used to sit beneath it in the evenings remembered it as tall and that its fruit was always hard as a stone. The children would not touch it until after the first frost. It is now ~gone.",
    ]),
    ("What We Found This Year", [
        "In the survey we walked every row with a map and a notebook. We counted the living trees, marked the ones that had fallen in the winter storms and noted where the wall had slipped. The results were better than we feared, although the northern corner needs urgent work before the next frost.",
        "Most of the damage was caused by water running down the track from the quarry road. Where the ditch is blocked the soil has been washed away from the roots, and several young trees are leaning badly.",
        "We also found three varieties that no one had recorded before, including a small red apple with a sharp taste that the oldest members remember from their childhood.",
        "We will graft them in March.",
        "The pressing will be held in the barn at the end of September, and members are asked to bring their own jars, since the society has none left and the shop in town, now that the new owner has taken over, will not sell them cheaply to ~us.",
    ]),
    ("What We Propose", [
        "First, the ditch along the track should be cleared and lined with stone so that the water reaches the stream instead of the orchard. Second, the fallen trees should be cut and stacked for the winter fires in the hall. Third, every member who is able should adopt one row and visit it once a month.",
        "None of this needs much money, only steady hands and a little patience. If we begin in the spring, the orchard will be in good order when the blossom comes, and the harvest festival can return to the upper field where it belongs.",
        "Thank you all.",
    ]),
    ("Decisions of the Meeting", [
        "The ditch along the quarry track will be cleared before the end of March.",
        "The Morgan family will repair the north wall with stone from the old barn.",
        "Each member who is able will adopt one row and visit it once a month.",
        "The three newly found varieties will be grafted onto young rootstock.",
        "Fallen timber will be cut, stacked and given to the hall for the winter.",
        "The harvest festival will return to the upper field next September.",
        "The treasurer will write to the parish council about a second grant.",
        "The next meeting will be held in the chapel on the first Monday in May.",
    ]),
]
NEW_PAGE = {"Decisions of the Meeting"}

PAGE_W, PAGE_H = A4
LEFT = 72.0
MEASURE = PAGE_W - 2 * LEFT
TOP = 72.0
BOTTOM = 72.0
SIZE = 11.0
LEADING = 11.0 * 1.22
AFTER = 8.0
WRAP = .86  # lines fill 76-86% of the measure before distribution


def width(text, font="Carlito", size=SIZE):
    return pdfmetrics.stringWidth(text, font, size)


def wrap(text: str) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        # "~word": the line broke before this word (in the original Word file
        # the paragraph was edited until it ended in one short word)
        forced = word.startswith("~")
        word = word.lstrip("~")
        trial = f"{cur} {word}".strip()
        # Word wraps on its own measure; the distribution then adds the slack
        if cur and (forced or width(trial) > MEASURE * WRAP):
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


class Writer:
    def __init__(self, path: Path, variant: str):
        self.c = canvas.Canvas(str(path), pagesize=A4, pageCompression=1)
        self.c.setTitle(TITLE)
        self.c.setAuthor("Village Society")
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.c.setProducer("Microsoft\u00ae Word for Microsoft 365")
        self.variant = variant
        self.y = TOP

    def ensure(self, h):
        if self.y + h > PAGE_H - BOTTOM:
            self.c.showPage()
            self.y = TOP

    def font_ops(self, font, text):
        """(subset font name, PDF string bytes) per subset run."""
        f = pdfmetrics.getFont(font)
        return [(f.getSubsetInternalName(subset, self.c._doc), data)
                for subset, data in f.splitString(text, self.c._doc)]

    @staticmethod
    def lit(data: bytes) -> str:
        out = []
        for b in data:
            ch = chr(b)
            if ch in "()\\":
                out.append("\\" + ch)
            elif 32 <= b < 127:
                out.append(ch)
            else:
                out.append("\\%03o" % b)
        return "(" + "".join(out) + ")"

    def centred(self, text, font, size):
        self.ensure(size * 1.3)
        base = PAGE_H - (self.y + size)
        self.c.setFont(font, size)
        self.c.drawCentredString(PAGE_W / 2, base, text)
        self.y += size * 1.3 + 6

    def distributed_line(self, text: str, base: float):
        c = self.c
        chars = list(text)
        natural = width(text)
        slack = MEASURE - natural
        n = len(chars) - 1
        code = c._code
        code.append("BT")
        if self.variant == "a" or n == 0:
            extra = slack / n if n else 0.0
            # one font run per subset (ASCII text: a single subset)
            runs = self.font_ops("Carlito", text)
            code.append(f"{extra:.4f} Tc")
            code.append(f"1 0 0 1 {LEFT:.3f} {base:.3f} Tm")
            for name, data in runs:
                code.append(f"/{name} {SIZE:g} Tf")
                code.append(f"{self.lit(data)} Tj")
            code.append("0 Tc")
        else:
            # b / c: one glyph per string, kerning between every pair, and
            # no space glyphs: a word space is a wider kern only.
            words = text.split(" ")
            glyphs = []  # (char, kern_after_in_pt)
            for wi, word in enumerate(words):
                for li, ch in enumerate(word):
                    glyphs.append([ch, 0.0])
                if wi < len(words) - 1:
                    glyphs[-1][1] = width(" ")  # the missing space glyph
            gaps = len(text) - 1  # Word distributes over every character incl. spaces
            extra = slack / gaps
            word_gaps = len(words) - 1
            if self.variant == "c" and word_gaps:
                q = int(extra * 8) / 8.0  # 1/8 pt grid
                rest = slack - q * gaps
                per_word = rest / word_gaps
                for g in glyphs[:-1]:
                    g[1] += q
                    if g[1] > q + 1e-9:  # word gap: two characters' worth + remainder
                        g[1] += q + per_word
            else:
                for g in glyphs[:-1]:
                    g[1] += extra
                    if g[1] > extra + 1e-9:
                        g[1] += extra  # the space character's own share
            code.append(f"1 0 0 1 {LEFT:.3f} {base:.3f} Tm")
            name, _ = self.font_ops("Carlito", "a")[0]
            code.append(f"/{name} {SIZE:g} Tf")
            parts = []
            for ch, kern in glyphs:
                (_, data), = self.font_ops("Carlito", ch)
                parts.append(self.lit(data))
                if kern:
                    parts.append(f"{-kern * 1000 / SIZE:.1f}")
            code.append("[" + " ".join(parts) + "] TJ")
        code.append("ET")

    def paragraph(self, text):
        lines = wrap(text)
        for line in lines:
            self.ensure(LEADING)
            base = PAGE_H - (self.y + SIZE)
            self.distributed_line(line, base)
            self.y += LEADING
        self.y += AFTER

    def footer(self):
        pass

    def save(self):
        self.c.showPage()
        self.c.save()


def build(variant: str):
    path = HERE / f"var_{variant}.pdf"
    w = Writer(path, variant)
    units = []
    w.y = 150
    w.centred(TITLE, "Carlito-Bold", 24)
    w.centred(SUBTITLE, "Carlito", 14)
    w.y += 30
    units += [TITLE, SUBTITLE]
    for heading, paras in SECTIONS:
        if heading in NEW_PAGE:  # Word: "Page break before"
            w.c.showPage()
            w.y = TOP
        w.ensure(16 + 3 * LEADING)
        w.y += 8
        w.c.setFont("Carlito-Bold", 14)
        w.c.drawString(LEFT, PAGE_H - (w.y + 14), heading)
        w.y += 14 * 1.3 + 6
        units.append(heading)
        for p in paras:
            w.paragraph(p)
            units.append(p.replace("~", ""))
    w.save()
    (HERE / f"var_{variant}.json").write_text(json.dumps({"units": units}, indent=1), "utf-8")
    print(path)


if __name__ == "__main__":
    for v in (sys.argv[1:] or ["a", "b", "c"]):
        build(v)
