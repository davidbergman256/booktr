"""Generate the 20-blank-pages variants (run with the tools venv from this directory).

a_zero_content.pdf     "Microsoft: Print To PDF" of an empty document: 4 Letter pages, three with no
                       /Contents at all, one with an empty content stream. Zero glyphs, zero images.
b_word_page_numbers.pdf  Word "Save as PDF" of a document that is only page breaks with a footer page
                       field: 6 A4 pages, each a white background fill plus a centred Carlito "1".."6"
                       at the bottom and a few whitespace-only text runs (empty paragraphs).
c_scanner_noise.pdf    Flatbed/ADF scan (Adobe-style "searchable image") of 5 blank sheets: 150 dpi
                       grayscale JPEG pages with paper tone, dust speckles, a binding-edge shadow and
                       one sheet with a lone handwritten-looking "17" in the corner; the scanner's OCR
                       left an invisible (render mode 3) text layer of stray specks: ". ' , ~ -".
d_word_page_x_of_y.pdf Word "Save as PDF" of an empty 2-page document with the built-in centred
                       "Page X of Y" footer (Carlito 11pt): only "Page 1 of 2" / "Page 2 of 2".
e_thesis_roman_mirror.pdf  Word thesis template front matter exported before writing it: 4 blank A4
                       pages, "different odd & even" footers with lowercase roman page numbers in the
                       outside corners (i right, ii left, iii right, iv left).
"""
import io
import random
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONT = "/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf"
HAND = "/usr/share/fonts/truetype/crosextra/Carlito-Italic.ttf"


def zero_content(path: Path):
    pdf = pikepdf.new()
    w, h = letter
    for i in range(4):
        pdf.add_blank_page(page_size=(w, h))
    for i in (0, 1, 3):  # no content stream at all
        del pdf.pages[i].obj["/Contents"]
    # Page 3: an explicit but empty content stream (Print-to-PDF of a blank page).
    pdf.pages[2].obj.Contents = pdf.make_stream(b"")
    pdf.docinfo["/Producer"] = "Microsoft: Print To PDF"
    pdf.docinfo["/Title"] = "Microsoft Word - Document1"
    pdf.save(path, deterministic_id=True)


def word_page_numbers(path: Path):
    pdfmetrics.registerFont(TTFont("Calibri", FONT))
    w, h = A4
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle("")
    c.setAuthor("Jana")
    c.setCreator("Microsoft® Word for Microsoft 365")
    c.setProducer("Microsoft® Word for Microsoft 365")
    for n in range(1, 7):
        c.setFillColorRGB(1, 1, 1)
        c.rect(0, 0, w, h, stroke=0, fill=1)  # Word paints the page background white
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Calibri", 11)
        for k in range(3):  # empty paragraphs exported as single spaces
            c.drawString(72, h - 72 - 13.4 * k, " ")
        c.drawCentredString(w / 2, 35.4, str(n))
        c.showPage()
    c.save()


def word_footers(path: Path, labels, place):
    pdfmetrics.registerFont(TTFont("Calibri", FONT))
    w, h = A4
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setAuthor("Jana")
    c.setCreator("Microsoft® Word for Microsoft 365")
    c.setProducer("Microsoft® Word for Microsoft 365")
    for n, label in enumerate(labels):
        c.setFillColorRGB(1, 1, 1)
        c.rect(0, 0, w, h, stroke=0, fill=1)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Calibri", 11)
        c.drawString(72, h - 72, " ")  # the empty first paragraph
        x, align = place(n, w)
        {"c": c.drawCentredString, "r": c.drawRightString, "l": c.drawString}[align](x, 35.4, label)
        c.showPage()
    c.save()


def noise_page(rng: random.Random, number: str | None) -> bytes:
    W, H = 1275, 1650  # Letter at 150 dpi
    img = Image.new("L", (W, H), 244)
    px = img.load()
    for y in range(0, H, 3):  # paper tone / sensor grain
        for x in range(0, W, 3):
            v = 244 + rng.randint(-5, 4)
            for dy in range(3):
                for dx in range(3):
                    if y + dy < H and x + dx < W:
                        px[x + dx, y + dy] = v
    d = ImageDraw.Draw(img)
    for x in range(60):  # binding-edge shadow
        shade = int(150 + 94 * (x / 60) ** .5)
        d.line([(x, 0), (x, H)], fill=shade)
    for _ in range(rng.randint(25, 60)):  # dust specks
        x, y, r = rng.randint(80, W - 20), rng.randint(20, H - 20), rng.choice([1, 1, 1, 2, 3])
        d.ellipse([x - r, y - r, x + r, y + r], fill=rng.randint(40, 140))
    if rng.random() < .5:  # a hair
        x, y = rng.randint(200, W - 200), rng.randint(200, H - 200)
        d.line([(x, y), (x + rng.randint(-60, 60), y + rng.randint(30, 90))], fill=110, width=1)
    if number:
        d.text((W - 170, H - 120), number, fill=70, font=ImageFont.truetype(HAND, 34))
    img = img.filter(ImageFilter.GaussianBlur(.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=55)
    return buf.getvalue()


def scanner_noise(path: Path):
    rng = random.Random(20)
    w, h = letter
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    c.setCreator("Canon ScanGear / Adobe Acrobat Paper Capture")
    c.setProducer("Adobe Acrobat Pro 2020 Paper Capture Plug-in")
    c.setTitle("SCAN0042")
    specks = [".", "'", ",", "~", "-", ". .", "'"]
    from reportlab.lib.utils import ImageReader
    for n in range(5):
        jpg = noise_page(rng, "17" if n == 2 else None)
        c.drawImage(ImageReader(io.BytesIO(jpg)), 0, 0, w, h)
        t = c.beginText()
        t.setTextRenderMode(3)  # invisible OCR layer
        t.setFont("Helvetica", 9)
        for _ in range(rng.randint(2, 5)):
            t.setTextOrigin(rng.uniform(60, w - 60), rng.uniform(60, h - 60))
            t.textOut(rng.choice(specks))
        c.drawText(t)
        c.showPage()
    c.save()


if __name__ == "__main__":
    zero_content(HERE / "a_zero_content.pdf")
    word_page_numbers(HERE / "b_word_page_numbers.pdf")
    scanner_noise(HERE / "c_scanner_noise.pdf")
    word_footers(HERE / "d_word_page_x_of_y.pdf", ["Page 1 of 2", "Page 2 of 2"], lambda n, w: (w / 2, "c"))
    word_footers(HERE / "e_thesis_roman_mirror.pdf", ["i", "ii", "iii", "iv"],
                 lambda n, w: (w - 72, "r") if n % 2 == 0 else (72, "l"))
