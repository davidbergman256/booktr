"""Generate 50-headers-watermarks variants (run with the tools venv).

An "advance reader copy" (uncorrected proof) of a short novel, as publishers
send them out: every page carries a running header (book title / chapter),
a footer ("Uncorrected proof - not for resale" + "Page N of M") and a big
diagonal watermark across the page.

var_a: Word "Save as PDF" style watermark: light grey 110pt "DRAFT" at 45
       degrees painted BEFORE the body text (it lives in the Word header),
       tagged /Artifact like Word does.
var_b: Acrobat "Add Watermark" style: 72pt "CONFIDENTIAL" at ~55 degrees,
       red with 30% fill opacity, painted AFTER the body (on top) inside a
       form XObject marked with an optional-content group "Watermark"
       (ON in the default view).
var_c: as var_b but the watermark is set letter by letter (per-glyph Tm,
       as some proof/stamping tools emit) and uses "ADVANCE READER COPY"
       on two diagonal lines, 60pt, grey 50% opacity, on top.
Each variant writes <name>.pdf and <name>.json (truth: units in order).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A5
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype"
pdfmetrics.registerFont(TTFont("Serif", f"{FONTS}/liberation/LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SerifB", f"{FONTS}/liberation/LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("SerifI", f"{FONTS}/liberation/LiberationSerif-Italic.ttf"))
pdfmetrics.registerFont(TTFont("Sans", f"{FONTS}/liberation/LiberationSans-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SansB", f"{FONTS}/liberation/LiberationSans-Bold.ttf"))

WATERMARK = {"a": ["DRAFT"], "b": ["CONFIDENTIAL"], "c": ["ADVANCE", "READER COPY"], "z": []}  # z: control, no furniture or watermark (not committed)
LEAD = 21  # 1.5-spaced proof setting
TITLE = "The Salt Road"
AUTHOR = "Margaret Ellison"
CHAPTERS = [
    ("Chapter One: The Ferry", [
        "The ferry left Harwick at seven, and Nora was the last passenger to climb aboard before the gangway rattled up behind her.",
        "She found a bench on the windward side, where the spray reached her ankles and nobody else wanted to sit, and opened the letter again.",
        "Her grandmother had written only four lines, in a hand that leaned further to the right than Nora remembered, asking her to come home before the winter storms closed the crossing.",
        "Across the water the island rose out of the mist like the back of a sleeping animal, grey and green and patient, exactly as it had looked twenty years before.",
        "A boy with a bucket of crabs sat down beside her and asked whether she was the doctor everyone had been waiting for, and she laughed and told him she was only a granddaughter.",
        "When the engine slowed, she could already see the white cottage above the harbour, its single window lit even though it was the middle of the morning.",
    ]),
    ("Chapter Two: The Cottage", [
        "Her grandmother was waiting at the door with a shawl around her shoulders and flour on her hands, as though she had stepped away from the oven a moment earlier.",
        "Inside, nothing had moved: the barometer by the stairs still pointed to change, the blue jug still held dried lavender, and the clock still ran eleven minutes fast.",
        "They ate soup at the kitchen table without speaking much, listening to the gulls argue on the roof and the kettle tick as it cooled.",
        "After supper the old woman unlocked the bureau and took out a bundle of maps tied with fishing twine, each one marked with a road that did not exist on any modern chart.",
        "This is the salt road, she said, smoothing the top sheet with her palm, and your grandfather walked it every spring until the year he did not come back.",
        "Nora studied the faded ink for a long time, following the dotted line from the harbour to the cliffs and then out across the sand flats towards a cross drawn in red.",
    ]),
    ("Chapter Three: Low Tide", [
        "The tide tables pinned beside the door promised the lowest water of the year on Thursday, a little after four in the afternoon.",
        "Nora borrowed a pair of boots from the shed, packed bread, cheese and a torch, and told nobody except the boy with the crabs where she was going.",
        "The sand flats were wider than she had imagined, ribbed and shining, and every step left a footprint that filled with water before she had taken the next.",
        "Halfway across she found the first marker, a wooden post crusted with barnacles, its top carved with the same small anchor that appeared in the corner of every map.",
        "By the time she reached the third post the sun had turned the colour of brass, and she could hear the sea beginning its slow return behind her.",
        "She did not turn back. Under the last post, wrapped in oilcloth and wedged between two stones, lay a tin box with her grandfather's initials scratched into the lid.",
        "The lid would not open. Rust had sealed it at the hinge, and her fingers were too cold to work the catch, so she pushed the box inside her coat and started back towards the shore.",
        "The water reached the first post before she did. It came in quietly, without waves, spreading across the ribs of sand like ink across blotting paper.",
    ]),
    ("Chapter Four: The Tin Box", [
        "She arrived at the cottage soaked to the knees, and her grandmother said nothing at all, only filled the tin bath with hot water and set a chair beside the stove.",
        "They opened the box together on the kitchen table with a butter knife and a great deal of patience, and the hinge finally gave with a sound like a small bone breaking.",
        "Inside lay a notebook with a green cover, a brass compass whose needle still trembled towards the north, and a photograph of two young men standing in front of a lighthouse.",
        "One of them was her grandfather. The other wore the same anchor on his collar that had been carved into every post across the flats, and he was laughing at something outside the frame.",
        "The notebook was filled with columns of numbers, dates and tide heights, and on the last page, in pencil, a single sentence: the road goes on past the light.",
        "Her grandmother read it twice, then folded her hands on the table and said that she had waited forty years for somebody to bring that box home.",
        "Outside, the wind had changed direction, and the barometer by the stairs, which had pointed to change for as long as Nora could remember, finally began to fall.",
    ]),
]


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]


def layout_pages():
    """Lay out the book into pages: list of (chapter, [(kind, text, lines)])."""
    W, H = A5
    margin, top, bottom = 50, H - 70, 62
    width = W - 2 * margin
    pages, cur, y, chap = [], [], top, ""
    units = [("title", TITLE, None), ("author", f"by {AUTHOR}", None)]
    first = True
    for heading, paras in CHAPTERS:
        items = [("heading", heading)] + [("para", p) for p in paras]
        if not first:
            pages.append((chap, cur))
            cur, y = [], top
        chap = heading.split(":")[0]
        if first:
            cur.append(("title", TITLE, H - 150))
            cur.append(("author", f"by {AUTHOR}", H - 180))
            y = H - 240
            first = False
        for kind, text in items:
            units.append((kind, text, None))
            if kind == "heading":
                cur.append(("heading", text, y))
                y -= 34
                continue
            lines = wrap(text, "Serif", 11, width)
            need = len(lines) * LEAD + 4
            if y - len(lines) * LEAD < bottom:
                # split paragraph across pages like a real book
                fit = max(0, int((y - bottom) // LEAD))
                if fit >= 2:
                    cur.append(("para", lines[:fit], y))
                    lines = lines[fit:]
                    pages.append((chap, cur))
                    cur, y = [], top
                    cur.append(("cont", lines, y))
                    y -= len(lines) * LEAD + 4
                    continue
                pages.append((chap, cur))
                cur, y = [], top
            cur.append(("para", lines, y))
            y -= need
    pages.append((chap, cur))
    return pages, [u[1] for u in units]


def draw_body(c: canvas.Canvas, items, W):
    margin = 50
    for kind, data, y in items:
        if kind == "title":
            c.setFont("SerifB", 24)
            c.drawCentredString(W / 2, y, data)
        elif kind == "author":
            c.setFont("SerifI", 13)
            c.drawCentredString(W / 2, y, data)
        elif kind == "heading":
            c.setFont("SerifB", 15)
            c.drawString(margin, y, data)
        else:
            c.setFont("Serif", 11)
            for n, line in enumerate(data):
                indent = 14 if (n == 0 and kind == "para") else 0
                c.drawString(margin + indent, y - n * LEAD, line)


def draw_furniture(c, W, H, chap, n, total):
    c.setFillGray(0.25)
    c.setFont("Sans", 8)
    left = f"{TITLE} \u2014 Advance Reader Copy"
    c.drawString(50, H - 34, left)
    c.drawRightString(W - 50, H - 34, chap)
    c.setLineWidth(.4)
    c.line(50, H - 39, W - 50, H - 39)
    c.drawString(50, 30, "Uncorrected proof \u2014 not for resale")
    c.drawRightString(W - 50, 30, f"Page {n} of {total}")
    c.setFillGray(0)


def wm_a(c, W, H):
    # Word watermark: drawn first (in header story), /Artifact, light grey.
    c._code.append("/Artifact <</Type /Pagination /Subtype /Watermark>> BDC")
    c.saveState()
    c.setFillColorRGB(.80, .80, .80)
    c.translate(W / 2, H / 2)
    c.rotate(45)
    c.setFont("SansB", 110)
    c.drawCentredString(0, -38, "DRAFT")
    c.restoreState()
    c._code.append("EMC")


def add_ocg(path: Path) -> None:
    """Acrobat puts its watermark in an optional-content group named Watermark."""
    import pikepdf
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        ocg = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.OCG, Name=pikepdf.String("Watermark"),
                                                   Usage=pikepdf.Dictionary(
                                                       Print=pikepdf.Dictionary(PrintState=pikepdf.Name.ON),
                                                       View=pikepdf.Dictionary(ViewState=pikepdf.Name.ON))))
        pdf.Root.OCProperties = pikepdf.Dictionary(OCGs=[ocg], D=pikepdf.Dictionary(ON=[ocg], Order=[ocg]))
        for page in pdf.pages:
            res = page.Resources
            res.Properties = pikepdf.Dictionary(MC0=ocg)
        pdf.save(path)


def build(variant: str):
    W, H = A5
    pages, units = layout_pages()
    total = len(pages)
    out = HERE / f"var_{variant}.pdf"
    c = canvas.Canvas(str(out), pagesize=A5, pageCompression=1, invariant=1)
    c.setTitle(f"{TITLE} (ARC)")
    c.setAuthor(AUTHOR)
    c.setCreator("Microsoft\u00ae Word for Microsoft 365" if variant == "a" else "Adobe Acrobat Pro (64-bit) 24.4")
    for n, (chap, items) in enumerate(pages, start=1):
        if variant == "a":
            wm_a(c, W, H)
        if variant != "z":
            draw_furniture(c, W, H, chap, n, total)
        draw_body(c, items, W)
        if variant in ("b", "c"):
            c._code.append("/OC /MC0 BDC")
            c.saveState()
            c.setFillAlpha(.3 if variant == "b" else .5)
            if variant == "b":
                c.setFillColorRGB(.85, .1, .1)
                c.translate(W / 2, H / 2)
                c.rotate(55)
                c.setFont("SansB", 60)
                c.drawCentredString(0, -20, "CONFIDENTIAL")
            else:
                c.setFillGray(.45)
                for k, (txt, dy) in enumerate((("ADVANCE", 40), ("READER COPY", -40))):
                    c.saveState()
                    c.translate(W / 2, H / 2)
                    c.rotate(50)
                    c.setFont("SansB", 52)
                    x = -pdfmetrics.stringWidth(txt, "SansB", 52) / 2
                    for ch in txt:
                        t = c.beginText(x, dy - 18)
                        t.setFont("SansB", 52)
                        t.textOut(ch)
                        c.drawText(t)
                        x += pdfmetrics.stringWidth(ch, "SansB", 52)
                    c.restoreState()
            c.restoreState()
            c._code.append("EMC")
        c.showPage()
    c.save()
    if variant in ("b", "c"):
        add_ocg(out)
    (HERE / f"var_{variant}.json").write_text(json.dumps({"units": units, "watermark": WATERMARK[variant],
                    "furniture": ["Advance Reader Copy", "Uncorrected proof", "not for resale"]}, indent=1, ensure_ascii=False), "utf-8")
    return out


if __name__ == "__main__":
    for v in sys.argv[1:] or ["a", "b", "c"]:
        print(build(v))
