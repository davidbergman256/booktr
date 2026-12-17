"""Generate FB13-printed-title-vs-filename-mismatch PDFs (tools venv).

A short 6x9in memoir, "The Salt Road Letters / A Memoir of the Cornish Coast /
Edith Marlowe", saved under file names that scanners, phone apps and e-book
downloads invent. None of the file names says anything about the book, and the
PDF's Info /Title is empty (or the ISBN), so the only real title is the one
printed on the first leaf.

  a  "014143951X.pdf"            library e-book saved under its ISBN-10 (check digit X);
                                 page 1 = printed title page (title, subtitle, author),
                                 pages 2-4 two chapters; Info /Title "014143951X".
  b  "9780141439518.pdf"         same book with a full-page raster cover (title painted in
                                 pixels, no text layer) before the printed title page.
  c  "Adobe Scan May 14, 2023.pdf"  phone scan (Adobe Scan default name): every page a JPEG
                                 photo with an invisible OCR text layer (render mode 3);
                                 page 1 the photographed title page.

Usage: make_pdf.py OUTDIR [a|b|c ...]
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

F = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("LibSerif", F + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("LibSerif-Bold", F + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("LibSerif-Italic", F + "LiberationSerif-Italic.ttf"))

W, H = 432, 648  # 6 x 9 in
TITLE = "The Salt Road Letters"
SUBTITLE = "A Memoir of the Cornish Coast"
AUTHOR = "Edith Marlowe"
CHAPTERS = [
    ("Chapter One", [
        "My grandmother kept her letters in a biscuit tin under the stairs, tied in bundles with "
        "garden twine. When she died the tin came to me, and with it a coast I had never seen.",
        "The first letter was written in the spring of 1947, from a cottage above Porthleven. It "
        "described the harbour wall, the smell of pilchards and a dog that would not stop barking.",
        "I read them all in one night, sitting on the kitchen floor, and by morning I had decided "
        "to walk the old salt road from Helston to the sea, the way she had walked it every week.",
    ]),
    ("Chapter Two", [
        "The road is mostly gone now. Where it survives it is a sunken lane between high hedges, "
        "so narrow that two people cannot pass without one of them stepping into the brambles.",
        "At the ford below Lowertown an old man asked me where I was going. When I told him, he "
        "laughed and said that nobody had carried salt that way since before the war.",
        "I reached the cliffs late in the afternoon. The cottage was still there, roofless, with a "
        "rowan tree growing out of the hearth, and the sea below it was exactly as she had written.",
    ]),
]
TRUTH = {
    "title": TITLE, "subtitle": SUBTITLE, "author": AUTHOR,
    "headings": [c[0] for c in CHAPTERS],
    "paragraphs": [p for c in CHAPTERS for p in c[1]],
}


def _wrap(text, font, size, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]


def title_page_ops(c, mode=0):
    """Printed title page; mode 3 = invisible text (OCR layer)."""
    for text, font, size, y in ((TITLE, "LibSerif-Bold", 26, 430), (SUBTITLE, "LibSerif-Italic", 15, 395),
                                (AUTHOR, "LibSerif", 16, 300)):
        t = c.beginText()
        t.setTextRenderMode(mode)
        t.setFont(font, size)
        t.setTextOrigin((W - pdfmetrics.stringWidth(text, font, size)) / 2, y)
        t.textLine(text)
        c.drawText(t)


def chapter_pages():
    """List of pages, each a list of (text, font, size, x, y) lines."""
    pages, cur, y = [], [], 0
    folio = 1
    for heading, paras in CHAPTERS:
        if cur:
            pages.append(cur)
        cur, y = [], 560
        cur.append((heading, "LibSerif-Bold", 18, (W - pdfmetrics.stringWidth(heading, "LibSerif-Bold", 18)) / 2, y))
        y -= 48
        for para in paras:
            lines = _wrap(para, "LibSerif", 11.5, W - 2 * 60 - 18)
            for i, line in enumerate(lines):
                if y < 80:
                    pages.append(cur)
                    cur, y = [], 580
                x = 60 + (18 if i == 0 else 0)
                cur.append((line, "LibSerif", 11.5, x, y))
                y -= 15.5
            y -= 4
    pages.append(cur)
    return pages


def draw_lines(c, lines, folio, mode=0):
    for text, font, size, x, y in lines:
        t = c.beginText()
        t.setTextRenderMode(mode)
        t.setFont(font, size)
        t.setTextOrigin(x, y)
        t.textLine(text)
        c.drawText(t)
    t = c.beginText()
    t.setTextRenderMode(mode)
    t.setFont("LibSerif", 10)
    t.setTextOrigin(W / 2 - 3, 40)
    t.textLine(str(folio))
    c.drawText(t)


def cover_png():
    img = Image.new("RGB", (900, 1350), (24, 52, 74))
    d = ImageDraw.Draw(img)
    for i in range(0, 1350, 6):  # sea gradient
        shade = int(40 + 60 * i / 1350)
        d.line([(0, 800 + i // 3), (900, 760 + i // 3)], fill=(20, shade, 90 + shade // 2), width=3)
    d.polygon([(0, 900), (300, 640), (520, 760), (900, 600), (900, 1350), (0, 1350)], fill=(58, 72, 60))
    d.ellipse([620, 120, 760, 260], fill=(236, 214, 160))
    big = ImageFont.truetype(F + "LiberationSerif-Bold.ttf", 92)
    mid = ImageFont.truetype(F + "LiberationSerif-Italic.ttf", 40)
    for text, font, y in (("THE SALT", big, 300), ("ROAD LETTERS", big, 400), (SUBTITLE, mid, 530),
                          ("EDITH MARLOWE", ImageFont.truetype(F + "LiberationSerif-Regular.ttf", 54), 1180)):
        w = d.textlength(text, font=font)
        d.text(((900 - w) / 2, y), text, font=font, fill=(245, 240, 225))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def make_digital(path, *, cover, info_title):
    c = canvas.Canvas(str(path), pagesize=(W, H), pageCompression=1)
    c.setTitle(info_title)
    c.setCreator("Adobe InDesign 18.2 (Windows)")
    c.setProducer("Adobe PDF Library 17.0")
    if cover:
        c.drawImage(ImageReader(io.BytesIO(cover_png())), 0, 0, W, H)
        c.showPage()
    title_page_ops(c)
    c.showPage()
    for n, lines in enumerate(chapter_pages(), 1):
        draw_lines(c, lines, n)
        c.showPage()
    c.save()


def render_page_png(lines, scale=2.5):
    img = Image.new("RGB", (int(W * scale), int(H * scale)), (246, 242, 232))
    d = ImageDraw.Draw(img)
    fonts = {}
    for text, font, size, x, y in lines:
        name = {"LibSerif": "Regular", "LibSerif-Bold": "Bold", "LibSerif-Italic": "Italic"}[font]
        key = (name, size)
        if key not in fonts:
            fonts[key] = ImageFont.truetype(F + f"LiberationSerif-{name}.ttf", int(size * scale))
        d.text((x * scale, (H - y - size * 0.8) * scale), text, font=fonts[key], fill=(30, 30, 34))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    return buf.getvalue()


def title_lines():
    out = []
    for text, font, size, y in ((TITLE, "LibSerif-Bold", 26, 430), (SUBTITLE, "LibSerif-Italic", 15, 395),
                                (AUTHOR, "LibSerif", 16, 300)):
        out.append((text, font, size, (W - pdfmetrics.stringWidth(text, font, size)) / 2, y))
    return out


def make_scan(path):
    c = canvas.Canvas(str(path), pagesize=(W, H), pageCompression=1)
    c.setTitle("")
    c.setCreator("Adobe Scan for Android 23.04.1")
    c.setProducer("Adobe Scan for Android 23.04.1")
    pages = [title_lines()] + chapter_pages()
    for n, lines in enumerate(pages):
        shown = lines + ([(str(n), "LibSerif", 10, W / 2 - 3, 40)] if n else [])
        c.drawImage(ImageReader(io.BytesIO(render_page_png(shown))), 0, 0, W, H)
        if n == 0:
            title_page_ops(c, mode=3)
        else:
            draw_lines(c, lines, n, mode=3)
        c.showPage()
    c.save()


def main():
    out = Path(sys.argv[1])
    which = sys.argv[2:] or ["a", "b", "c"]
    if "a" in which:
        make_digital(out / "014143951X.pdf", cover=False, info_title="014143951X")
    if "b" in which:
        make_digital(out / "9780141439518.pdf", cover=True, info_title="")
    if "c" in which:
        make_scan(out / "Adobe Scan May 14, 2023.pdf")
    (out / "truth.json").write_text(json.dumps(TRUTH, indent=1), "utf-8")


if __name__ == "__main__":
    main()
