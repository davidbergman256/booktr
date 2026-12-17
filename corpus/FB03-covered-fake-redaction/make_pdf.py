"""Generate FB03-covered-fake-redaction variants.

A 4-page Word-style family memoir ("The Orchard Letters") where somebody
"redacted" it the way ordinary Windows users do, i.e. by drawing over the
text instead of removing it. Every viewer shows black bars / a pasted note;
the text layer underneath still holds the covered names and paragraph.

  var_a  vector covers as Word "Save as PDF" writes shapes placed in front of
         text: black ROUNDED rectangles (Bezier path, Word's default
         "Rectangle: Rounded Corners"), a 14 pt black Word line shape (stroked,
         not filled) and a yellow rounded "sticky note" shape with its own text
         covering a whole paragraph.
  var_b  raster covers: opaque black PNG patches and a yellow sticky-note
         picture ("in front of text") pasted over a paragraph; page 4 is a
         full-page scan image pasted over the page's old draft text layer.
  var_c  annotation covers as Edge / Acrobat comments save them: thick black
         Ink strokes (Edge "Draw") over names and an opaque Stamp (custom
         sticky-note stamp) over a paragraph.
  var_d  (the corpus case) one memoir mixing what a family really does:
         page 2 an Edge Ink stroke over a name, page 3 Word black rounded
         rectangle + yellow rounded "sticky note" shape with live text over a
         paragraph, page 4 a black picture pasted over a name, page 5 a
         full-page scan pasted over the page's old draft text.

Writes var_X.pdf + var_X.json (truth: visible units, hidden strings).
Run with the tools venv: python make_pdf.py
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
W, H = 612.0, 792.0
LM, RM, TOP = 72.0, 72.0, 720.0
FONT, SIZE, LEAD = "Times-Roman", 11.5, 15.5
HFONT, HSIZE = "Helvetica-Bold", 16

TITLE = "The Orchard Letters"
SUBTITLE = "A Family Memoir"
AUTHOR = "Eleanor Whitcombe"

# Hidden names: each REDACT marker is a covered word run.
P = [
    # page 2
    ("h", "Chapter One: The House on Mill Lane"),
    ("p", "We moved to the house on Mill Lane in the spring of 1962, when my father took the post at the "
          "cannery and my mother decided that the children needed an orchard more than they needed a city. "
          "The house had eleven rooms, a cellar that flooded every April, and a garden that ran all the "
          "way down to the river."),
    ("p", "Our nearest neighbour was {Thaddeus Quillfeather}, a retired ferry captain who kept bees and "
          "told stories that nobody believed. He taught my brother how to graft apple trees and taught me "
          "how to listen without interrupting, which my mother said was the more useful lesson."),
    ("p", "That first summer the orchard gave us more fruit than we could eat or sell. We pressed cider in "
          "the barn, dried rings of apple on strings above the stove, and carried baskets to every house "
          "on the lane until the neighbours began to hide when they saw us coming."),
    # page 3
    ("h", "Chapter Two: Letters in the Attic"),
    ("p", "Years later, when the house was sold, I found a box of letters under the attic floorboards. "
          "They had been written by my grandmother to a man called {Ambrose Vanterpool} during the winter "
          "my grandfather was away at sea, and they were tied with a faded green ribbon."),
    ("x", "Grandmother confessed that the quartermaster had smuggled zeppelin parts through Kesterwick "
          "harbour and that the family fortune came from that business, a secret she begged her "
          "correspondent never to repeat to anyone in the parish of Lower Brindlecombe."),
    ("p", "I read the letters slowly, one each evening, and put them back in their box in the order I had "
          "found them. Some of them were cheerful and full of gossip; others were short and tired, written "
          "late at night by the light of a single candle."),
    # page 4
    ("h", "Chapter Three: The Last Harvest"),
    ("p", "The last harvest before the sale was a poor one. A late frost had blackened the blossom, and "
          "the trees that survived gave small, hard apples that even the pigs ignored. My brother said the "
          "orchard knew it was being sold, and I almost believed him."),
    ("p", "On the final day we walked the rows together with {Dr. Cornelius Abernathy-Pryce}, who had "
          "delivered both of us and who still came every autumn for a basket of russets. He planted a young "
          "tree by the gate and told us that somebody else would pick its fruit."),
    ("p", "I have not been back to Mill Lane since. I am told the house is a guest lodge now and the "
          "orchard a car park, but I still keep a jar of the last cider on my shelf, unopened, because "
          "some things are better remembered than tasted."),
]
DRAFT = ("Draft paragraph withdrawn: Rosalind Pettigrew-Hawke disputed the inheritance in the Exeter "
         "probate court and the solicitors Grimsditch and Ollerenshaw kept the deeds.")
NOTE = "Paragraph withheld at the family's request."
PAGES = [[0, 1, 2, 3], [4, 5, 6, 7], [8, 9, 10, 11]]


def words_of(text):
    """Split into (word, hidden) tokens; {...} runs are hidden."""
    out, hidden = [], False
    for raw in text.replace("{", " { ").replace("}", " } ").split():
        if raw == "{":
            hidden = True
        elif raw == "}":
            hidden = False
        else:
            out.append((raw, hidden))
    # glue punctuation that followed a hidden run back on its word
    merged = []
    for word, hid in out:
        if merged and word in {",", ".", ";"}:
            merged[-1] = (merged[-1][0] + word, merged[-1][1])
        else:
            merged.append((word, hid))
    return merged


def layout(tokens, width, indent):
    lines, cur, cur_w = [], [], indent
    space = stringWidth(" ", FONT, SIZE)
    for word, hid in tokens:
        w = stringWidth(word, FONT, SIZE)
        need = w if not cur else space + w
        if cur and cur_w + need > width:
            lines.append(cur)
            cur, cur_w = [(word, hid)], w
        else:
            cur.append((word, hid))
            cur_w += need
    if cur:
        lines.append(cur)
    return lines


def draw_page_text(c, units, y):
    """Draw headings/paragraphs. Return (y, covers, paragraph boxes)."""
    covers, boxes = [], {}
    space = stringWidth(" ", FONT, SIZE)
    for ui in units:
        kind, text = P[ui]
        if kind == "h":
            y -= 10
            c.setFont(HFONT, HSIZE)
            c.drawString(LM, y, text)
            y -= 28
            continue
        tokens = words_of(text)
        lines = layout(tokens, W - LM - RM, 18)
        top = y + SIZE
        c.setFont(FONT, SIZE)
        for li, line in enumerate(lines):
            x = LM + (18 if li == 0 else 0)
            # justify all but last line, Word style (word spacing)
            natural = sum(stringWidth(wd, FONT, SIZE) for wd, _ in line) + space * (len(line) - 1)
            gap = space
            if li < len(lines) - 1 and len(line) > 1:
                gap = space + (W - LM - RM - (x - LM) - natural) / (len(line) - 1)
            run = None
            for wd, hid in line:
                ww = stringWidth(wd, FONT, SIZE)
                c.drawString(x, y, wd)
                if hid:
                    run = [x, x + ww] if run is None else [run[0], x + ww]
                elif run is not None:
                    covers.append((run[0] - 2, y - 3.6, run[1] + 2, y + SIZE * .78))
                    run = None
                x += ww + gap
            if run is not None:
                covers.append((run[0] - 2, y - 3.6, run[1] + 2, y + SIZE * .78))
            y -= LEAD
        boxes[ui] = (LM - 3, y + LEAD - 5, W - RM + 3, top + 2)
        y -= 6
    return y, covers, boxes


def folio(c, n):
    c.setFont(FONT, 9.5)
    c.drawCentredString(W / 2, 40, str(n))


def title_page(c):
    c.setFont("Times-Bold", 30)
    c.drawCentredString(W / 2, 520, TITLE)
    c.setFont("Times-Italic", 16)
    c.drawCentredString(W / 2, 488, SUBTITLE)
    c.setFont(FONT, 14)
    c.drawCentredString(W / 2, 420, AUTHOR)
    c.showPage()


def sticky_png(w, h, text):
    img = Image.new("RGB", (int(w * 3), int(h * 3)), (255, 236, 128))
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
    except OSError:
        f = ImageFont.load_default()
    d.rectangle([0, 0, img.width - 1, img.height - 1], outline=(200, 170, 40), width=4)
    d.text((24, img.height // 2 - 18), text, fill=(90, 60, 10), font=f)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return ImageReader(buf)


def black_png():
    img = Image.new("RGB", (40, 12), (0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return ImageReader(buf)


def page_scan_png(units):
    """A 150 dpi 'scan' rendering of a page with ordinary text (what the reader sees)."""
    scale = 150 / 72
    img = Image.new("L", (int(W * scale), int(H * scale)), 246)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", int(SIZE * scale))
    hf = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", int(HSIZE * scale))
    y = 72 * scale
    for ui in units:
        kind, text = P[ui]
        if kind == "h":
            d.text((LM * scale, y), text, fill=20, font=hf)
            y += 36 * scale
            continue
        line = ""
        for word, _ in words_of(text.replace("{", "").replace("}", "")):
            if d.textlength(line + " " + word, font=f) > (W - LM - RM) * scale:
                d.text((LM * scale, y), line.strip(), fill=25, font=f)
                y += LEAD * scale
                line = word
            else:
                line += " " + word
        d.text((LM * scale, y), line.strip(), fill=25, font=f)
        y += (LEAD + 8) * scale
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=55)
    buf.seek(0)
    return ImageReader(buf)


def build(variant: str) -> dict:
    out = HERE / f"var_{variant}.pdf"
    c = canvas.Canvas(str(out), pagesize=(W, H), pageCompression=1)
    c.setTitle(TITLE)
    c.setAuthor(AUTHOR)
    c.setCreator("Microsoft® Word for Microsoft 365")
    c.setProducer("Microsoft® Word for Microsoft 365")
    title_page(c)
    ann = {}  # page index -> list of (kind, rect)
    mechs = {"d": "cab"}.get(variant, variant * 3)  # cover mechanism per body page
    for pi, units in enumerate(PAGES):
        mech = mechs[pi]
        page_no = pi + 2
        units = list(units)
        y, covers, boxes = draw_page_text(c, units, TOP)
        folio(c, page_no)
        hidden_para = next((u for u in units if P[u][0] == "x"), None)
        if mech == "a":
            c.setFillColorRGB(0, 0, 0)
            for i, (x0, y0, x1, y1) in enumerate(covers):
                if variant == "a" and pi == 2 and i == len(covers) - 1:
                    # Word line shape, 14 pt black, flat caps: stroked not filled
                    c.setStrokeColorRGB(0, 0, 0)
                    c.setLineWidth(y1 - y0 + 1)
                    c.setLineCap(2)
                    mid = (y0 + y1) / 2
                    c.line(x0 + (y1 - y0) / 2, mid, x1 - (y1 - y0) / 2, mid)
                else:
                    c.roundRect(x0, y0, x1 - x0, y1 - y0, 2.5, stroke=0, fill=1)
            if hidden_para is not None:
                x0, y0, x1, y1 = boxes[hidden_para]
                c.setFillColorRGB(1, 0.925, 0.5)
                c.setStrokeColorRGB(.78, .67, .16)
                c.setLineWidth(1)
                c.roundRect(x0, y0, x1 - x0, y1 - y0, 8, stroke=1, fill=1)
                c.setFillColorRGB(.35, .24, .04)
                c.setFont("Helvetica-Oblique", 11)
                c.drawString(x0 + 14, (y0 + y1) / 2 - 4, NOTE)
        elif mech == "b":
            blk = black_png()
            for x0, y0, x1, y1 in covers:
                c.drawImage(blk, x0, y0, x1 - x0, y1 - y0)
            if hidden_para is not None:
                x0, y0, x1, y1 = boxes[hidden_para]
                c.drawImage(sticky_png(x1 - x0, y1 - y0, NOTE), x0, y0, x1 - x0, y1 - y0)
        elif mech == "c":
            ann[page_no - 1] = [("ink", r) for r in covers]
            if hidden_para is not None:
                ann[page_no - 1].append(("stamp", boxes[hidden_para]))
        c.showPage()
    if variant in "bd":
        # page 5: old draft text layer, then the scanned final page pasted on top (full page)
        c.setFont(FONT, SIZE)
        yy = TOP
        for line in layout(words_of(DRAFT), W - LM - RM, 18):
            c.drawString(LM, yy, " ".join(w for w, _ in line))
            yy -= LEAD
        c.drawImage(page_scan_png([]), 0, 0, W, H)  # placeholder replaced below
        c.showPage()
    c.save()
    if variant in "bd":
        _replace_last_page_scan(out)
    if ann:
        _add_annotations(out, ann)
    hidden = ["Thaddeus Quillfeather", "Ambrose Vanterpool", "Cornelius Abernathy-Pryce",
              P[6][1]]
    if variant in "bd":
        hidden.append(DRAFT)
    visible_pages = []
    for units in PAGES:
        page = []
        for u in units:
            kind, text = P[u]
            if kind == "x":
                continue
            page.append(" ".join(w for w, hid in words_of(text) if not hid))
        visible_pages.append(page)
    truth = {"title": TITLE, "author": AUTHOR, "subtitle": SUBTITLE, "pages": visible_pages,
             "hidden": hidden, "note": NOTE,
             "scan_page": 5 if variant in "bd" else None}
    (HERE / f"var_{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    return truth


SCAN_TEXT = [
    "Afterword",
    "This little book was typed from my mother's notebooks in the winter after she died. "
    "The spelling is hers, and so are the opinions.",
]


def _replace_last_page_scan(path: Path) -> None:
    """Swap the placeholder image on the last page for a real page scan."""
    scale = 150 / 72
    img = Image.new("L", (int(W * scale), int(H * scale)), 244)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", int(SIZE * scale))
    hf = ImageFont.truetype("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", int(HSIZE * scale))
    y = 72 * scale
    d.text((LM * scale, y), SCAN_TEXT[0], fill=20, font=hf)
    y += 40 * scale
    line = ""
    for word in SCAN_TEXT[1].split():
        if d.textlength(line + " " + word, font=f) > (W - LM - RM) * scale:
            d.text((LM * scale, y), line.strip(), fill=25, font=f)
            y += LEAD * scale
            line = word
        else:
            line += " " + word
    d.text((LM * scale, y), line.strip(), fill=25, font=f)
    d.text((W / 2 * scale, 744 * scale), "5", fill=25, font=f)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=50)
    pdf = pikepdf.open(path, allow_overwriting_input=True)
    page = pdf.pages[-1]
    for name, xobj in page.Resources.XObject.items():
        if xobj.get("/Subtype") == "/Image":
            xobj.write(buf.getvalue(), filter=pikepdf.Name.DCTDecode)
            xobj.Width, xobj.Height = img.width, img.height
            xobj.ColorSpace = pikepdf.Name.DeviceGray
            xobj.BitsPerComponent = 8
            for key in ("/SMask", "/DecodeParms"):
                if key in xobj:
                    del xobj[key]
    pdf.save(path)


def _add_annotations(path: Path, ann: dict) -> None:
    pdf = pikepdf.open(path, allow_overwriting_input=True)
    for index, items in ann.items():
        page = pdf.pages[index]
        annots = page.obj.get("/Annots") or pdf.make_indirect(pikepdf.Array())
        for kind, (x0, y0, x1, y1) in items:
            if kind == "ink":
                # Edge "Draw": a 13 pt black pen stroke along the line
                wpen = y1 - y0
                mid = (y0 + y1) / 2
                pts = [x0 + wpen / 2, mid, (x0 + x1) / 2, mid + .4, x1 - wpen / 2, mid]
                rect = [x0 - wpen / 2, y0 - 1, x1 + wpen / 2, y1 + 1]
                ap = (f"q 0 0 0 RG {wpen:.2f} w 1 J 1 j {pts[0] - rect[0]:.2f} {pts[1] - rect[1]:.2f} m "
                      f"{pts[2] - rect[0]:.2f} {pts[3] - rect[1]:.2f} l {pts[4] - rect[0]:.2f} {pts[5] - rect[1]:.2f} l S Q")
                stream = pdf.make_stream(ap.encode())
                stream.Type = pikepdf.Name.XObject
                stream.Subtype = pikepdf.Name.Form
                stream.BBox = [0, 0, rect[2] - rect[0], rect[3] - rect[1]]
                a = pikepdf.Dictionary(
                    Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Ink, Rect=rect, F=4,
                    C=[0, 0, 0], BS=pikepdf.Dictionary(W=wpen), InkList=[pts],
                    T=pikepdf.String("Eleanor"), M=pikepdf.String("D:20241103101500+01'00'"),
                    AP=pikepdf.Dictionary(N=stream))
            else:
                # Acrobat custom stamp made from a sticky-note picture
                w, h = x1 - x0, y1 - y0
                img = Image.new("RGB", (int(w * 2), int(h * 2)), (255, 236, 128))
                d = ImageDraw.Draw(img)
                f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 20)
                d.rectangle([0, 0, img.width - 1, img.height - 1], outline=(200, 170, 40), width=3)
                d.text((18, img.height // 2 - 12), NOTE, fill=(90, 60, 10), font=f)
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=80)
                im = pdf.make_stream(buf.getvalue())
                im.Type, im.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
                im.Width, im.Height = img.width, img.height
                im.ColorSpace, im.BitsPerComponent = pikepdf.Name.DeviceRGB, 8
                im.Filter = pikepdf.Name.DCTDecode
                stream = pdf.make_stream(f"q {w:.2f} 0 0 {h:.2f} 0 0 cm /Im0 Do Q".encode())
                stream.Type, stream.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
                stream.BBox = [0, 0, w, h]
                stream.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=im))
                a = pikepdf.Dictionary(
                    Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Stamp, Rect=[x0, y0, x1, y1], F=4,
                    Name=pikepdf.Name("/SBStickyNote"), T=pikepdf.String("Eleanor"),
                    AP=pikepdf.Dictionary(N=stream))
            annots.append(pdf.make_indirect(a))
        page.obj.Annots = annots
    pdf.save(path)


if __name__ == "__main__":
    for v in "abcd":
        build(v)
        print("wrote", v)
