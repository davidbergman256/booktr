"""Generate the FB02-optional-content-hidden-layers PDFs (run with the tools venv).

A short InDesign-style English field guide ("Birds of the Kitchen Garden",
Letter, Liberation Serif 11/15.5) exported with Acrobat layers. Everything a
reader sees in Acrobat / Edge / Chrome is a plain English book with two
labelled figures. The file also carries content no viewer shows:

  var_a  "Acrobat layer properties": a German translation layer "Deutsch" on
         the SAME baselines whose /D default state is ON, but whose Acrobat
         Layer Properties say "Visibility: Never visible / Print: Never prints"
         (/Usage /View /ViewState /OFF + /Print /PrintState /OFF, applied by
         the /D /AS auto-state array). Acrobat, PDFium (Chrome/Edge) and MuPDF
         all hide it. The same layer also holds a German-labelled copy of each
         figure placed exactly over the English figure.
  var_b  "hidden picture layers": German layer simply /OFF in /D (text and
         German figures), plus an /OFF "Original scan 1987" layer: a
         page-sized greyscale scan of the old edition under the re-typeset
         text on pages 3-5 (the publisher keeps it for proofreading).
  var_c  everything: var_a's never-visible German layer, var_b's /OFF scan
         layer, and a print-only "Review copy" watermark layer
         (View OFF, Print ON via /AS).

Each variant gets a JSON truth file: visible headings/paragraphs per page,
hidden strings, and 16x16 grey thumbnails of the visible / hidden pictures.
"""
from __future__ import annotations

import io
import json
import random
import sys
from pathlib import Path

import pikepdf
import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SANS = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
W, H = 612, 792
LEFT, RIGHT, TOP = 72, 540, 90
SIZE, LEAD = 11, 15.5
FONT = pymupdf.Font(fontfile=SERIF)

TITLE = ("Birds of the Kitchen Garden", "Vögel im Küchengarten")
# Per page: (heading pair or None, [ (english, german) | ("FIG", n) ])
PAGES = [
    (("Chapter One: Early Visitors", "Erstes Kapitel: Frühe Gäste"), [
        ("Every kitchen garden has its regulars. Long before the first lettuce is ready, a robin will have "
         "claimed the vegetable beds and followed the spade along every row in search of worms.",
         "Jeder Küchengarten hat seine Stammgäste. Lange bevor der erste Salat reif ist, hat ein Rotkehlchen "
         "die Beete erobert und folgt dem Spaten auf der Suche nach Würmern durch jede Reihe."),
        ("This little book describes the birds you are most likely to meet among the cabbages, how to tell "
         "them apart, and what each of them does for the gardener in return for a little patience.",
         "Dieses kleine Buch beschreibt die Vögel, denen man zwischen den Kohlköpfen am ehesten begegnet, "
         "wie man sie unterscheidet und was jeder von ihnen für den geduldigen Gärtner tut."),
        ("Watch quietly for a few minutes after you have turned the soil. The birds learn your habits "
         "far faster than you learn theirs, and by June they will wait for you at the gate.",
         "Beobachte einige Minuten still, nachdem du die Erde umgegraben hast. Die Vögel lernen deine "
         "Gewohnheiten viel schneller als du ihre, und im Juni warten sie schon am Tor auf dich."),
    ]),
    (None, [
        ("The robin is easy to recognise by its orange breast, but its manners matter more. It is fiercely "
         "territorial and will chase away any rival that dares to land on its chosen fence post.",
         "Das Rotkehlchen erkennt man leicht an seiner orangefarbenen Brust, doch sein Benehmen zählt mehr. "
         "Es verteidigt sein Revier und vertreibt jeden Rivalen von seinem Zaunpfahl."),
        ("FIG", 1),
        ("Notice the thin, straight beak. It is a tool for picking insects and grubs from loose earth, "
         "which is why the robin stays so close to anyone who is digging.",
         "Beachte den dünnen, geraden Schnabel. Er dient dazu, Insekten und Larven aus lockerer Erde zu "
         "picken, weshalb das Rotkehlchen jedem so nahe bleibt, der gräbt."),
    ]),
    (("Chapter Two: The Seed Eaters", "Zweites Kapitel: Die Körnerfresser"), [
        ("Finches arrive later in the season, when the first plants have run to seed. Goldfinches hang "
         "upside down from thistle heads and strip them clean in a matter of minutes.",
         "Finken kommen später im Jahr, wenn die ersten Pflanzen Samen tragen. Stieglitze hängen kopfüber "
         "an Distelköpfen und leeren sie innerhalb weniger Minuten."),
        ("A gardener who leaves a corner of sunflowers standing through the autumn will be rewarded with "
         "flocks of them, bright as sparks against the grey October sky.",
         "Wer im Herbst eine Ecke mit Sonnenblumen stehen lässt, wird mit ganzen Schwärmen belohnt, "
         "leuchtend wie Funken vor dem grauen Oktoberhimmel."),
        ("Greenfinches are bolder and heavier. They visit feeders in pairs, quarrel noisily over the "
         "best perch, and leave a scatter of empty husks on the path below.",
         "Grünfinken sind kühner und schwerer. Sie besuchen Futterstellen paarweise, streiten laut um den "
         "besten Sitzplatz und hinterlassen leere Hülsen auf dem Weg."),
    ]),
    (None, [
        ("The finch beak is short and deep, built to crack seeds rather than to probe the soil. Compare it "
         "with the robin on the earlier page and the difference is plain at a glance.",
         "Der Finkenschnabel ist kurz und kräftig, gebaut zum Knacken von Samen und nicht zum Stochern im "
         "Boden. Vergleiche ihn mit dem Rotkehlchen auf der früheren Seite."),
        ("FIG", 2),
        ("Seed eaters do little harm to vegetables. They prefer weeds such as groundsel and chickweed, so "
         "in their own way they help to keep the beds tidy all through the summer.",
         "Körnerfresser schaden dem Gemüse kaum. Sie bevorzugen Unkräuter wie Kreuzkraut und Vogelmiere "
         "und helfen so auf ihre Weise, die Beete den ganzen Sommer sauber zu halten."),
    ]),
    (None, [
        ("Winter is when the garden needs its birds most and they need the garden. Hang fat balls away "
         "from the shed roof, where cats like to wait, and keep the water dish free of ice.",
         "Im Winter braucht der Garten seine Vögel am meisten und sie den Garten. Hänge Meisenknödel fern "
         "vom Schuppendach auf, wo Katzen lauern, und halte die Wasserschale eisfrei."),
        ("By the time the days lengthen again, the same robin will be singing from the same post. Few "
         "neighbours are as faithful, and none of them work as hard for so little reward.",
         "Wenn die Tage wieder länger werden, singt dasselbe Rotkehlchen vom selben Pfahl. Kaum ein Nachbar "
         "ist so treu, und keiner arbeitet so hart für so wenig Lohn."),
    ]),
]
FIGURES = {
    1: (("Figure 1. Parts of a robin", ["beak", "eye", "breast", "wing", "tail"]),
        ("Abbildung 1. Körperteile eines Rotkehlchens", ["Schnabel", "Auge", "Brust", "Flügel", "Schwanz"])),
    2: (("Figure 2. Parts of a goldfinch", ["beak", "crown", "throat", "wing bar", "tail"]),
        ("Abbildung 2. Körperteile eines Stieglitzes", ["Schnabel", "Scheitel", "Kehle", "Flügelbinde", "Schwanz"])),
}
WATERMARK = "Review copy for booksellers. Not for resale. Printed copies must carry this notice."
SCAN_PAGES = (2, 3, 4)  # zero-based pages that carry the hidden "Original scan 1987" layer


def wrap(font, text: str, size: float, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and font.text_length(trial, size) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + [cur] if cur else lines


def figure_png(number: int, labels: list[str], accent) -> bytes:
    """A two-colour labelled bird diagram (what a field guide would place)."""
    img = Image.new("RGB", (900, 520), (250, 248, 240))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(SANS, 30)
    body = (330, 170, 640, 380) if number == 1 else (320, 190, 600, 370)
    d.ellipse(body, fill=(150, 120, 90), outline=(40, 30, 20), width=4)
    d.ellipse((560, 120, 700, 250), fill=(160, 130, 95), outline=(40, 30, 20), width=4)
    if number == 1:
        d.polygon([(700, 180), (790, 190), (700, 200)], fill=(60, 50, 40))
        d.ellipse((480, 230, 600, 360), fill=(230, 120, 40))
    else:
        d.polygon([(695, 170), (750, 190), (695, 215)], fill=(230, 200, 170), outline=(40, 30, 20))
        d.rectangle((400, 250, 520, 275), fill=(240, 210, 20))
        d.ellipse((585, 125, 650, 175), fill=(200, 30, 30))
    d.polygon([(340, 250), (190, 330), (210, 360), (350, 310)], fill=(90, 70, 50))
    d.ellipse((625, 160, 645, 180), fill=(0, 0, 0))
    anchors = [(760, 190), (635, 170), (540, 300), (430, 230), (220, 345)]
    spots = [(720, 60), (560, 40), (600, 440), (300, 80), (60, 420)]
    for (ax, ay), (sx, sy), label in zip(anchors, spots, labels):
        d.line((ax, ay, sx + 40, sy + 18), fill=(30, 30, 30), width=2)
        d.text((sx, sy), label, font=f, fill=accent)
    d.rectangle((4, 4, 895, 515), outline=accent, width=6)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def scan_jpeg(lines: list[str]) -> bytes:
    """A grey 150-dpi scan of the 1987 edition page (old typesetting)."""
    rnd = random.Random(len(lines))
    img = Image.new("L", (1275, 1650), 214)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(SERIF, 25)
    y = 210
    for line in lines:
        d.text((175, y), line, font=f, fill=40)
        y += 36
    for _ in range(4000):  # paper speckle
        x, yy = rnd.randrange(1275), rnd.randrange(1650)
        d.point((x, yy), fill=rnd.randrange(120, 200))
    img = img.rotate(0.6, fillcolor=214).filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=55)
    return buf.getvalue()


def thumb(data: bytes) -> list[int]:
    with Image.open(io.BytesIO(data)) as im:
        return list(im.convert("L").resize((16, 16)).tobytes())


def build(variant: str) -> dict:
    never_visible = variant in ("a", "c")  # D says ON, /AS usage says never visible
    scan_layer = variant in ("b", "c")
    watermark = variant == "c"
    doc = pymupdf.open()
    font = pymupdf.Font(fontfile=SERIF)
    en_ocg = doc.add_ocg("English", on=True)
    de_ocg = doc.add_ocg("Deutsch", on=never_visible)
    scan_ocg = doc.add_ocg("Original scan 1987", on=False) if scan_layer else 0
    wm_ocg = doc.add_ocg("Review copy", on=True) if watermark else 0
    truth = {"title": TITLE[0], "pages": [], "hidden": [], "visible_figures": [], "hidden_figures": [],
             "hidden_scans": []}
    for pno, (heading, items) in enumerate(PAGES):
        page = doc.new_page(width=W, height=H)
        page.insert_font(fontname="LS", fontfile=SERIF)
        page.insert_font(fontname="LSB", fontfile=SERIF_B)
        visible = []
        if scan_layer and pno in SCAN_PAGES:
            old = []
            for item in items:
                if item[0] != "FIG":
                    old += wrap(font, item[0], 12.5, RIGHT - LEFT) + [""]
            jpg = scan_jpeg(old)
            page.insert_image(page.rect, stream=jpg, oc=scan_ocg)
            truth["hidden_scans"].append(thumb(jpg))
        y = TOP
        if pno == 0:
            page.insert_text((LEFT, y), TITLE[0], fontname="LSB", fontsize=24, oc=en_ocg)
            page.insert_text((LEFT, y), TITLE[1], fontname="LSB", fontsize=24, oc=de_ocg)
            visible.append(TITLE[0])
            y += 48
        if heading:
            page.insert_text((LEFT, y), heading[0], fontname="LSB", fontsize=16, oc=en_ocg)
            page.insert_text((LEFT, y), heading[1], fontname="LSB", fontsize=16, oc=de_ocg)
            visible.append(heading[0])
            truth["hidden"].append(heading[1])
            y += 32
        for item in items:
            if item[0] == "FIG":
                (en_cap, en_lab), (de_cap, de_lab) = FIGURES[item[1]]
                rect = pymupdf.Rect(LEFT + 30, y, RIGHT - 30, y + (RIGHT - LEFT - 60) * 520 / 900)
                en_png = figure_png(item[1], en_lab, (20, 90, 40))
                de_png = figure_png(item[1], de_lab, (30, 40, 140))
                page.insert_image(rect, stream=en_png, oc=en_ocg)
                page.insert_image(rect, stream=de_png, oc=de_ocg)
                truth["visible_figures"].append(thumb(en_png))
                truth["hidden_figures"].append(thumb(de_png))
                y = rect.y1 + 16
                page.insert_text((LEFT + 30, y), en_cap, fontname="LS", fontsize=9.5, oc=en_ocg)
                page.insert_text((LEFT + 30, y), de_cap, fontname="LS", fontsize=9.5, oc=de_ocg)
                visible.append(en_cap)
                truth["hidden"].append(de_cap)
                y += 26
                continue
            en, de = item
            en_lines = wrap(font, en, SIZE, RIGHT - LEFT)
            de_lines = wrap(font, de, SIZE, RIGHT - LEFT)
            for i in range(max(len(en_lines), len(de_lines))):
                if i < len(en_lines):
                    page.insert_text((LEFT, y + i * LEAD), en_lines[i], fontname="LS", fontsize=SIZE, oc=en_ocg)
                if i < len(de_lines):
                    page.insert_text((LEFT, y + i * LEAD), de_lines[i], fontname="LS", fontsize=SIZE, oc=de_ocg)
            y += max(len(en_lines), len(de_lines)) * LEAD + LEAD * 0.9
            visible.append(en)
            truth["hidden"].append(de)
        if watermark:
            page.insert_text((LEFT, H - 62), WATERMARK, fontname="LS", fontsize=9, oc=wm_ocg)
        page.insert_text((W / 2 - 3, H - 40), str(pno + 1), fontname="LS", fontsize=10)
        truth["pages"].append(visible)
    if watermark:
        truth["hidden"].append(WATERMARK)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()

    pdf = pikepdf.open(io.BytesIO(data))
    pdf.docinfo["/Creator"] = "Adobe InDesign 18.5 (Windows)"
    pdf.docinfo["/Producer"] = "Adobe PDF Library 17.0"
    pdf.docinfo["/Title"] = TITLE[0]
    ocp = pdf.Root.OCProperties
    groups = {str(g.Name): g for g in ocp.OCGs}
    N = pikepdf.Name
    auto = []
    if never_visible:
        # Acrobat Layer Properties: Default state ON, Visibility "Never visible",
        # Print "Never prints".
        g = groups["Deutsch"]
        g.Usage = pikepdf.Dictionary(View=pikepdf.Dictionary(ViewState=N.OFF),
                                     Print=pikepdf.Dictionary(PrintState=N.OFF),
                                     Language=pikepdf.Dictionary(Lang=pikepdf.String("de-DE"), Preferred=N.ON))
        auto.append(g)
    if watermark:
        g = groups["Review copy"]
        g.Usage = pikepdf.Dictionary(View=pikepdf.Dictionary(ViewState=N.OFF),
                                     Print=pikepdf.Dictionary(PrintState=N.ON),
                                     PageElement=pikepdf.Dictionary(Subtype=N.W))
        auto.append(g)
    for g in groups.values():
        g.Intent = pikepdf.Array([N.View, N.Design])
    if auto:
        ocp.D.AS = pikepdf.Array([
            pikepdf.Dictionary(Event=N.View, Category=pikepdf.Array([N.View]), OCGs=pikepdf.Array(auto)),
            pikepdf.Dictionary(Event=N.Print, Category=pikepdf.Array([N.Print]), OCGs=pikepdf.Array(auto)),
        ])
    ocp.D.Name = pikepdf.String("Layers")
    ocp.D.ListMode = N.AllPages
    out = HERE / f"var_{variant}.pdf"
    pdf.save(out, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
    (HERE / f"var_{variant}.json").write_text(json.dumps(truth, ensure_ascii=False), "utf-8")
    return truth


if __name__ == "__main__":
    for v in sys.argv[1:] or ["a", "b", "c"]:
        build(v)
        print("wrote", HERE / f"var_{v}.pdf", (HERE / f"var_{v}.pdf").stat().st_size)
