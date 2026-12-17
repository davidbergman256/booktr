"""Generate the FA03 sidebar / pull-quote / margin-note PDFs (Word-like layout).

A Word 2016 "Save as PDF" style A4 chapter in Carlito (Calibri metrics):
body 11 pt with Word's default 1.08 multiple spacing (~14.5 pt pitch), and a
text box set beside it in a different size whose own pitch (~11 pt) lets
its baselines interleave with -- and every few lines nearly coincide with --
the body's baselines. Text is real (embedded subset TrueType, ToUnicode).

Variants (python gen.py writes all, plus truth_<v>.json):
  right.pdf  shaded "Did you know?" text box in the right part of the page
             (body measure ~60% of the text width);
  left.pdf   textbook margin glossary notes in the left margin, 8.5 pt;
  quote.pdf  a 15 pt italic pull quote in a box at the right edge of the
             body with the body wrapping around it (narrower lines beside it).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from reportlab.lib.colors import Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/crosextra/"
for name, file in (("Carlito", "Carlito-Regular.ttf"), ("Carlito-Bold", "Carlito-Bold.ttf"),
                   ("Carlito-Italic", "Carlito-Italic.ttf"), ("Caladea-Italic", "Caladea-Italic.ttf")):
    pdfmetrics.registerFont(TTFont(name, FONTS + file))

W, H = 595.28, 841.89
LEFT, RIGHT, TOP = 72.0, W - 72.0, 72.0
BODY, BODY_PITCH = 11.0, 14.5

TITLE = "Chapter 4: Keeping Bees in the City"
BODY_PARAS = [
    ["Rooftop Hives",
     "A generation ago, the idea of keeping honeybees on the roof of an apartment building would have "
     "struck most people as eccentric. Today hives sit on hotels, libraries, fire stations and school "
     "gardens in dozens of large cities, and their keepers swap advice about wind, shade and neighbours "
     "the way farmers once compared notes about rain.",
     "The first lesson most urban beekeepers learn is that a roof is a harsh place. Summer sun bakes the "
     "tar paper, gusts funnel between towers, and the nearest water may be a puddle on a ventilation "
     "unit. A hive that thrives in a sheltered backyard can struggle badly two hundred feet above it.",
     "Experienced keepers therefore start by walking the site at different hours. They note where the "
     "afternoon shadow falls, which corner stays calm when the wind picks up, and how a heavy box of "
     "honey frames will be carried down the stairs at the end of August.",
     "Weight matters more than beginners expect. A full honey super can weigh as much as a suitcase "
     "packed for a long holiday, and building managers rightly ask whether the roof was designed to "
     "carry several of them in a row next to a parapet."],
    ["Forage in a Concrete Landscape",
     "It seems natural to assume that bees in a city must go hungry. In practice the opposite is often "
     "true: street trees, balcony planters, cemeteries, railway embankments and neglected lots offer a "
     "long and varied season of flowers that many farmed landscapes can no longer match.",
     "Lime trees along the avenues bloom in early summer and can supply a large share of a colony's "
     "honey in just a few weeks. Later the bees turn to ivy, buddleia and the weeds that colonise every "
     "crack in the pavement, which the gardeners of the city rarely bother to remove.",
     "The real limit is not the amount of food but the number of hives sharing it. When a city becomes "
     "fashionable for beekeeping, colonies multiply faster than the flowers, and wild bees that forage "
     "over much shorter distances may find the best patches already stripped bare.",
     "Responsible keepers therefore count the hives within a mile of their own before adding another, "
     "and many now spend as much effort planting flowers as they do inspecting frames."],
    ["Living With the Neighbours",
     "Most complaints about city bees have little to do with stings. Neighbours object to spots of "
     "yellow droppings on freshly washed cars, to bees drinking from a paddling pool, or simply to the "
     "sight of a dark cloud during a swarm in late spring.",
     "A small shallow water dish placed beside the hive early in the year teaches the foragers where to "
     "drink before they discover the pool next door. Habits formed in March tend to last all season, "
     "so the timing of this simple step matters more than its cost.",
     "Swarms are harder to prevent, but regular inspections and splitting strong colonies in May keep "
     "most of them at home. When one does escape, a keeper who answers the phone quickly and collects "
     "the cluster calmly usually turns a frightened neighbour into a curious one.",
     "Above all, the keepers who last are the ones who share. A jar of honey labelled with the name of "
     "the street does more for good relations than any amount of explanation about pollination."],
]
SIDEBARS = [
    ["Did you know?",
     "A strong colony in high summer may contain fifty thousand workers, yet almost all of them were "
     "born within the previous six weeks.",
     "Foragers in a city often fly two or three miles to reach a single flowering avenue of lime trees."],
    ["Safety first",
     "Always light the smoker before opening the hive, and keep a clear path to the roof door in case "
     "you need to leave quickly.",
     "Check with the building insurer before the first colony arrives on the roof."],
    ["A note on honey",
     "City honey is usually darker and more strongly flavoured than honey from farmland, because it "
     "comes from so many different plants.",
     "Tests in several cities have found it no more polluted than rural honey."],
]
GLOSSARY = [
    [("super", "A box of frames placed above the brood nest where bees store surplus honey."),
     ("parapet", "A low wall along the edge of a roof, often the only windbreak there.")],
    [("forage", "The nectar and pollen that bees collect from flowers within flying range."),
     ("lime tree", "The linden, a common street tree whose flowers yield pale honey.")],
    [("swarm", "Half a colony leaving with the old queen to found a new nest elsewhere."),
     ("brood", "The eggs, larvae and pupae of the colony, kept warm at the centre of the hive.")],
]
QUOTES = [
    "\u201cA roof is a harsh place for a hive, and the keeper must learn it hour by hour.\u201d",
    "\u201cThe real limit is not the amount of food but the number of hives sharing it.\u201d",
    "\u201cA jar of honey labelled with the street does more than any explanation.\u201d",
]


def wrap(text: str, font: str, size: float, width) -> list[str]:
    """Greedy wrap; ``width`` may be a function of the line index."""
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        limit = width(len(lines)) if callable(width) else width
        if current and pdfmetrics.stringWidth(trial, font, size) > limit:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


def draw_lines(c, lines, x, y, font, size, pitch, xs=None):
    c.setFont(font, size)
    for n, line in enumerate(lines):
        c.drawString(xs(n) if xs else x, y - n * pitch, line)
    return y - len(lines) * pitch


def page_body(c, page_no, sections, width_of):
    """Draw body text from the top; width_of(y) -> (x0, measure) for a baseline y (PDF coords)."""
    y = H - TOP - BODY
    if page_no == 0:
        c.setFont("Carlito-Bold", 20)
        c.drawString(LEFT, y - 6, TITLE)
        y -= 40
    heading, *paras = sections
    c.setFont("Carlito-Bold", 13)
    c.drawString(LEFT, y, heading)
    y -= 13 * 1.22 * 1.08 + 4
    for para in paras:
        words = para.split()
        current = ""
        c.setFont("Carlito", BODY)
        while words:
            x0, measure = width_of(y)
            trial = f"{current} {words[0]}".strip()
            if current and pdfmetrics.stringWidth(trial, "Carlito", BODY) > measure:
                c.drawString(x0, y, current)
                y -= BODY_PITCH
                current = ""
                continue
            current = trial
            words.pop(0)
        x0, _ = width_of(y)
        c.drawString(x0, y, current)
        y -= BODY_PITCH + 8  # Word: 8 pt space after paragraph
    # folio
    c.setFont("Carlito", 9)
    c.drawCentredString(W / 2, 40, str(page_no + 1))
    return y


def build(variant: str) -> dict:
    out = HERE / f"{variant}.pdf"
    c = canvas.Canvas(str(out), pagesize=(W, H))
    c.setTitle("Keeping Bees in the City")
    c.setAuthor("J. Marsh")
    c.setCreator("Microsoft\u00ae Word 2016")
    c.setProducer("Microsoft\u00ae Word 2016")
    truth = {"variant": variant, "title": TITLE, "headings": [], "paragraphs": [], "boxes": []}
    for page_no, sections in enumerate(BODY_PARAS):
        truth["headings"].append(sections[0])
        truth["paragraphs"].extend(sections[1:])
        if variant == "right":
            gap, box_w = 14.0, 150.0
            box_x = RIGHT - box_w
            body_w = box_x - gap - LEFT
            page_body(c, page_no, sections, lambda y: (LEFT, body_w))
            head, *texts = SIDEBARS[page_no]
            top = H - TOP - (70 if page_no == 0 else 30)
            pad, size, pitch = 7.0, 9.0, 9 * 1.22
            inner = box_w - 2 * pad
            wrapped = [wrap(t, "Carlito", size, inner) for t in texts]
            height = pad * 2 + 12 + sum(len(w) * pitch + 5 for w in wrapped)
            c.setFillColor(Color(.86, .91, .96))
            c.rect(box_x, top - height, box_w, height, stroke=0, fill=1)
            c.setFillColor(Color(0, 0, 0))
            y = top - pad - 9
            c.setFont("Carlito-Bold", 10)
            c.drawString(box_x + pad, y, head)
            y -= 13.5
            for w in wrapped:
                y = draw_lines(c, w, box_x + pad, y, "Carlito", size, pitch) - 5
            truth["boxes"].append(head)
            truth["boxes"].extend(texts)
        elif variant == "left":
            note_w, gap = 110.0, 16.0
            body_x = LEFT + note_w + gap - 30
            note_x = LEFT - 30
            page_body(c, page_no, sections, lambda y: (body_x, RIGHT - body_x))
            y = H - TOP - (90 if page_no == 0 else 45)
            size, pitch = 8.5, 8.5 * 1.22
            for term, gloss in GLOSSARY[page_no]:
                text = f"{term}: {gloss}"
                lines = wrap(text, "Carlito-Italic", size, note_w)
                y = draw_lines(c, lines, note_x, y, "Carlito-Italic", size, pitch) - 40
                truth["boxes"].append(text)
        else:  # quote
            box_w, gap = 165.0, 12.0
            box_x = RIGHT - box_w
            size, pitch = 15.0, 15 * 1.22
            lines = wrap(QUOTES[page_no], "Caladea-Italic", size, box_w - 10)
            top = H - TOP - (150 if page_no == 0 else 110)
            bottom = top - len(lines) * pitch - 10
            page_body(c, page_no, sections,
                      lambda y: (LEFT, (box_x - gap - LEFT) if bottom - 4 < y < top + BODY + 4 else RIGHT - LEFT))
            c.setStrokeColor(Color(.6, .45, .1))
            c.setLineWidth(1.5)
            c.line(box_x, top + 6, RIGHT, top + 6)
            c.line(box_x, bottom, RIGHT, bottom)
            c.setFillColor(Color(.45, .3, .05))
            draw_lines(c, lines, box_x + 5, top - size + 2, "Caladea-Italic", size, pitch)
            c.setFillColor(Color(0, 0, 0))
            truth["boxes"].append(QUOTES[page_no])
        c.showPage()
    c.save()
    (HERE / f"truth_{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    return truth


if __name__ == "__main__":
    for v in sys.argv[1:] or ["right", "left", "quote"]:
        build(v)
        print("wrote", v)
