"""Generate the FB04-duplicated-fake-bold-text PDFs (run with the tools venv).

A short English booklet ("The Saturday Market Cookbook", A5) laid out in a
consumer DTP tool whose text effects are exported by drawing the same text
two or three times, each copy a separate text object:

  var_a  "Publisher / Office offset shadows": Office "Offset: Right" hard
         shadows (blur 0) on the title (4 pt) and chapter headings (3 pt, pure
         horizontal), and every "Market tip" box (9 pt text) uses the "Offset:
         Bottom" preset with a 3.5 pt distance (shadow copy 3.5 pt straight
         down, light grey, drawn before the black text). The body prose is
         plain 11 pt text with no effect.
  var_b  "Canva Echo": title and headings carry Canva's Echo effect: two
         fading copies at 1x and 2x a 0.17 em diagonal offset behind the main
         text; the tip boxes use Canva's "Splice" effect (stroke-only outline
         copy in place, filled copy 0.12 em down-right).
  (var_c, var_a plus fill + stroke passes and a 0.25 pt fake-bold copy of
  every body line, behaved exactly like var_a and is not kept; build("c")
  still produces it.)

Each variant gets a JSON truth file listing the visible units in reading order.
"""
from __future__ import annotations

import json
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
W, H = 420, 595  # A5
LEFT, RIGHT, TOP, BOTTOM = 48, 372, 70, 540
SIZE, LEAD = 11, 15
TIP_SIZE, TIP_LEAD = 9, 12.5
FONTS = {"S": pymupdf.Font(fontfile=SERIF), "H": pymupdf.Font(fontfile=SANS_B), "T": pymupdf.Font(fontfile=SANS)}
FILES = {"S": SERIF, "H": SANS_B, "T": SANS}

TITLE = "The Saturday Market Cookbook"
SUBTITLE = "Simple recipes from the little village stalls"
CHAPTERS = [
    ("Spring Salads", [
        "Early in the year the market tables fill with tender leaves, radishes and the first thin "
        "spears of asparagus. A salad at this time of year needs little more than good oil, a pinch "
        "of salt and a squeeze of lemon, so buy the freshest greens you can find and eat them the same day.",
        "Wash the leaves in plenty of cold water and lift them out with your hands, leaving the grit "
        "behind in the bowl. Spin or pat them dry, because a wet leaf will never hold the dressing.",
    ], "Market tip: ask the stallholder which lettuce was picked this morning. Most will gladly tell "
       "you, and many will add a little bunch of herbs for free if you are polite and patient."),
    ("Summer Tomatoes", [
        "By July the tomato stall is the busiest one in the square. Choose fruit that feels heavy for "
        "its size and smells of the green vine. Never keep tomatoes in the fridge, because the cold "
        "kills their flavour within a single night.",
        "Slice them thickly, lay them on a plate with torn basil and a little crumbled cheese, and "
        "let them rest for ten minutes before you call everyone to the table.",
    ], "Market tip: split or wrinkled tomatoes are sold cheaply late in the day. They are perfect "
       "for a quick sauce, so bring a spare bag and a little cash when you visit after lunch."),
    ("Autumn Soups", [
        "When the evenings turn cold, the market fills with pumpkins, leeks, beetroot and sacks of "
        "potatoes still dusted with soil. A pot of soup made from these costs very little and feeds "
        "a whole family for two days.",
        "Soften an onion in butter, add chopped pumpkin and a litre of stock, and simmer until "
        "everything is soft. Blend it smooth, season it well and finish each bowl with a spoon of cream.",
    ], "Market tip: the farmer with the blue van sells bags of mixed soup vegetables on Saturday "
       "afternoons. Each bag is enough for a big pot, and the price is always fair."),
]


def wrap(text: str, font: str, size: float, width: float, indent: float = 0.0) -> list[tuple[float, str]]:
    f = FONTS[font]
    out, cur, x = [], [], indent
    for word in text.split():
        trial = " ".join(cur + [word])
        if cur and x + f.text_length(trial, size) > width:
            out.append((x, " ".join(cur)))
            cur, x = [word], 0.0
        else:
            cur.append(word)
    out.append((x, " ".join(cur)))
    return out


class Writer:
    def __init__(self, variant: str):
        self.v = variant
        self.doc = pymupdf.open()
        self.page = None
        self.y = 0.0
        self.pno = 0

    def new_page(self):
        self.page = self.doc.new_page(width=W, height=H)
        for name, path in FILES.items():
            self.page.insert_font(fontname=name, fontfile=path)
        self.pno += 1
        self.y = TOP
        if self.pno > 1:
            self.put(W / 2 - 3, 565, str(self.pno), "T", 8)

    def put(self, x, y, s, font, size, color=(0, 0, 0), render=0, border=0.05):
        self.page.insert_text((x, y), s, fontname=font, fontsize=size, color=color, fill=color,
                              render_mode=render, border_width=border)

    def effect_text(self, x, y, s, font, size, kind):
        """Draw s at (x, y) with the variant's effect for 'title'/'heading'/'tip'/'body'."""
        v = self.v
        black = (0, 0, 0)
        if kind in ("title", "heading") and v in ("a", "c"):
            dx = 4.0 if kind == "title" else 3.0           # Office "Offset: Right", blur 0
            self.put(x + dx, y, s, font, size, (.6, .6, .6))
            self.put(x, y, s, font, size, (.15, .3, .5))
        elif kind in ("title", "heading") and v == "b":
            d = size * .17                                  # Canva Echo: copies at 2d and d
            self.put(x + 2 * d, y + 2 * d, s, font, size, (.85, .8, .9))
            self.put(x + d, y + d, s, font, size, (.65, .55, .75))
            self.put(x, y, s, font, size, (.35, .1, .45))
        elif kind == "tip" and v in ("a", "c"):
            self.put(x, y + 3.5, s, font, size, (.72, .72, .72))  # "Offset: Bottom", distance 3.5 pt
            self.put(x, y, s, font, size, black)
        elif kind == "tip" and v == "b":
            d = size * .12                                  # Canva Splice
            self.put(x, y, s, font, size, (.1, .4, .3), render=1, border=.04)
            self.put(x + d, y + d, s, font, size, (.55, .8, .7))
        elif kind == "body" and v == "c":
            self.put(x, y, s, font, size, black)                     # fill pass
            self.put(x, y, s, font, size, black, render=1, border=.02)  # stroke pass
            self.put(x + .25, y, s, font, size, black)               # fake bold copy
        else:
            self.put(x, y, s, font, size, black)


def build(variant: str) -> tuple[bytes, dict]:
    wr = Writer(variant)
    units = []
    wr.new_page()
    tsize = 22
    for text, size, kind, y in ((TITLE, tsize, "title", 230), (SUBTITLE, 12, "sub", 268)):
        font = "H" if kind == "title" else "S"
        tw = FONTS[font].text_length(text, size)
        wr.effect_text((W - tw) / 2, y, text, font, size, kind)
        units.append(text)
    for heading, paras, tip in CHAPTERS:
        wr.new_page()
        wr.y = TOP + 20
        wr.effect_text(LEFT, wr.y, heading, "H", 18, "heading")
        units.append(heading)
        wr.y += 34
        for pi, body in enumerate(paras):
            for x, s in wrap(body, "S", SIZE, RIGHT - LEFT, 0 if pi == 0 else 16):
                wr.effect_text(LEFT + x, wr.y, s, "S", SIZE, "body")
                wr.y += LEAD
            wr.y += 5
            units.append(body)
        # the tip box: a tinted rounded panel with 9 pt sans text
        lines = wrap(tip, "T", TIP_SIZE, RIGHT - LEFT - 24)
        top = wr.y + 6
        box = pymupdf.Rect(LEFT, top, RIGHT, top + 14 + len(lines) * TIP_LEAD)
        wr.page.draw_rect(box, color=(.75, .85, .8), fill=(.93, .97, .95), radius=.08, width=.8)
        y = top + 16
        for x, s in lines:
            wr.effect_text(LEFT + 12 + x, y, s, "T", TIP_SIZE, "tip")
            y += TIP_LEAD
        units.append(tip)
        wr.y = box.y1 + 10
    wr.doc.set_metadata({"title": TITLE, "creator": "Microsoft® Publisher for Microsoft 365",
                         "producer": "Microsoft® Publisher for Microsoft 365"})
    wr.doc.subset_fonts()
    data = wr.doc.tobytes(garbage=3, deflate=True)
    return data, {"title": TITLE, "units": units}


if __name__ == "__main__":
    for v in "ab":
        data, truth = build(v)
        (HERE / f"var_{v}.pdf").write_bytes(data)
        (HERE / f"var_{v}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
        print(v, len(data))
