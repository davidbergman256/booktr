"""Generate searchable-scan PDFs: page raster + invisible (Tr 3) OCR text aligned under it.

Variants:
  full   - OCRmyPDF-style: full-page scan image, hidden text per line (Tz-fitted).
  small  - pocket paperback scanned at actual size (NAPS2/HP Scan "Letter" output):
           4.25x6.875in scan image at top-left of a Letter page, hidden text over it.
  a5     - A5 scan centred on a Letter page (35-85% coverage).
  mrc    - ABBYY/Acrobat MRC: low-res JPEG background + 1-bit stencil text mask + hidden text.
"""
import io, sys, random, json
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth

PAGES = [
    ("Chapter One", [
        "The letter came on a Tuesday.",
        "“Who is it from?” Marta asked.",
        "“The mainland office,” said the keeper.",
        "She waited. He kept reading.",
        "“Well? Are they closing the light?”",
        "“Not yet. Next spring, perhaps.”",
        "Outside, the gulls were quarrelling again.",
    ]),
    (None, [
        "The ferry arrived early next morning.",
        "A boy carried two crates ashore.",
        "“Apples,” he announced. “From the orchard.”",
        "The keeper signed the paper slowly.",
        "“Is old Brandt still harbour master?”",
        "The boy laughed. “He will outlive us.”",
        "Then the ferry turned back for home.",
    ]),
    (None, [
        "By noon the fog had lifted.",
        "Marta found him polishing the lens.",
        "“You should rest,” she said quietly.",
        "“The lamp does not rest.”",
        "“Neither do stubborn old men.”",
        "He smiled for the first time.",
        "Below them the tide began to turn.",
    ]),
    ("Chapter Two", [
        "The new keeper came from the north.",
        "She brought a grey cat and books.",
        "“Does the cat have a name?”",
        "“Several. He ignores them all.”",
        "The children followed her everywhere afterwards.",
        "Every evening her gramophone played softly.",
        "Nobody ever learned the song’s title.",
    ]),
]

FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"
FONTB = "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"


def wrap(text, font, maxw, draw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= maxw:
            cur = t
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def render_page(heading, paras, wpt, hpt, dpi, pageno, seed):
    """Render a book page raster. Returns (PIL image, list of (text, x_pt, baseline_pt, width_pt, size_pt))."""
    rnd = random.Random(seed)
    W, H = int(wpt / 72 * dpi), int(hpt / 72 * dpi)
    img = Image.new("L", (W, H), 236)
    # paper noise
    noise = Image.effect_noise((W, H), 10).point(lambda v: 236 + (v - 128) // 8)
    img = Image.blend(img, noise, .5)
    d = ImageDraw.Draw(img)
    s = dpi / 72
    margin = wpt * .14
    body = 11 if wpt < 400 else 12
    lead = body * 1.45
    fb = ImageFont.truetype(FONT, int(body * s))
    fh = ImageFont.truetype(FONTB, int(body * 1.6 * s))
    lines = []
    y = hpt * .12
    if heading:
        y += body * 2
        d.text((margin * s, y * s), heading, font=fh, fill=25, anchor="ls")
        lines.append((heading, margin, hpt - y, d.textlength(heading, font=fh) / s, body * 1.6))
        y += body * 3
    for para in paras:
        wl = wrap(para, fb, (wpt - 2 * margin) * s, d)
        for i, ln in enumerate(wl):
            x = margin
            d.text((x * s, y * s), ln, font=fb, fill=30, anchor="ls")
            lines.append((ln, x, hpt - y, d.textlength(ln, font=fb) / s, body))
            y += lead
        y += lead * .6  # block-style paragraph spacing
    # folio
    folio = str(pageno + 4)
    d.text((wpt / 2 * s, (hpt - hpt * .06) * s), folio, font=fb, fill=40, anchor="ms")
    lines.append((folio, wpt / 2 - 3, hpt * .06, d.textlength(folio, font=fb) / s, body))
    # slight blur + tiny skew like a scanner
    img = img.filter(ImageFilter.GaussianBlur(.5)).rotate(rnd.uniform(-.25, .25), fillcolor=236)
    return img, lines


def hidden_text(c, lines, ox, oy):
    for text, x, base, width, size in lines:
        t = c.beginText()
        t.setTextRenderMode(3)
        t.setFont("Helvetica", size)
        natural = stringWidth(text, "Helvetica", size)
        t.setHorizScale(100 * width / natural if natural else 100)
        t.setTextOrigin(ox + x, oy + base)
        t.textOut(text)
        c.drawText(t)


def build(variant, out):
    LW, LH = 612, 792
    c = canvas.Canvas(out, pagesize=(LW, LH))
    c.setCreator("OCRmyPDF 15.4.4 / Tesseract 5.3" if variant == "full" else
                 "NAPS2 7.4.2" if variant == "small" else "ABBYY FineReader 16")
    c.setTitle("The Keeper")
    for n, (heading, paras) in enumerate(PAGES):
        if variant == "small":
            pw, ph = 4.25 * 72, 6.875 * 72
            img, lines = render_page(heading, paras, pw, ph, 200, n, n)
            ox, oy = 0, LH - ph  # actual size, top-left corner of the platen
            buf = io.BytesIO(); img.save(buf, "JPEG", quality=80)
            c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), ox, oy, pw, ph)
            hidden_text(c, lines, ox, oy)
        elif variant == "a5":
            pw, ph = 419.5, 595.3
            img, lines = render_page(heading, paras, pw, ph, 200, n, n)
            ox, oy = (LW - pw) / 2, (LH - ph) / 2
            buf = io.BytesIO(); img.save(buf, "JPEG", quality=80)
            c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), ox, oy, pw, ph)
            hidden_text(c, lines, ox, oy)
        elif variant == "full":
            img, lines = render_page(heading, paras, LW, LH, 150, n, n)
            buf = io.BytesIO(); img.save(buf, "JPEG", quality=75)
            c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 0, 0, LW, LH)
            hidden_text(c, lines, 0, 0)
        else:  # mrc
            img, lines = render_page(heading, paras, LW, LH, 300, n, n)
            bg = img.resize((img.width // 4, img.height // 4)).filter(ImageFilter.GaussianBlur(2))
            buf = io.BytesIO(); bg.convert("RGB").save(buf, "JPEG", quality=40)
            c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 0, 0, LW, LH)
            mask = img.point(lambda v: 0 if v < 140 else 255).convert("1")
            # foreground drawn as stencil: placeholder raster replaced with /ImageMask by post-processing
            fg = Image.new("RGB", mask.size, (20, 20, 20))
            fg.putalpha(mask.point(lambda v: 255 - v).convert("L"))
            c.drawImage(ImageReader(fg), 0, 0, LW, LH, mask="auto")
            hidden_text(c, lines, 0, 0)
        c.showPage()
    c.save()


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
