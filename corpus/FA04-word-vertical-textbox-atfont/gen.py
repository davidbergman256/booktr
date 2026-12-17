"""Generate FA04-word-vertical-textbox-atfont (synthetic, reproducible).

An English guide to Japanese typography exported from Word ("Save as PDF")
with vertical text boxes set in an @-font ("@MS Mincho" style vertical font).
Word draws such a box inside a 90-degree rotated CTM: Latin runs stay in the
rotated frame and print sideways (reading top to bottom), while each CJK glyph
gets a counter-rotated text matrix so it stands upright; two-digit numbers are
tate-chu-yoko (both digits upright, side by side, inside one column cell).
Variant "lo" mimics LibreOffice instead: no CTM, sideways Latin via a rotated
Tm, upright CJK glyphs each with their own Tm. Variant "gdi" mimics a GDI
printer driver (Microsoft Print to PDF): every run, CJK included, is drawn
with the rotated matrix in an embedded @-font whose CJK outlines are turned
90 degrees, so only the tate-chu-yoko digits carry an upright matrix.

usage: toolsvenv/bin/python gen.py OUT.pdf [word|lo|gdi]   -> also writes truth.json next to OUT
"""
import io
import json
import sys
import tempfile
from pathlib import Path

import pikepdf
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont as RLTTF
from reportlab.pdfgen import canvas

JA = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SERIF_I = "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"
pdfmetrics.registerFont(RLTTF("Serif", SERIF))
pdfmetrics.registerFont(RLTTF("SerifB", SERIF_B))
pdfmetrics.registerFont(RLTTF("SerifI", SERIF_I))
W, H = letter
MODE = sys.argv[2] if len(sys.argv) > 2 else "word"
# Characters that stay sideways in an @-font (they turn with the line).
TURNED = set("「」ー（）〜…")


def at_font(path: Path) -> Path:
    """A GDI-style @-font: CJK outlines turned 90 degrees counter-clockwise, so
    a run drawn with a clockwise-rotated text matrix shows them upright."""
    from fontTools.pens.transformPen import TransformPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import TTFont
    font = TTFont(JA)
    upem = font["head"].unitsPerEm
    glyf, hmtx, gs = font["glyf"], font["hmtx"], font.getGlyphSet()
    for code, name in font.getBestCmap().items():
        ch = chr(code)
        if code < 0x2E80 or ch in TURNED:
            continue
        pen = TTGlyphPen(gs)
        # (x, y) -> (-y + ascent, x - 0.12 em): turned, inside one em cell.
        gs[name].draw(TransformPen(pen, (0, 1, -1, 0, upem * .88, -upem * .12)))
        glyf[name] = pen.glyph()
        glyf[name].recalcBounds(glyf)
        hmtx[name] = (upem, getattr(glyf[name], "xMin", 0))
    font.save(path)
    return path


pdfmetrics.registerFont(RLTTF("AtMincho", str(at_font(Path(tempfile.mkdtemp()) / "atfont.ttf"))
                              if MODE == "gdi" else JA))
truth = {"english": [], "cjk": []}


def para(c, x, y, width, text, size=11, leading=14.5, indent=18, font="Serif", record=True):
    if record:
        truth["english"].append(text)
    words, lines, line = text.split(), [], []
    for word in words:
        trial = " ".join(line + [word])
        avail = width - (indent if not lines else 0)
        if line and pdfmetrics.stringWidth(trial, font, size) > avail:
            lines.append(" ".join(line))
            line = [word]
        else:
            line.append(word)
    if line:
        lines.append(" ".join(line))
    c.setFont(font, size)
    for n, ln in enumerate(lines):
        c.drawString(x + (indent if n == 0 else 0), y, ln)
        y -= leading
    return y


def heading(c, x, y, text, size=16):
    truth["english"].append(text)
    c.setFont("SerifB", size)
    c.drawString(x, y, text)


def folio(c, n):
    c.setFont("Serif", 9)
    c.drawCentredString(W / 2, 40, str(n))


# ---------------------------------------------------------------- vertical box
# A column is a list of tokens: ("cjk", "文字") upright, one em per glyph;
# ("tcy", "12") tate-chu-yoko, digits upright side by side in one em;
# ("lat", "Tokyo Tower") sideways Latin, advancing by its width.

def _run(c, page_matrix, font, size, text, hscale=100):
    """Draw text whose final (page) text matrix is page_matrix."""
    t = c.beginText()
    if MODE in ("word", "gdi"):
        # Inside the rotated CTM (see vbox): Tm = page_matrix x CTM^-1.
        a, b, cc, d, e, f = page_matrix
        ex, fy = BOX_ORIGIN
        # CTM = [0 -1 1 0 ex fy]; inverse maps page (x, y) -> user (fy - y, x - ex);
        # direction vectors (a, b) -> (-b, a).
        t.setTextTransform(-b, a, -d, cc, fy - f, e - ex)
    else:
        t.setTextTransform(*page_matrix)
    t.setFont(font, size)
    if hscale != 100:
        t.setHorizScale(hscale)
    t.textOut(text)
    c.drawText(t)


BOX_ORIGIN = (0, 0)


def vbox(c, xright, ytop, columns, size=13, pitch=None, frame=None):
    """Columns right to left, read top to bottom. Records the reading-order truth."""
    global BOX_ORIGIN
    pitch = pitch or size * 1.75
    reading = "".join(tok for col in columns for _, tok in col)
    truth["cjk"].append(reading)
    if frame:
        c.setLineWidth(.75)
        c.rect(*frame)
    c.saveState()
    if MODE in ("word", "gdi"):
        BOX_ORIGIN = (frame[0], frame[1] + frame[3]) if frame else (xright - len(columns) * pitch, ytop)
        c.transform(0, -1, 1, 0, *BOX_ORIGIN)
    for n, col in enumerate(columns):
        xc = xright - n * pitch          # column centre on the page
        y = ytop                         # top of the next cell
        for kind, tok in col:
            if kind == "cjk" and MODE == "gdi":
                # One run per CJK token with a clockwise text matrix; the @-font's
                # turned outlines stand upright. Turned punctuation stays sideways.
                _run(c, (0, -1, 1, 0, xc - size * .35, y), "AtMincho", size, tok)
                y -= size * len(tok)
            elif kind == "cjk":
                for ch in tok:
                    _run(c, (1, 0, 0, 1, xc - size / 2, y - size * .88), "AtMincho", size, ch)
                    y -= size
            elif kind == "tcy":
                w = pdfmetrics.stringWidth(tok, "AtMincho", size)
                scale = min(100, round(100 * size / w)) if w else 100
                _run(c, (1, 0, 0, 1, xc - w * scale / 200, y - size * .88), "AtMincho", size, tok, scale)
                y -= size
            else:  # sideways Latin, rotated 90 degrees clockwise, baseline left of centre
                w = pdfmetrics.stringWidth(tok, "AtMincho", size)
                _run(c, (0, -1, 1, 0, xc - size * .35, y - size * .1), "AtMincho", size, tok)
                y -= w + size * .2
    c.restoreState()


def build(out: Path):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Reading the Vertical Page")
    c.setAuthor("Helen M. Carver")
    c.setCreator("Microsoft\u00ae Word for Microsoft 365")
    c.setProducer("Microsoft\u00ae Word for Microsoft 365")
    # ---- page 1: title page with a vertical title box ----
    truth["english"].append("Reading the Vertical Page")
    c.setFont("SerifB", 28)
    c.drawCentredString(W / 2 - 40, 560, "Reading the Vertical Page")
    truth["english"].append("A Practical Guide to Japanese Typography for English Readers")
    c.setFont("SerifI", 14)
    c.drawCentredString(W / 2 - 40, 525, "A Practical Guide to Japanese Typography for English Readers")
    truth["english"].append("Helen M. Carver")
    c.setFont("Serif", 13)
    c.drawCentredString(W / 2 - 40, 470, "Helen M. Carver")
    vbox(c, 540, 720, [[("cjk", "縦書きの手引き")], [("cjk", "第"), ("tcy", "2"), ("cjk", "版")]],
         size=18, frame=(500, 560, 60, 175))
    c.showPage()

    # ---- page 2: body text left, Word vertical text box right ----
    x, wd = 72, 330
    heading(c, x, 700, "Chapter 3. Numbers and Names in Vertical Text")
    y = 668
    y = para(c, x, y, wd, "Japanese can be written in horizontal lines or in vertical columns. Newspapers, novels and "
             "most magazines still prefer columns, which are read from the top of the page downwards, beginning with "
             "the column on the far right and moving to the left.", indent=0) - 6
    y = para(c, x, y, wd, "The text box at the right of this page reproduces a short passage from a guidebook. "
             "Notice how the characters stand upright while the column itself runs down the page. Read it from right "
             "to left before you go on.") - 6
    y = para(c, x, y, wd, "Two things in the passage deserve attention. The first is the year and the dates. "
             "A number of two digits is squeezed into the width of a single character and set upright, so that it "
             "reads across the column. Typographers call this tate-chu-yoko, horizontal within vertical.") - 6
    y = para(c, x, y, wd, "The second is the English name of the tower and the height in metres. Longer numbers "
             "and words in the Latin alphabet are usually turned on their side, so the reader has to tilt the head "
             "to the right to read them. Word processors do this automatically when a vertical font is chosen.") - 6
    y = para(c, x, y, wd, "Older Japanese software marked such vertical fonts with an at sign in front of the name, "
             "and the convention survives in Windows to this day. When you open the font menu you will see each "
             "Japanese typeface listed twice, once with the at sign and once without.")
    vbox(c, 536, 690, [
        [("cjk", "東京タワーは昭和"), ("tcy", "33"), ("cjk", "年に完成した。")],
        [("cjk", "正式名称は「"), ("lat", "Tokyo Tower"), ("cjk", "」ではなく")],
        [("cjk", "日本電波塔で、高さは"), ("lat", "333"), ("cjk", "メートル。")],
        [("cjk", "開業は"), ("tcy", "12"), ("cjk", "月"), ("tcy", "23"), ("cjk", "日である。")],
    ], size=13, frame=(452, 370, 98, 335))
    truth["english"].append("Box 3.1. A guidebook passage set in a vertical text box.")
    c.setFont("SerifI", 9)
    c.drawString(430, 355, "Box 3.1. A guidebook passage set")
    c.drawString(430, 344, "in a vertical text box.")
    folio(c, 41)
    c.showPage()

    # ---- page 3: shop sign box + sideways English margin note ----
    heading(c, x, 700, "Signs, Menus and Timetables")
    y = 668
    y = para(c, x, y, wd, "Outside the printed book, vertical type is everywhere in Japan. Shop signs, restaurant "
             "menus and the timetables at small railway stations are often set in columns, and they mix Japanese "
             "with Latin letters and Arabic numerals in exactly the way described in the previous section.",
             indent=0) - 6
    y = para(c, x, y, wd, "The sign reproduced at the right comes from a small coffee shop near a station. The "
             "opening hours use upright two-digit numbers, while the words for wireless internet are turned on "
             "their side because they are written in the Latin alphabet.") - 6
    y = para(c, x, y, wd, "When you meet a sign like this, read each column from the top, then move one column "
             "to the left. Do not be distracted by the turned words; they belong to the column in which they "
             "stand and are read in the same downward direction as the characters around them.") - 6
    y = para(c, x, y, wd, "With a little practice the eye learns to follow the columns without effort, and the "
             "mixture of scripts stops looking strange. In the next chapter we turn to punctuation, which behaves "
             "differently again.")
    vbox(c, 532, 690, [
        [("cjk", "珈琲"), ("lat", "CAFE"), ("cjk", "みどり")],
        [("cjk", "営業時間　午前"), ("tcy", "10"), ("cjk", "時から")],
        [("cjk", "午後"), ("tcy", "21"), ("cjk", "時まで")],
        [("lat", "Wi-Fi"), ("cjk", "無料・カード可")],
    ], size=13, frame=(452, 430, 98, 275))
    # Word "Rotate all text 90 degrees" margin note in plain English, top to bottom.
    note = "Tip: turn the book a quarter turn to the left to read the Latin words in a vertical sign."
    truth["english"].append(note)
    c.saveState()
    c.transform(0, -1, 1, 0, 570, 400)
    c.setFont("SerifI", 9)
    first, rest = note[:note.rindex(" ", 0, 55)], note[note.rindex(" ", 0, 55) + 1:]
    c.drawString(0, 0, first)
    c.drawString(0, -11, rest)
    c.restoreState()
    folio(c, 42)
    c.showPage()
    c.save()

    pdf = pikepdf.open(io.BytesIO(buf.getvalue()))
    # Word names the vertical font with a leading at sign: "@MS Mincho".
    for page in pdf.pages:
        for _, font in (page.Resources.get("/Font") or {}).items():
            base = str(font.get("/BaseFont", ""))
            if "IPAGothic" in base:
                prefix = base[1:].split("+")[0]
                font.BaseFont = pikepdf.Name(f"/{prefix}+@MS-Mincho")
                desc = font.get("/FontDescriptor")
                if desc is not None:
                    desc.FontName = font.BaseFont
                for desc_font in font.get("/DescendantFonts") or []:
                    desc_font.BaseFont = font.BaseFont
    pdf.save(out)
    out.with_name("truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
