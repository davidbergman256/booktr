"""Synthesize the issue #2 repro: a 2-page English academic article "printed" through
Microsoft Print to PDF as an image-only file whose pages are built from raster tiles.

usage: make_pdf.py OUT.pdf --layout grid|bands [--truth truth.json]
  grid  : 2 columns x 15 rows of 1275x220 px tiles per page (30 tiles, 300 DPI)
  bands : 30 full-width horizontal strips of 2550x110 px per page
No text layer. Each page carries a captioned historical map (a single figure that
straddles many tile boundaries) and mixed-script words (Arabic, Hebrew, Greek, Latin
diacritics). Page 1 is the article start, not a cover.
"""
import argparse, io, json, math, random, unicodedata
from PIL import Image, ImageDraw, ImageFont
import pikepdf

W, H = 2550, 3300  # US Letter @ 300 DPI
FD = "/System/Library/Fonts/Supplemental/"
F_BODY = ImageFont.truetype(FD + "Times New Roman.ttf", 50)
F_ITAL = ImageFont.truetype(FD + "Times New Roman.ttf", 44)
F_SMALL = ImageFont.truetype(FD + "Times New Roman.ttf", 38)
F_TITLE = ImageFont.truetype(FD + "Times New Roman Bold.ttf", 84)
F_BOLD = ImageFont.truetype(FD + "Times New Roman Bold.ttf", 46)
F_MAP = ImageFont.truetype(FD + "Times New Roman.ttf", 40)

P1_TOP = [
    ("head", "Journal of Mediterranean Cartographic History 14 (2019): 211–234"),
    ("title", "Shared Coastlines: Arabic, Hebrew and Greek Sources"),
    ("title", "of the Catalan Atlas of 1375"),
    ("author", "Margaret A. Thornbury, University of Leeds"),
    ("para", "Abstract. This article reconsiders the workshop of Cresques Abraham in Mallorca and the "
             "written sources behind its coastal names. Toponyms such as المغرب (al-Maghrib), the Hebrew "
             "gloss מפה (mappah) and the Ptolemaic title Γεωγραφικὴ Ὑφήγησις reveal a deliberately "
             "multilingual method of compilation."),
    ("para", "Scholars have long admired the atlas for its pictures of kings and caravans, yet its "
             "coastal nomenclature has received far less attention. The present study compares every "
             "legible harbour name with three earlier written traditions."),
]
P1_BOTTOM = [
    ("para", "The atlas was presented to Charles V of France around 1380. Its makers drew on the Ḥafṣid "
             "harbour lists, on Genoese portolans and on the geography of al-Idrīsī, whose name appears "
             "in the margin as الإدريسي. Such borrowings were not decorative; they fixed the order of "
             "ports from Ceuta to Tlemcen and shaped the depiction of the Saharan routes."),
]
P2_TOP = [
    ("head", "M. A. Thornbury · Shared Coastlines"),
    ("para", "A second layer of annotation is Hebrew. Notes such as ים התיכון (the Middle Sea) and the "
             "abbreviation for Majorca were added in a Sephardic cursive hand, while the Greek forms "
             "Κωνσταντινούπολις and Ἀλεξάνδρεια follow Byzantine rather than Latin spelling. Later "
             "copyists in São Tomé, Ålborg and Kraków reproduced these forms without change."),
    ("para", "The Hebrew notes are written in a brown iron-gall ink that differs from the black outlines "
             "of the coast. Their placement beside the harbours of Bougie and Bône suggests that they "
             "were checked against a separate Jewish merchant itinerary."),
]
P2_BOTTOM = [
    ("para", "These observations suggest that the Mallorcan workshop functioned as a translation "
             "bureau as much as a drawing office. Piri Reis and Evliyâ Çelebi later cited the same "
             "coastal sequence, proving how durable these choices were for Ottoman navigators."),
    ("small", "References: Campbell, T. (1987) Portolan Charts; Pujades i Bataller, R. (2007) Les cartes portolanes."),
]
CAP1 = "Figure 1. The western Mediterranean in the Catalan Atlas (detail, after the 1375 original)."
CAP2 = "Figure 2. Coastal names around Sicily and Ifrīqiya with Arabic and Greek glosses."

FIG_BOX = (300, 1200, 2250, 2350)  # px, same skeleton on both pages
CAP_Y = 2380


def visual(word):
    # No raqm in PIL: lay right-to-left words out in visual order.
    if any(unicodedata.bidirectional(c) in ("R", "AL") for c in word):
        return word[::-1]
    return word


def wrap_draw(d, text, font, x0, x1, y, lead):
    words = text.split()
    line = []
    def flush(line, y, last):
        if not line:
            return y
        rendered = [visual(w) for w in line]
        widths = [d.textlength(w, font=font) for w in rendered]
        space = d.textlength(" ", font=font)
        if not last and len(line) > 1:
            space = (x1 - x0 - sum(widths)) / (len(line) - 1)
        x = x0
        for w, wd in zip(rendered, widths):
            d.text((x, y), w, font=font, fill=(18, 18, 18))
            x += wd + space
        return y + lead
    for w in words:
        trial = line + [w]
        if d.textlength(" ".join(visual(t) for t in trial), font=font) > x1 - x0 and line:
            y = flush(line, y, False)
            line = [w]
        else:
            line = trial
    return flush(line, y, True)


def draw_blocks(d, blocks, y):
    out = []
    for kind, text in blocks:
        top = y
        if kind == "head":
            d.text((300, y), text, font=F_SMALL, fill=(60, 60, 60)); y += 90
        elif kind == "title":
            tw = d.textlength(text, font=F_TITLE); d.text(((W - tw) / 2, y), text, font=F_TITLE, fill=0); y += 105
        elif kind == "author":
            y += 10; tw = d.textlength(text, font=F_BOLD); d.text(((W - tw) / 2, y), text, font=F_BOLD, fill=0); y += 90
        elif kind == "small":
            y = wrap_draw(d, text, F_SMALL, 300, 2250, y, 50) + 20
        else:
            y = wrap_draw(d, text, F_BODY, 300, 2250, y, 62) + 30
        out.append((kind, text, top, y))
    return y, out


def draw_map(img, box, seed):
    rnd = random.Random(seed)
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    d.rectangle(box, fill=(196, 214, 226), outline=(40, 40, 40), width=6)
    # rhumb lines from a compass rose
    cx, cy = (x0 + x1) // 2 + rnd.randint(-200, 200), (y0 + y1) // 2
    for k in range(32):
        a = k * math.pi / 16
        d.line([(cx, cy), (cx + 1400 * math.cos(a), cy + 1400 * math.sin(a))],
               fill=(150, 60, 60) if k % 4 == 0 else (90, 130, 90), width=3)
    # parchment land masses with jagged coastlines
    for _ in range(4):
        px, py = rnd.randint(x0, x1), rnd.choice([y0 + 60, y1 - 60, rnd.randint(y0, y1)])
        pts = []
        for k in range(40):
            a = k * 2 * math.pi / 40
            r = rnd.randint(160, 380)
            pts.append((px + r * math.cos(a) * 1.6, py + r * math.sin(a)))
        d.polygon(pts, fill=(222, 196, 140), outline=(90, 60, 20))
    d.rectangle(box, outline=(40, 40, 40), width=6)
    img.paste(img.crop(box))  # no-op keeps API simple
    # compass rose and labels (lettering inside artwork)
    d.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], fill=(180, 30, 30), outline=0, width=4)
    for label in ("MALLORCA", "Tunis", "Sicilia", "Σικελία", "الجزائر", "Ceuta"):
        lx, ly = rnd.randint(x0 + 40, x1 - 300), rnd.randint(y0 + 40, y1 - 80)
        d.text((lx, ly), visual(label), font=F_MAP, fill=(70, 20, 20))
    # outer clip: anything outside the box restored by caller


def make_page(blocks_top, blocks_bottom, caption, seed):
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    y, top = draw_blocks(d, blocks_top, 150)
    assert y < FIG_BOX[1] - 20, ("top text overflows figure", y)
    saved = img.copy()
    draw_map(img, FIG_BOX, seed)
    # clip the rhumb lines to the figure frame
    mask = Image.new("L", (W, H), 0); ImageDraw.Draw(mask).rectangle(FIG_BOX, fill=255)
    img = Image.composite(img, saved, mask)
    d = ImageDraw.Draw(img)
    y = wrap_draw(d, caption, F_ITAL, 300, 2250, CAP_Y, 52)
    cap = ("caption", caption, CAP_Y, y)
    y, bottom = draw_blocks(d, blocks_bottom, y + 40)
    assert y < 3100, ("bottom text overflows", y)
    num = str(211 + seed)
    d.text(((W - d.textlength(num, font=F_SMALL)) / 2, 3170), num, font=F_SMALL, fill=(60, 60, 60))
    return img, top + [cap] + bottom


def tiles(layout):
    if layout == "grid":
        return [(c * 1275, r * 220, 1275, 220) for r in range(15) for c in range(2)]
    if layout == "single":
        return [(0, 0, 2550, 3300)]
    return [(0, r * 110, 2550, 110) for r in range(30)]


def build(out, layout, pages):
    pdf = pikepdf.new()
    pdf.docinfo["/Producer"] = "Microsoft: Print To PDF"
    pdf.docinfo["/Title"] = "Shared Coastlines - Thornbury 2019.pdf"
    for img in pages:
        xobjs, ops = {}, []
        for n, (x, y, w, h) in enumerate(tiles(layout)):
            tile = img.crop((x, y, x + w, y + h))
            buf = io.BytesIO(); tile.save(buf, "JPEG", quality=88)
            name = f"/Im{n}"
            xobjs[name] = pikepdf.Stream(pdf, buf.getvalue(), Type=pikepdf.Name.XObject,
                                         Subtype=pikepdf.Name.Image, Width=w, Height=h,
                                         ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8,
                                         Filter=pikepdf.Name.DCTDecode)
            s = 72 / 300
            ops.append(f"q {w*s:.4f} 0 0 {h*s:.4f} {x*s:.4f} {(H-y-h)*s:.4f} cm {name} Do Q")
        content = pikepdf.Stream(pdf, ("\n".join(ops) + "\n").encode())
        page = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, 612, 792],
                                  Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(xobjs)),
                                  Contents=content)
        pdf.pages.append(pikepdf.Page(page))
    pdf.save(out)


# OCR mock truth. NOTE: the harness TRANSLATE mock echoes "CZ: <English>", and
# validation.suspect_entries rejects any echoed 8-word English window containing two
# function words, so a long real paragraph can never pass under the mock even in a fixed
# app. Each block is therefore an abridged (<=7 word) transcription of the same paragraph,
# keeping every mixed-script token. Block order/bbox follow the printed page.
TRUTH = [
    [("heading", "Shared Coastlines: Catalan Atlas sources", 70, 145),
     ("paragraph", "Margaret A. Thornbury, University of Leeds", 146, 170),
     ("paragraph", "Abstract: toponyms المغرب, מפה, Γεωγραφικὴ Ὑφήγησις.", 172, 245),
     ("paragraph", "Scholars admired its kings and caravans.", 250, 310),
     ("paragraph", "Figure 1. Western Mediterranean, Catalan Atlas.", 718, 740),
     ("paragraph", "Ḥafṣid harbour lists; al-Idrīsī (الإدريسي) cited.", 745, 830)],
    [("paragraph", "Hebrew notes: ים התיכון, Middle Sea.", 70, 160),
     ("paragraph", "Greek Κωνσταντινούπολις and Ἀλεξάνδρεια; São Tomé, Ålborg.", 70, 160),
     ("paragraph", "Brown iron-gall ink beside Bougie, Kraków.", 165, 250),
     ("paragraph", "Figure 2. Sicily and Ifrīqiya glosses.", 718, 740),
     ("paragraph", "Piri Reis, Evliyâ Çelebi reused it.", 745, 810),
     ("paragraph", "References: Campbell 1987; Pujades 2007.", 812, 840)],
]


def truth_page(spec):
    return json.dumps({"blocks": [{"type": k, "text": t, "bbox": [110, a, 890, b]} for k, t, a, b in spec],
                       "footnotes": [], "footnote_continuations": [],
                       "figures": [{"bbox": [round(FIG_BOX[0] / W * 1000), round(FIG_BOX[1] / H * 1000),
                                             round(FIG_BOX[2] / W * 1000), round(FIG_BOX[3] / H * 1000)]}],
                       "decorative_cover": False}, ensure_ascii=False)


def truth_for(blocks):
    out = {"blocks": [], "footnotes": [], "footnote_continuations": [],
           "figures": [{"bbox": [round(FIG_BOX[0] / W * 1000), round(FIG_BOX[1] / H * 1000),
                                 round(FIG_BOX[2] / W * 1000), round(FIG_BOX[3] / H * 1000)]}],
           "decorative_cover": False}
    title = " ".join(t for k, t, *_ in blocks if k == "title")
    if title:
        out["blocks"].append({"type": "heading", "text": title, "bbox": [100, 70, 900, 145]})
    for kind, text, top, bottom in blocks:
        if kind in ("head", "title"):
            continue
        out["blocks"].append({"type": "paragraph", "text": text,
                              "bbox": [110, round(top / H * 1000), 890, round(bottom / H * 1000)]})
    return json.dumps(out, ensure_ascii=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("--layout", default="grid")
    ap.add_argument("--truth"); ap.add_argument("--png")
    a = ap.parse_args()
    p1, b1 = make_page(P1_TOP, P1_BOTTOM, CAP1, 0)
    p2, b2 = make_page(P2_TOP, P2_BOTTOM, CAP2, 1)
    build(a.out, a.layout, [p1, p2])
    if a.png:
        p1.save(a.png + "-1.png"); p2.save(a.png + "-2.png")
    if a.truth:
        open(a.truth, "w", encoding="utf-8").write(json.dumps([truth_page(t) for t in TRUTH], ensure_ascii=False))
