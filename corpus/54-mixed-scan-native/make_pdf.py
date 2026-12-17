"""Generator for 54-mixed-scan-native.

A Word-made local-history booklet (Letter, Liberation Serif, native text layer) in which
someone inserted two scanned pages from the old printed edition (Acrobat "Insert pages
from scanner": one full-page grayscale JPEG per page, no OCR layer) and pasted a
screenshot of two paragraphs from a web archive into the lower half of page 7.

usage: make_pdf.py VARIANT OUT.pdf      VARIANT in a|b|c|d
  a: scans are full-page JPEGs (coverage ~100%); screenshot covers ~42% of page 7.
  b: as a, but Acrobat "Add Header & Footer" stamped native "Page N of 8" footers and a
     running header on every page, including over the scans; screenshot ~30% of the page.
  d: as a, plus a two-line library licence stamp (lending platform, ~150 visible glyphs)
     printed near the bottom of every page, over the scans too.
  c: scanner B/W mode: scans are 1-bit images with white margins (coverage ~80%);
     screenshot pasted as two separate images (one per paragraph).
Also writes ocr-truth.json (scan page texts + page 7 full text) next to OUT.pdf.
"""
import io
import json
import random
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONTS = "/usr/share/fonts/truetype"
pdfmetrics.registerFont(TTFont("TNR", f"{FONTS}/liberation/LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("TNRB", f"{FONTS}/liberation/LiberationSerif-Bold.ttf"))

TITLE = "The Mills of Linden Creek"
P1 = [
    "Linden Creek was never a large stream, but in the spring it ran fast enough to turn a dozen wheels "
    "between the upper pond and the ford below the church. The first settlers noticed this before they "
    "noticed anything else, and within a generation the valley had a sawmill, a grist mill and a fulling "
    "shed where homespun cloth was beaten until it was thick enough to keep out the winter.",
    "This booklet collects what the Historical Society has learned about those mills over forty years of "
    "interviews, deeds and photographs. Where the record is thin we say so plainly, and where two families "
    "remember the same event differently we give both versions and let the reader decide.",
]
P2 = [
    "The grist mill built by Ezra Holloway in 1811 stood on the east bank, just above the present bridge. "
    "Holloway was a carpenter by training and a miller by necessity: the nearest stones were two days away "
    "by cart, and farmers who had cleared their land wanted flour without losing a week of work at harvest.",
    "His account book survives in the county archive. It records payments in wheat, in rye, in labour and "
    "occasionally in coin, and it shows that by 1820 the mill was grinding for families from three townships. "
    "The entries for the dry summer of 1816 are short and anxious; the pond fell so low that the wheel stood "
    "idle for most of August.",
    "Holloway sold the mill to his nephew in 1834 and moved west. The nephew, a cautious man, added a second "
    "pair of stones and a drying kiln but otherwise left the building as he found it.",
]
P3 = [
    "Upstream from the grist mill the Pruitt brothers ran a sawmill whose up-and-down blade could be heard, "
    "it was said, from the schoolhouse a mile away. They cut oak and chestnut for barns and pine for houses, "
    "and in the 1840s they began shipping boards down the valley to the new railway depot.",
    "The brothers quarrelled constantly and kept separate ledgers, which has made their business difficult to "
    "reconstruct. What is certain is that the sawmill burned twice, in 1852 and again in 1861, and was rebuilt "
    "both times on the same foundation stones, which can still be seen from the footpath in dry weather.",
    "After the second fire the younger Pruitt married into the Dvořák family, recent arrivals from Moravia, and "
    "the mill passed to his wife's brothers when he died. Their descendants still farm the hill above the pond.",
]
# Scanned pages (old printed edition, 1962). No text layer: only the OCR truth knows this.
SCAN = [
    [
        "The fulling shed stood below the sawmill on a short race of its own. Fulling was wet, loud and "
        "unpleasant work: the woven cloth was soaked in a mixture of water and fuller's earth and then pounded "
        "by heavy wooden hammers lifted by the turning shaft.",
        "Women brought their cloth in the autumn and collected it a week later, shrunken and felted and much "
        "warmer than it had been. The fuller charged by the yard and kept a tally stick for each household, "
        "notched with a knife and split so that both parties held a matching half.",
        "By 1870 factory cloth from the river towns had made home weaving uncommon, and the shed was turned "
        "into a cider press. The hammers were sold for firewood, and only one of them survives today.",
    ],
    [
        "The great flood of March 1883 began with three days of warm rain on deep snow. The upper pond rose "
        "above its spillway on the second night, and before morning the earth dam gave way along half its length.",
        "The water carried away the footbridge, the cider press and most of the sawmill yard. The grist mill, "
        "built on rock, lost its wheel and its lower floor but kept its walls, and the miller's family watched "
        "the river from the upstairs windows until the level fell.",
        "No one was killed, which the minister called a mercy and the miller called good luck. The dam was "
        "rebuilt the following year with a stone core, paid for by a subscription that every family joined.",
    ],
]
P6 = [
    "The twentieth century was kinder to the creek than to the mills. Electric motors arrived in 1924, and "
    "within a decade none of the wheels was turning for a living. The grist mill ground feed for a few more "
    "years and then stood empty until the Society bought it in 1971 for one dollar and a promise to repair the roof.",
    "Restoration took eleven years. Volunteers rebuilt the wheel from drawings made in 1902, and a retired "
    "engineer from the railway works machined new gears from blocks of maple. On the first public milling day "
    "in October 1982 more than six hundred people came to watch the stones turn.",
]
P7_NATIVE = [
    "Not every memory of the mills is a happy one. Children worked in the sawmill yard from the age of ten, "
    "and the parish register records four accidental deaths at the mills between 1830 and 1890.",
    "In 2009 a former resident wrote about her grandmother's years at the cider press for an online family "
    "history forum. With her permission we reproduce that post below exactly as it appeared on the screen.",
]
SHOT = [
    "My grandmother started at the press the autumn she turned twelve. She said the worst part was not the "
    "work but the wasps, which came in clouds to the sweet pulp and stung anyone who moved too quickly.",
    "She earned four cents a day and a jug of cider on Saturdays. When she was old she could still tell you "
    "which orchards gave the best apples and which farmers tried to hide bruised fruit at the bottom of the sack.",
]
P8 = [
    "Today the grist mill is open on summer weekends, and the foundation stones of the sawmill are marked by a "
    "small plaque. The fulling shed and the cider press are gone, but the race that fed them still carries water "
    "in the spring, and the creek still runs fast enough to turn a wheel.",
    "The Society welcomes corrections and new information. Letters, photographs and family papers may be left "
    "at the mill office, where they will be copied and returned to their owners.",
]

W, H = letter
LM, RM, TOP = 72, 72, 72


def wrap(c, text, font, size, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if pdfmetrics.stringWidth(t, font, size) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def paras(c, items, y, size=12, lead=17):
    for p in items:
        lines = wrap(c, p, "TNR", size, W - LM - RM - 36)
        for n, line in enumerate(lines):
            x = LM + (36 if n == 0 else 0)
            c.setFont("TNR", size)
            c.drawString(x, y, line)
            y -= lead
        y -= 8
    return y


def footer(c, n, variant):
    if variant != "b":
        c.setFont("TNR", 10)
        c.drawCentredString(W / 2, 40, str(n))


LICENCE = ["Licensed to reader card 2210 0457 1182 by Linden County Digital Library on 02 Nov 2026.",
           "Personal use only. Redistribution, printing for sale or public display is not permitted."]


def stamp(c, n, variant):
    if variant == "d":  # library e-book licence stamp added by the lending platform to every page
        c.setFont("Helvetica", 7.5)
        c.setFillGray(.35)
        c.drawCentredString(W / 2, 70, LICENCE[0])
        c.drawCentredString(W / 2, 61, LICENCE[1])
        c.setFillGray(0)
    if variant == "b":  # Acrobat Add Header & Footer, drawn last over everything
        c.setFont("Helvetica", 9)
        c.drawString(LM, H - 36, "Linden Creek Historical Society")
        c.drawRightString(W - RM, H - 36, TITLE)
        c.drawCentredString(W / 2, 30, f"Page {n} of 8")


def scan_image(paragraphs, folio, variant, seed):
    rnd = random.Random(seed)
    dpi = 150 if variant != "c" else 200
    pw, ph = int(8.5 * dpi), int(11 * dpi)
    if variant == "c":
        # Book page scanned in B/W at 200 dpi, cropped page area smaller than Letter.
        pw, ph = int(6.8 * dpi), int(9.8 * dpi)
    img = Image.new("L", (pw, ph), 236 if variant != "c" else 255)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(f"{FONTS}/dejavu/DejaVuSerif.ttf", int(dpi * 11 / 72))
    fb = ImageFont.truetype(f"{FONTS}/dejavu/DejaVuSerif-Bold.ttf", int(dpi * 13 / 72))
    x0 = int(dpi * (1.1 if variant != "c" else 0.6))
    y = int(dpi * (1.2 if variant != "c" else 0.7))
    lead = int(dpi * 16 / 72)
    chars = int((pw - 2 * x0) / (dpi * 11 / 72 * 0.52))
    if folio == 47:
        d.text((x0, y), "III. THE FULLING SHED", font=fb, fill=30)
        y += 2 * lead
    for p in paragraphs:
        for n, line in enumerate(textwrap.wrap(p, chars - 3)):
            d.text((x0 + (int(dpi * .3) if n == 0 else 0), y), line, font=f, fill=25)
            y += lead
        y += lead // 2
    d.text((pw // 2, ph - int(dpi * (0.8 if variant != "c" else 0.5))), str(folio), font=f, fill=25)
    if variant != "c":
        # photocopy look: dark binding shadow on the left, speckle, slight skew
        for i in range(int(dpi * .35)):
            d.line([(i, 0), (i, ph)], fill=int(60 + 170 * i / (dpi * .35)))
        px = img.load()
        for _ in range(4000):
            px[rnd.randrange(pw), rnd.randrange(ph)] = rnd.randrange(80, 200)
        img = img.rotate(0.7 if folio % 2 else -0.5, resample=Image.Resampling.BICUBIC, fillcolor=236)
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=60, dpi=(dpi, dpi))
        return buf.getvalue(), (pw, ph)
    img = img.rotate(0.4, resample=Image.Resampling.BICUBIC, fillcolor=255).point(lambda v: 255 if v > 140 else 0).convert("1")
    buf = io.BytesIO()
    img.save(buf, "PNG", dpi=(dpi, dpi))
    return buf.getvalue(), (pw, ph)


def screenshot(paragraphs, width_px):
    """A HiDPI browser screenshot of a forum post: sans text, light panel, no chrome."""
    f = ImageFont.truetype(f"{FONTS}/liberation/LiberationSans-Regular.ttf", 30)
    fs = ImageFont.truetype(f"{FONTS}/liberation/LiberationSans-Bold.ttf", 26)
    lines = []
    for p in paragraphs:
        lines += textwrap.wrap(p, 56) + [""]
    hpx = 70 + 46 * len(lines) + 20
    img = Image.new("RGB", (width_px, hpx), (246, 247, 249))
    d = ImageDraw.Draw(img)
    d.text((28, 18), "margaret_h  \u00b7  posted 14 March 2009", font=fs, fill=(90, 100, 120))
    y = 70
    for line in lines:
        d.text((28, y), line, font=f, fill=(34, 34, 34))
        y += 46
    return img


def build(variant, out):
    c = canvas.Canvas(str(out), pagesize=letter)
    c.setTitle(TITLE)
    c.setAuthor("Linden Creek Historical Society")
    c.setCreator("Microsoft\u00ae Word for Microsoft 365")
    c.setProducer("Microsoft\u00ae Word for Microsoft 365; modified using iText\u00ae 5.5.13")
    n = 1
    # p1
    c.setFont("TNRB", 24)
    c.drawCentredString(W / 2, H - 120, TITLE)
    c.setFont("TNR", 13)
    c.drawCentredString(W / 2, H - 148, "A Local History of the Valley and Its Water Wheels")
    c.setFont("TNRB", 16)
    c.drawString(LM, H - 220, "I. Introduction")
    paras(c, P1, H - 250)
    footer(c, n, variant); stamp(c, n, variant); c.showPage(); n += 1
    # p2
    c.setFont("TNRB", 16)
    c.drawString(LM, H - TOP - 10, "II. The Holloway Grist Mill")
    paras(c, P2, H - TOP - 40)
    footer(c, n, variant); stamp(c, n, variant); c.showPage(); n += 1
    # p3
    paras(c, P3, H - TOP - 10)
    footer(c, n, variant); stamp(c, n, variant); c.showPage(); n += 1
    # p4, p5: inserted scans
    for k, folio in enumerate((47, 48)):
        data, (pw, ph) = scan_image(SCAN[k], folio, variant, k)
        img = ImageReader(io.BytesIO(data)) if variant != "c" else None
        if variant == "c":
            BILEVEL[n] = data  # placed by pymupdf below (keeps 1 bit per pixel)
        else:
            c.drawImage(img, 0, 0, W, H)
        stamp(c, n, variant); c.showPage(); n += 1
    # p6
    c.setFont("TNRB", 16)
    c.drawString(LM, H - TOP - 10, "IV. Restoration")
    paras(c, P6, H - TOP - 40)
    footer(c, n, variant); stamp(c, n, variant); c.showPage(); n += 1
    # p7: half native, half screenshot
    c.setFont("TNRB", 16)
    c.drawString(LM, H - TOP - 10, "V. Remembering the Work")
    y = paras(c, P7_NATIVE, H - TOP - 40)
    box_w = W - LM - RM
    if variant == "c":
        for p in SHOT:
            shot = screenshot([p], 1050)
            dh = box_w * shot.height / shot.width
            y -= 10 + dh
            c.drawImage(ImageReader(shot), LM, y, box_w, dh)
    else:
        shot = screenshot(SHOT, 1050)
        dh = box_w * shot.height / shot.width
        if variant == "b":
            sc = .78
            c.drawImage(ImageReader(shot), LM + box_w * (1 - sc) / 2, y - 14 - dh * sc, box_w * sc, dh * sc)
        else:
            c.drawImage(ImageReader(shot), LM, y - 14 - dh, box_w, dh)
    footer(c, n, variant); stamp(c, n, variant); c.showPage(); n += 1
    # p8
    c.setFont("TNRB", 16)
    c.drawString(LM, H - TOP - 10, "VI. The Mill Today")
    paras(c, P8, H - TOP - 40)
    footer(c, n, variant); stamp(c, n, variant); c.showPage()
    c.save()
    if BILEVEL:
        import pymupdf
        doc = pymupdf.open(str(out))
        for page_no, data in BILEVEL.items():
            page = doc[page_no - 1]
            pw, ph = Image.open(io.BytesIO(data)).size
            dw, dh = pw * 72 / 200, ph * 72 / 200
            page.insert_image(pymupdf.Rect((W - dw) / 2, (H - dh) / 2, (W + dw) / 2, (H + dh) / 2), stream=data)
        tmp = out.with_suffix(".tmp")
        doc.save(str(tmp), garbage=3, deflate=True)
        doc.close()
        tmp.replace(out)


BILEVEL = {}


if __name__ == "__main__":
    variant, out = sys.argv[1], Path(sys.argv[2])
    build(variant, out)
    truth = ["III. THE FULLING SHED\n\n" + "\n\n".join(SCAN[0]), "\n\n".join(SCAN[1]),
             "V. Remembering the Work\n\n" + "\n\n".join(P7_NATIVE + SHOT)]
    (out.parent / "ocr-truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")
    (out.parent / "expected.json").write_text(json.dumps({
        "native": P1 + P2 + P3 + P6 + P7_NATIVE + P8, "scan": SCAN[0] + SCAN[1], "screenshot": SHOT,
        "headings": ["I. Introduction", "II. The Holloway Grist Mill", "IV. Restoration",
                     "V. Remembering the Work", "VI. The Mill Today"]}, ensure_ascii=False, indent=1), "utf-8")
