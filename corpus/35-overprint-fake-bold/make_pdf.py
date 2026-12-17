"""Generate the 35-overprint-fake-bold PDFs (run with the tools venv).

A short English book ("The Lighthouse Keeper's Garden", Letter, Liberation
Serif 11/15.5) typeset the way cheap DTP tools, old print drivers and Word
WordArt fake emphasis: by drawing the same glyphs twice.

  var_a  "fake bold headings": title page title + every chapter heading and
         a bold lead-in phrase at the start of some paragraphs are drawn twice,
         the second copy shifted 0.3 pt right (a regular-only font "made bold").
         The title also has a grey drop shadow (copy at +1.5/+1.5 pt).
  var_b  "printer double-strike": EVERY line of the book (title, headings,
         body) is drawn twice with a 0.3 pt horizontal offset, as an old
         "simulate bold" print driver does for a whole bold document.
  var_c  "drop shadows": headings and a pull quote are preceded by a grey
         shadow copy 2.2 pt right / 2.2 pt down (a separate text object behind
         the black text), plus var_a's 0.3 pt fake-bold headings.

Each variant gets a JSON truth file listing the visible units in reading order.
"""
from __future__ import annotations

import json
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
W, H = 612, 792
LEFT, RIGHT, TOP, BOTTOM = 72, 540, 96, 700
SIZE, LEAD = 11, 15.5
FONT = pymupdf.Font(fontfile=SERIF)

TITLE = "The Lighthouse Keeper's Garden"
SUBTITLE = "Notes from a Windy Island"
CHAPTERS = [
    ("Chapter One: Salt and Stone", [
        ("Arrival.", "I came to the island in late March, when the ferry still ran only twice a week and "
         "the harbour smelled of tar and cold seaweed. The old keeper met me at the jetty with a wheelbarrow "
         "for my suitcase and a sack of seed potatoes for the garden."),
        (None, "The garden lay in the lee of the lighthouse wall, a narrow strip of thin soil between two "
         "granite outcrops. Nothing taller than a cabbage had grown there for years, because the wind "
         "flattened every stem that dared to rise above the stones."),
        ("First lesson.", "Shelter comes before seed. We spent the whole of April building low walls from "
         "loose stones and weaving hurdles from willow cut in the marsh below the cliffs."),
    ]),
    ("Chapter Two: The Willow Hurdles", [
        (None, "A hurdle is a simple thing: a row of upright stakes with thin rods woven between them. "
         "It slows the wind without stopping it, and that is exactly what young plants need on an exposed "
         "coast, where a solid fence would only create a violent eddy behind it."),
        ("A warning.", "Never cut willow when the sap is rising fast. The rods split as you bend them, and "
         "a split rod snaps in the first winter gale, leaving a hole the wind will find at once."),
        (None, "By the middle of May the potatoes had broken the surface in neat green rows, and the keeper "
         "admitted, with some reluctance, that the walls had been worth the trouble after all."),
    ]),
    ("Chapter Three: Seaweed and Ash", [
        (None, "There is no compost heap on a rock in the sea, but there is seaweed in endless supply after "
         "every storm. We carried it up from the shingle in baskets and laid it thickly between the rows, "
         "where it rotted down into a dark and crumbly mulch."),
        ("Ash from the stove.", "Wood ash sweetens sour ground and feeds the roots with potash. We kept "
         "it dry in an old tin bath and scattered a handful around each currant bush in the autumn."),
        (None, "By the end of the first summer the strip of thin soil had become a real garden, with beans "
         "climbing the hurdles and marigolds glowing against the grey stones of the wall."),
    ]),
]
PULL_QUOTE = "Shelter comes before seed, and patience before everything."


def lines_for(text: str, first_indent: float, lead_in: str | None):
    """Greedy line breaking; returns [(x, words_string, lead_in_part_or_None)]."""
    words = ((lead_in + " ") if lead_in else "").split() + text.split()
    out, cur, x0 = [], [], LEFT + first_indent
    for w in words:
        trial = " ".join(cur + [w])
        if cur and x0 + FONT.text_length(trial, SIZE) > RIGHT:
            out.append((x0, " ".join(cur)))
            cur, x0 = [w], LEFT
        else:
            cur.append(w)
    out.append((x0, " ".join(cur)))
    return out


class Writer:
    def __init__(self, variant: str):
        self.v = variant
        self.doc = pymupdf.open()
        self.page = None
        self.y = 0
        self.pno = 0

    def new_page(self):
        self.page = self.doc.new_page(width=W, height=H)
        self.page.insert_font(fontname="LS", fontfile=SERIF)
        self.pno += 1
        self.y = TOP
        if self.pno > 1:
            self.text(W / 2 - 4, 762, str(self.pno), 9, double=False)  # Word-like footer folio

    def text(self, x, y, s, size, *, double=None, shadow=0.0, gray=0.0):
        if double is None:
            double = self.v == "b"
        if shadow:
            self.page.insert_text((x + shadow, y + shadow), s, fontname="LS", fontsize=size,
                                  color=(.62, .62, .62))
        self.page.insert_text((x, y), s, fontname="LS", fontsize=size, color=(gray, gray, gray))
        if double:
            self.page.insert_text((x + .3, y), s, fontname="LS", fontsize=size, color=(gray, gray, gray))

    def ensure(self, need):
        if self.page is None or self.y + need > BOTTOM:
            self.new_page()


def build(variant: str) -> tuple[bytes, dict]:
    wr = Writer(variant)
    units = []
    # title page
    wr.new_page()
    tsize = 28
    tw = FONT.text_length(TITLE, tsize)
    wr.text((W - tw) / 2, 300, TITLE, tsize, double=True, shadow=1.5)
    sw = FONT.text_length(SUBTITLE, 16)
    wr.text((W - sw) / 2, 340, SUBTITLE, 16, double=variant != "a")
    units += [TITLE, SUBTITLE]
    head_shadow = 2.2 if variant == "c" else 0.0
    for ci, (heading, paras) in enumerate(CHAPTERS):
        wr.new_page()
        wr.y = TOP + 40
        wr.text(LEFT, wr.y, heading, 18, double=True, shadow=head_shadow)
        units.append(heading)
        wr.y += 40
        for pi, (lead, body) in enumerate(paras):
            lines = lines_for(body, 0 if pi == 0 else 18, lead)
            wr.ensure(len(lines) * LEAD)
            for li, (x, s) in enumerate(lines):
                wr.text(x, wr.y, s, SIZE)
                if li == 0 and lead and variant != "b":
                    # overprint just the lead-in words: fake bold run inside the line
                    wr.page.insert_text((x + .3, wr.y), lead, fontname="LS", fontsize=SIZE)
                wr.y += LEAD
            wr.y += 6
            units.append(((lead + " ") if lead else "") + body)
            if variant == "c" and ci == 0 and pi == 0:
                wr.y += 10
                qw = FONT.text_length(PULL_QUOTE, 13)
                wr.text((W - qw) / 2, wr.y, PULL_QUOTE, 13, shadow=2.2)
                units.append(PULL_QUOTE)
                wr.y += 30
    wr.doc.set_metadata({"title": TITLE, "creator": "Serif PagePlus X9", "producer": "PagePlus PDF export"})
    data = wr.doc.tobytes(garbage=3, deflate=True)
    return data, {"title": TITLE, "units": units}


if __name__ == "__main__":
    for v in "abc":
        data, truth = build(v)
        (HERE / f"var_{v}.pdf").write_bytes(data)
        (HERE / f"var_{v}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
        print(v, len(data))
