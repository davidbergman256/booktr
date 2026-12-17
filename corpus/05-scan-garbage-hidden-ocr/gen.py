"""Synthesize scanned book pages with a hidden, garbage OCR text layer.

Usage: gen.py VARIANT OUT.pdf
  full    - one full-page JPEG per page (phone-scan / Microsoft Lens style), hidden
            garbage OCR roughly over the lines, words partly shuffled.
  fit     - scanned 5.5x8.5in page printed 'fit to page' on US Letter (image covers
            ~50% of page), hidden OCR layer misaligned by a DPI mismatch.
  *-heavy - same layout, OCR so poor that almost no English word survives intact.
  strips  - MFP scanner style: each page image stored as horizontal strips (each
            < 35% of the page), hidden garbage OCR over it.
"""
import io
import random
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"
BOLD = "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"
DPI = 150
PW, PH = 396, 612  # 5.5 x 8.5 in book page

PAGES = [
    ("CHAPTER ONE", [
        "The lighthouse keeper had not seen a ship for eleven days when the fog finally lifted "
        "over the northern channel. He climbed the iron stairs before dawn, as he always did, "
        "and wiped the salt from the great lens with a soft cloth his wife had sewn.",
        "Below him the village was still asleep. Smoke rose from only one chimney, the baker's, "
        "and the gulls were quarrelling over something on the shingle near the old boathouse.",
        "He wrote the date in the log, then the wind, then the state of the sea. Nothing else "
        "seemed worth recording, and yet he paused with the pen above the page for a long time.",
    ]),
    (None, [
        "By the middle of the morning a small boat appeared beyond the reef. It was painted "
        "green and white, and it rode low in the water as if it carried something heavy.",
        "The keeper watched it through the brass telescope. Two figures sat in the stern, one "
        "of them rowing badly, the other holding a wooden box against her knees.",
        "When they reached the landing he went down to meet them. The woman did not give her "
        "name. She asked only whether the light would be burning that night, and for how long.",
    ]),
    (None, [
        "\"Every night,\" he told her, \"from sunset until the first grey of morning. It has "
        "not failed once in forty years, not even during the great storm.\"",
        "She nodded as though this answered a question she had carried a very long way. Then "
        "she set the box on the stones, opened the lid, and showed him what was inside.",
        "It was a clock, or something that had once been a clock. Its hands had been removed "
        "and its face was covered in tiny handwriting, line after line, spiralling inward.",
    ]),
    (None, [
        "The keeper did not touch it. He had grown up among fishermen, and fishermen know "
        "better than to handle another person's luck without being asked.",
        "\"My grandfather built this,\" the woman said. \"He kept a light like yours, far to "
        "the south, and he wrote down every ship that passed it until the day he died.\"",
        "The young man who had rowed them across said nothing at all. He was looking up at "
        "the tower with an expression the keeper could not read, half fear and half longing.",
    ]),
    (None, [
        "That evening the three of them ate bread and smoked fish at the kitchen table. The "
        "wind turned to the west and the windows began to rattle in their frames.",
        "At sunset the keeper lit the lamp. The beam swept across the water, across the reef, "
        "across the little green boat pulled high on the shingle, and out into the dark.",
        "When he came back down, the box was open again on the table, and the woman was "
        "reading the handwriting aloud, very softly, as if to someone who was not there.",
    ]),
]


def wrap(draw, text, font, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_page(no, heading, paras, rng):
    """Return (PIL image, list of (line_text, x_px, baseline_px, width_px, size_px))."""
    W, H = int(PW / 72 * DPI), int(PH / 72 * DPI)
    img = Image.new("L", (W, H), 246)
    d = ImageDraw.Draw(img)
    body = ImageFont.truetype(FONT, int(11.5 / 72 * DPI))
    head = ImageFont.truetype(BOLD, int(16 / 72 * DPI))
    margin = int(0.7 * DPI)
    y = int(0.9 * DPI)
    lines = []
    # running header and page number, like a real scanned book
    d.text((W // 2, int(0.45 * DPI)), "THE KEEPER OF THE LIGHT", font=ImageFont.truetype(FONT, int(8 / 72 * DPI)),
           fill=60, anchor="ms")
    if heading:
        y += int(0.6 * DPI)
        d.text((W // 2, y), heading, font=head, fill=20, anchor="ms")
        lines.append((heading, (W - d.textlength(heading, font=head)) / 2, y, d.textlength(heading, font=head),
                      head.size))
        y += int(0.5 * DPI)
    lead = int(15.5 / 72 * DPI)
    for para in paras:
        wrapped = wrap(d, para, body, W - 2 * margin - int(0.2 * DPI))
        for i, line in enumerate(wrapped):
            x = margin + (int(0.2 * DPI) if i == 0 else 0)
            d.text((x, y), line, font=body, fill=25, anchor="ls")
            lines.append((line, x, y, d.textlength(line, font=body), body.size))
            y += lead
        y += int(lead * .35)
    d.text((W // 2, H - int(0.4 * DPI)), str(no + 1), font=body, fill=40, anchor="ms")
    # scanner look: slight blur, speckle noise, a grey gutter shadow, tiny skew
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    px = img.load()
    for _ in range(W * H // 400):
        px[rng.randrange(W), rng.randrange(H)] = rng.choice((90, 140, 200))
    shadow = Image.linear_gradient("L").rotate(90).resize((int(0.25 * DPI), H))
    img.paste(Image.eval(shadow, lambda v: 150 + v // 3), (0 if no % 2 else W - shadow.width, 0))
    img = img.rotate(rng.uniform(-0.6, 0.6), fillcolor=246, resample=Image.BICUBIC)
    return img, lines


SUBST = {"e": "c", "a": "o", "rn": "m", "m": "rn", "l": "1", "i": "l", "o": "0", "h": "b",
         "t": "f", "s": "5", "the": "tbe", "d": "cl", "u": "ii", "n": "ri", "g": "q"}
NOISE = ["~", "'", "¬", "»", "«", "|", "¦", "^", ";", "•", "°", "%", "\\", "_"]


HEAVY = False
SHORT = set("the an their them this those these which they with his her there where when him had has have "
            "been being would could will should shall must can may she he is was were are did not do you "
            "your and but from into for that through out about after said what who then how why".split())


def garble(line, rng):
    """Low-quality OCR: char confusions, noise glyphs, merged/split words, wrong order."""
    words = line.split()
    out = []
    for w in words:
        r = rng.random()
        if r < (.97 if HEAVY else .55):
            for src, dst in sorted(SUBST.items(), key=lambda kv: -len(kv[0])):
                if src in w and rng.random() < (.9 if HEAVY else .7):
                    w = w.replace(src, dst, 1)
        if HEAVY and w.strip('".,;:!?').lower() in SHORT:
            # bad OCR mangles even the short function words (he->bc, was->w05)
            for src, dst in (("e", "c"), ("h", "b"), ("o", "0"), ("a", "o"), ("t", "f"), ("s", "5"), ("i", "l")):
                w = w.replace(src, dst)
        if rng.random() < .3:
            p = rng.randrange(len(w) + 1)
            w = w[:p] + rng.choice(NOISE) + w[p:]
        if rng.random() < .15:
            w = "".join(rng.sample(w, len(w)))
        out.append(w)
    # wrong reading order: swap chunks of the line
    if len(out) > 4 and rng.random() < .6:
        k = rng.randrange(2, len(out) - 1)
        out = out[k:] + out[:k]
    text = " ".join(out)
    # merged words
    text = text.replace(" ", "", rng.randrange(0, 3))
    if rng.random() < .25:
        text += " " + "".join(rng.choice(NOISE + list(".,:'")) for _ in range(rng.randrange(3, 9)))
    return text


def build(variant, out):
    global HEAVY
    rng = random.Random(5)
    if variant.endswith("-heavy"):
        HEAVY = True
        variant = variant[:-6]
    if variant == "fit":
        size = letter
    else:
        size = (PW, PH)
    c = canvas.Canvas(out, pagesize=size)
    c.setTitle("scan0005")
    c.setCreator("Canon iR-ADV C3530 Searchable PDF")
    c.setProducer("Adobe PSL 1.3e for Canon")
    for no, (heading, paras) in enumerate(PAGES):
        img, lines = render_page(no, heading, paras, rng)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        scale = 72 / DPI
        if variant == "fit":
            # 'fit to page' with margins: image keeps aspect, 80% of letter height
            ih = size[1] * .78
            iw = ih * PW / PH
            ox, oy = (size[0] - iw) / 2, (size[1] - ih) / 2
            s_img = iw / img.width
            c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), ox, oy, iw, ih)
        elif variant == "strips":
            n = 4
            sh = img.height // n
            for k in range(n):
                top = k * sh
                bottom = img.height if k == n - 1 else (k + 1) * sh
                strip = img.crop((0, top, img.width, bottom))
                sb = io.BytesIO()
                strip.save(sb, "JPEG", quality=70)
                c.drawImage(ImageReader(io.BytesIO(sb.getvalue())), 0, PH - bottom * scale, PW,
                            (bottom - top) * scale)
            ox = oy = 0
            s_img = scale
        else:
            c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 0, 0, PW, PH)
            ox = oy = 0
            s_img = scale
        # hidden OCR text layer (render mode 3), Tesseract-like per-line Tz fitting
        t = c.beginText()
        t.setTextRenderMode(3)
        for text, x, base, wpx, spx in lines:
            g = garble(text, rng)
            if variant == "fit":
                # DPI bug: the OCR layer was written assuming the raster is 600 dpi
                # (it is 150 dpi) and relative to the page origin, so the whole
                # garbage text layer is a tiny copy in the bottom-left corner.
                k = 72 / 600
                fx = x * k
                fy = (img.height - base) * k
                fs = spx * k
                fw = wpx * k
            else:
                jitter = rng.uniform(-6, 6)
                fx = ox + x * s_img + rng.uniform(-3, 8)
                fy = oy + (img.height - base) * s_img + jitter
                fs = spx * s_img * rng.uniform(.8, 1.2)
                fw = wpx * s_img
            c.setFont("Helvetica", fs)
            natural = c.stringWidth(g, "Helvetica", fs) or 1
            t.setFont("Helvetica", fs)
            t.setHorizScale(max(20, min(300, 100 * fw / natural)))
            t.setTextOrigin(fx, fy)
            t.textOut(g)
        c.drawText(t)
        c.showPage()
    c.save()


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
