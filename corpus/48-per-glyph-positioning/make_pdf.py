"""Generate the 48-per-glyph-positioning variants (tools venv: pymupdf, pikepdf, fontTools).

A short English memoir ("Letters from the Valley", 4 pages) laid out the way
XPS/GDI-style converters and some print-to-PDF drivers write text: EVERY glyph
is placed by its own text matrix (`a b c d x y Tm <gid> Tj`), there is no space
glyph anywhere in the file -- word spaces exist only as gaps in the glyph
positions -- and body lines are justified by stretching those gaps.
Fonts are embedded Caladea (Cambria metric clone) Regular/Bold as Type0
Identity-H with a ToUnicode CMap, so copy/paste in Acrobat/Edge works.

  var_a  upright text only, correct /W widths (baseline of the niche)
  var_b  as var_a, plus italic passages (epigraph, a quoted letter, emphasised
         titles) drawn with SYNTHETIC italic: the regular face sheared by the
         per-glyph Tm (`1 0 .25 1`), as Chrome/Skia and Word do when a font
         has no italic face embedded
  var_c  as var_b, but the CIDFont has no /W array (default width 1000): the
         producer relies on per-glyph positioning and never wrote widths.
         Viewers render it perfectly (every glyph has its own Tm).

Usage: python make_pdf.py  -> writes var_a.pdf/json, var_b.pdf/json, var_c.pdf/json
"""
from __future__ import annotations

import json
from pathlib import Path

import pikepdf
import pymupdf
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
FONTS = {"R": "/usr/share/fonts/truetype/crosextra/Caladea-Regular.ttf",
         "B": "/usr/share/fonts/truetype/crosextra/Caladea-Bold.ttf"}
W, H = 419.53, 595.28  # A5
LEFT, RIGHT, TOP, BOTTOM = 54.0, 54.0, 62.0, 60.0
BODY, LEAD = 10.5, 14.0
SHEAR = .25

TITLE = ["Letters from the Valley", "A Memoir of the Hollow Farm", "Margaret Ellis Woodall"]
EPIGRAPH = ("Still the hills keep the small grass green, and the old wall holds what the "
            "fallen apples will not.")
CH1 = "Chapter One: The Hollow Farm"
CH1_PARAS = [
    ("The farm sat at the bottom of a valley so narrow that the morning sun did not reach "
     "the kitchen until well after breakfast. My grandfather called it the Hollow, and the "
     "name stuck to the house, the fields and eventually to all of us who grew up there."),
    ("Every summer the three of us were sent down from the city with a suitcase each and a "
     "list of rules that nobody followed. We were to keep off the mill wall, stay out of the "
     "deep pool below the weir, and never, under any circumstances, open the attic door."),
    ("Of course the attic door was the first thing we tried. It was locked, and the key "
     "hung on a nail in the scullery where anyone could see it, which made the whole "
     "arrangement feel less like a prohibition and more like an invitation."),
]
LETTER_INTRO = "Inside, wrapped in oilcloth, was a bundle of letters. The top one began:"
LETTER = [
    ("My dear Annie, the apples are in and the cellar smells of them already. Father says "
     "the bridge will not last another winter, and I believe him, though he has said the "
     "same thing every autumn since I was small."),
    ("Tell the little ones that the speckled hen still follows me to the well. I miss all "
     "of you terribly, and I will come down by the Tuesday coach if the weather holds."),
]
CH2 = "Chapter Two: The Bridge"
CH2_PARAS = [
    ("The bridge did last another winter, and another after that. It finally went in the "
     "flood of the year my sister turned eleven, taking the footpath and half of the "
     "orchard wall with it. We watched from the hill as the water carried off the planks."),
    ("Grandfather read the letters aloud that night by the stove. He had kept them, he "
     "said, because the woman who wrote them was his mother, and she had never once missed "
     "a Tuesday coach in all the years she was alive. The book on his knee was a battered "
     "copy of Middlemarch, its pages still pressed with dried apple blossom."),
    ("When the valley was sold, the letters came with us to the city. They sit now in a "
     "biscuit tin on my bookshelf, and on wet afternoons I still take them down and read "
     "them, one by one, until the light goes."),
]


class Face:
    def __init__(self, path: str):
        tt = TTFont(path)
        self.cmap = tt.getBestCmap()
        self.order = tt.getGlyphOrder()
        self.gid = {name: i for i, name in enumerate(self.order)}
        self.upm = tt["head"].unitsPerEm
        self.hmtx = tt["hmtx"]
        kern = {}
        if "kern" in tt:
            for table in tt["kern"].kernTables:
                kern.update(table.kernTable)
        self.kern = kern

    def glyph(self, ch: str) -> tuple[int, float, str]:
        name = self.cmap[ord(ch)]
        return self.gid[name], self.hmtx[name][0] / self.upm, name

    def width(self, text: str, size: float) -> float:
        return sum(self.glyph(c)[1] for c in text) * size


FACES = {k: Face(v) for k, v in FONTS.items()}


class Writer:
    def __init__(self):
        self.pages: list[list[str]] = []
        self.new_page()

    def new_page(self):
        self.ops: list[str] = []
        self.pages.append(self.ops)
        self.y = H - TOP

    def word_run(self, x: float, y: float, words: list[str], size: float, face: str, gap: float,
                 italic: bool):
        """Place every glyph with its own Tm. Word spaces are only positioning."""
        f = FACES[face]
        self.ops.append(f"BT /{'F0' if face == 'R' else 'F1'} {size:g} Tf")
        c = SHEAR if italic else 0
        for n, word in enumerate(words):
            prev = None
            for ch in word:
                gid, adv, name = f.glyph(ch)
                if prev is not None:
                    x += f.kern.get((prev, name), 0) / f.upm * size
                self.ops.append(f"1 0 {c:g} 1 {x:.2f} {y:.2f} Tm <{gid:04x}> Tj")
                x += adv * size
                prev = name
            x += gap
        self.ops.append("ET")

    def paragraph(self, text: str, *, size=BODY, face="R", indent=14.0, italic=False,
                  justify=True, center=False, margin=0.0):
        f = FACES[face]
        words = text.split()
        space = f.glyph(" ")[1] * size
        lines: list[list[str]] = []
        cur: list[str] = []
        avail_first = W - LEFT - RIGHT - indent - 2 * margin
        for word in words:
            avail = avail_first if not lines else W - LEFT - RIGHT - 2 * margin
            trial = cur + [word]
            if cur and f.width("".join(trial), size) + space * (len(trial) - 1) > avail:
                lines.append(cur)
                cur = [word]
            else:
                cur = trial
        lines.append(cur)
        for i, line in enumerate(lines):
            if self.y < BOTTOM + LEAD:
                self.folio()
                self.new_page()
            x = LEFT + margin + (indent if i == 0 else 0)
            avail = W - LEFT - RIGHT - 2 * margin - (indent if i == 0 else 0)
            natural = f.width("".join(line), size)
            gap = space
            if justify and i < len(lines) - 1 and len(line) > 1:
                gap = (avail - natural) / (len(line) - 1)
            if center:
                x = (W - natural - space * (len(line) - 1)) / 2
            self.word_run(x, self.y, line, size, face, gap, italic)
            self.y -= size * 1.333
        self.y -= 2

    def folio(self):
        n = str(len(self.pages))
        f = FACES["R"]
        self.word_run((W - f.width(n, 9)) / 2, 34, [n], 9, "R", 0, False)


def build(variant: str) -> dict:
    italic = variant in ("var_b", "var_c")
    wr = Writer()
    # title page
    wr.y = H - 190
    wr.paragraph(TITLE[0], size=22, face="B", indent=0, justify=False, center=True)
    wr.y -= 8
    wr.paragraph(TITLE[1], size=13, indent=0, justify=False, center=True, italic=italic)
    wr.y -= 60
    wr.paragraph(TITLE[2], size=12, indent=0, justify=False, center=True)
    wr.new_page()
    # epigraph page
    wr.y = H - 200
    wr.paragraph(EPIGRAPH, size=11, indent=0, italic=italic, justify=False, center=True, margin=30)
    wr.new_page()
    units = list(TITLE) + [EPIGRAPH]
    wr.y = H - 120
    wr.paragraph(CH1, size=15, face="B", indent=0, justify=False)
    wr.y -= 10
    units.append(CH1)
    for i, p in enumerate(CH1_PARAS):
        wr.paragraph(p, indent=0 if i == 0 else 14)
        units.append(p)
    wr.paragraph(LETTER_INTRO)
    units.append(LETTER_INTRO)
    for p in LETTER:
        wr.paragraph(p, italic=italic, margin=18, indent=14)
        units.append(p)
    wr.folio()
    wr.new_page()
    wr.y = H - 120
    wr.paragraph(CH2, size=15, face="B", indent=0, justify=False)
    wr.y -= 10
    units.append(CH2)
    for i, p in enumerate(CH2_PARAS):
        wr.paragraph(p, indent=0 if i == 0 else 14)
        units.append(p)
    wr.folio()

    doc = pymupdf.open()
    for _ in wr.pages:
        page = doc.new_page(width=W, height=H)
        page.insert_font(fontname="F0", fontfile=FONTS["R"])
        page.insert_font(fontname="F1", fontfile=FONTS["B"])
    tmp = HERE / f".{variant}.tmp.pdf"
    doc.metadata = None
    doc.save(tmp, garbage=3)
    pdf = pikepdf.open(tmp)
    pdf.docinfo = pdf.make_indirect(pikepdf.Dictionary(
        Title=TITLE[0], Author=TITLE[2], Producer="Microsoft: Print To PDF"))
    for page, ops in zip(pdf.pages, wr.pages):
        page.obj.Contents = pdf.make_stream(("\n".join(ops) + "\n").encode("latin-1"))
        if variant == "var_c":
            for font in page.Resources.Font.values():
                desc = font.DescendantFonts[0]
                if "/W" in desc:
                    del desc["/W"]
    out = HERE / f"{variant}.pdf"
    pdf.save(out, compress_streams=True)
    tmp.unlink()
    truth = {"units": units, "italic": [TITLE[1], EPIGRAPH] + LETTER if italic else [],
             "note": "every unit is one visible title line / heading / paragraph"}
    (HERE / f"{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    return truth


if __name__ == "__main__":
    for v in ("var_a", "var_b", "var_c"):
        build(v)
        print(v, (HERE / f"{v}.pdf").stat().st_size)
