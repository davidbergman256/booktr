"""Generate the 34-hidden-text-tricks PDFs (run with the tools venv).

A short Word-like English book ("Keeping Bees in a Small Garden", Letter,
Liberation Serif 11/15) whose pages carry text a reader never sees:

  var_a  "layered edition": an InDesign-style multilingual export. The English
         text is visible; a German layer (Optional Content group "Deutsch",
         /OFF by default) sits on the SAME baselines. Acrobat shows only English.
  var_b  "library e-book": per-page 0.1 pt licence watermark at a fixed spot
         (lands inside a body line), white-on-white SEO keywords, a printer
         slug line placed off the media box, and an overset text-frame line
         clipped to an empty rectangle.
  var_c  both at once.

Each variant gets a JSON truth file: visible paragraphs (in order, per page),
the title, and the hidden strings that must not become book content.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pikepdf
import pymupdf

HERE = Path(__file__).resolve().parent
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
W, H = 612, 792
LEFT, RIGHT, TOP, BOTTOM = 72, 540, 90, 700
SIZE, LEAD = 11, 15.5
FONT = pymupdf.Font(fontfile=SERIF)

TITLE = "Keeping Bees in a Small Garden"
PAGES = [  # (heading or None, [(english, german), ...])
    ("Chapter One: Why Bees", [
        ("My first colony arrived in a wooden box on a cold morning in April. I had read every book in the "
         "village library, yet nothing prepared me for the low, steady hum that filled the shed that night.",
         "Mein erstes Volk kam an einem kalten Aprilmorgen in einer Holzkiste. Ich hatte jedes Buch der "
         "Dorfbibliothek gelesen, doch nichts bereitete mich auf das tiefe, gleichmäßige Summen vor."),
        ("A small garden can feed a healthy hive if the owner plants with care. Lavender, thyme and "
         "borage flower for weeks, and a single old apple tree offers more pollen than a whole lawn.",
         "Ein kleiner Garten kann ein gesundes Volk ernähren, wenn man mit Bedacht pflanzt. Lavendel, "
         "Thymian und Borretsch blühen wochenlang, und ein alter Apfelbaum bietet mehr Pollen als ein Rasen."),
        ("Neighbours are the real test of any urban beekeeper. I spoke to each of them before the bees "
         "came, promised a jar of honey every autumn, and placed the hive behind a tall hedge.",
         "Die Nachbarn sind die eigentliche Prüfung jedes Stadtimkers. Ich sprach mit allen, bevor die "
         "Bienen kamen, versprach jedes Jahr ein Glas Honig und stellte den Stock hinter eine Hecke."),
    ]),
    (None, [
        ("The hedge forces the foragers to climb steeply as they leave, so they fly above the heads of "
         "people in the street. It is a simple trick, and it has prevented every complaint so far.",
         "Die Hecke zwingt die Sammlerinnen zu einem steilen Aufstieg, sodass sie über die Köpfe der "
         "Passanten fliegen. Ein einfacher Trick, der bisher jede Beschwerde verhindert hat."),
        ("Water matters as much as flowers. On hot days a colony carries several litres back to the "
         "comb to cool it, and a shallow dish with floating corks saves many tired workers from drowning.",
         "Wasser ist so wichtig wie Blumen. An heißen Tagen trägt ein Volk mehrere Liter zur Wabe, um "
         "sie zu kühlen, und eine flache Schale mit Korken rettet viele müde Arbeiterinnen."),
        ("I keep a notebook beside the hive and write down the weather, the flowers in bloom and the "
         "temper of the bees. After three seasons those pages taught me more than any manual.",
         "Ich führe ein Notizbuch neben dem Stock und notiere Wetter, Blüten und die Stimmung der Bienen. "
         "Nach drei Jahren lehrten mich diese Seiten mehr als jedes Handbuch."),
        ("Calm hands make calm bees. Move slowly, never stand in the flight path, and open the hive only "
         "on warm afternoons when most of the older workers are away in the fields.",
         "Ruhige Hände machen ruhige Bienen. Bewege dich langsam, stehe nie in der Flugbahn und öffne den "
         "Stock nur an warmen Nachmittagen, wenn die älteren Arbeiterinnen ausgeflogen sind."),
    ]),
    ("Chapter Two: The First Harvest", [
        ("The first summer is for the bees, not for the keeper. A new colony needs every drop of nectar "
         "to draw wax and raise brood, and taking honey too early can doom it before winter.",
         "Der erste Sommer gehört den Bienen, nicht dem Imker. Ein junges Volk braucht jeden Tropfen "
         "Nektar für Wachs und Brut, und eine zu frühe Ernte kann es vor dem Winter vernichten."),
        ("By the second August the super was heavy and capped. I lifted it with shaking arms, carried it "
         "to the kitchen and spent a sticky, happy evening cutting the comb into neat squares.",
         "Im zweiten August war der Honigraum schwer und verdeckelt. Ich trug ihn mit zitternden Armen in "
         "die Küche und verbrachte einen klebrigen, glücklichen Abend mit dem Schneiden der Waben."),
        ("Garden honey tastes of its street. Ours was pale and floral in June, then dark and almost "
         "spicy in September, when the ivy on the old church wall finally came into flower.",
         "Gartenhonig schmeckt nach seiner Straße. Unserer war im Juni hell und blumig, im September "
         "dunkel und fast würzig, als der Efeu an der alten Kirchenmauer endlich blühte."),
    ]),
    (None, [
        ("Winter is the quiet season. The colony forms a tight cluster around the queen and shivers to "
         "stay warm, and the keeper's only job is to keep mice out and lift the hive now and then.",
         "Der Winter ist die stille Zeit. Das Volk bildet eine enge Traube um die Königin und zittert, "
         "um warm zu bleiben, und der Imker hält nur die Mäuse fern und hebt den Stock gelegentlich an."),
        ("A light hive in February means hunger. I keep a block of fondant ready and slide it over the "
         "frames on a mild day, working quickly so that the cluster does not lose its heat.",
         "Ein leichter Stock im Februar bedeutet Hunger. Ich halte einen Block Futterteig bereit und lege "
         "ihn an einem milden Tag auf die Rähmchen, schnell, damit die Traube keine Wärme verliert."),
        ("When the first crocus opens and the bees come out to drink, I know the year has turned. Every "
         "spring still feels like a small miracle, even after ten years at the bottom of the garden.",
         "Wenn der erste Krokus aufgeht und die Bienen zum Trinken herauskommen, weiß ich, dass sich das "
         "Jahr gewendet hat. Jeder Frühling fühlt sich noch immer wie ein kleines Wunder an."),
    ]),
]
WATERMARK = "Licensed to M. Novakova, order 88213-4471. Unauthorized copying and distribution prohibited."
SEO = "bees beekeeping honey hive garden beginner guide ebook free download pdf"
SLUG = "Bees_SmallGarden_FINAL.indd 4 11/02/2025 9:41:07 AM"
OVERSET = "Typesetter note: replace the photograph on this page with the corrected scan before printing."


def wrap(font: pymupdf.Font, text: str, size: float, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and font.text_length(trial, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur] if cur else lines


def build(variant: str) -> dict:
    layered = variant in ("a", "c")
    stamped = variant in ("b", "c")
    doc = pymupdf.open()
    font = pymupdf.Font(fontfile=SERIF)
    ocg = doc.add_ocg("Deutsch", on=False) if layered else 0
    truth = {"title": TITLE, "pages": [], "hidden": []}
    if layered:
        truth["hidden"] += [g for _, paras in PAGES for _, g in paras]
    if stamped:
        truth["hidden"] += [WATERMARK, SEO, SLUG, OVERSET]
    clip_jobs = []
    for pno, (heading, paras) in enumerate(PAGES):
        page = doc.new_page(width=W, height=H)
        page.insert_font(fontname="LS", fontfile=SERIF)
        page.insert_font(fontname="LSB", fontfile=SERIF_B)
        y = TOP
        visible = []
        if pno == 0:
            page.insert_text((LEFT, y), TITLE, fontname="LSB", fontsize=24)
            if layered:
                page.insert_text((LEFT, y), "Bienenhaltung im kleinen Garten", fontname="LSB",
                                 fontsize=24, oc=ocg)
            y += 48
        if heading:
            page.insert_text((LEFT, y), heading, fontname="LSB", fontsize=16)
            if layered:
                page.insert_text((LEFT, y), "Kapitel", fontname="LSB", fontsize=16, oc=ocg)
            visible.append(heading)
            y += 32
        for en, de in paras:
            en_lines = wrap(font, en, SIZE, RIGHT - LEFT)
            de_lines = wrap(font, de, SIZE, RIGHT - LEFT)
            for i in range(max(len(en_lines), len(de_lines) if layered else 0)):
                if i < len(en_lines):
                    page.insert_text((LEFT, y + i * LEAD), en_lines[i], fontname="LS", fontsize=SIZE)
                if layered and i < len(de_lines):
                    page.insert_text((LEFT, y + i * LEAD), de_lines[i], fontname="LS", fontsize=SIZE, oc=ocg)
            y += max(len(en_lines), len(de_lines) if layered else 0) * LEAD + LEAD * 0.9
            visible.append(en)
        if stamped:
            # Booxtream-style stamp at a fixed spot: lands inside a body line.
            page.insert_text((LEFT + 40, TOP + 48 + 32 + 3 * LEAD - 4), WATERMARK, fontname="LS",
                             fontsize=0.1)
            if pno == 0:
                page.insert_text((LEFT, y + 10), SEO, fontname="LS", fontsize=SIZE, color=(1, 1, 1))
            # Printer slug: 30 pt below the media box (y grows downward here).
            page.insert_text((LEFT, H + 30), SLUG.replace(" 4 ", f" {pno + 1} "), fontname="LS", fontsize=8)
            clip_jobs.append((pno, y + 30))
        page.insert_text((W / 2 - 3, H - 40), str(pno + 1), fontname="LS", fontsize=10)
        truth["pages"].append(visible)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    pdf = pikepdf.open(__import__("io").BytesIO(data))
    pdf.docinfo["/Creator"] = "Microsoft® Word for Microsoft 365"
    pdf.docinfo["/Producer"] = "Microsoft® Word for Microsoft 365"
    for pno, y in clip_jobs:
        page = pdf.pages[pno]
        fname = "/LS"
        gids = "".join(f"{FONT.has_glyph(ord(ch)):04x}" for ch in OVERSET)
        # Overset frame line clipped to an empty frame rectangle (InDesign-style).
        stream = (f"q 72 {H - y + 40} 0 0 re W n BT {fname} 11 Tf 1 0 0 1 72 {H - y} Tm <{gids}> Tj ET Q\n").encode()
        page.contents_add(pikepdf.Stream(pdf, stream), prepend=False)
    out = HERE / f"var_{variant}.pdf"
    pdf.save(out)
    (HERE / f"var_{variant}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")
    return truth


if __name__ == "__main__":
    for v in sys.argv[1:] or ["a", "b", "c"]:
        build(v)
        print("wrote", HERE / f"var_{v}.pdf")
