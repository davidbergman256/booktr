"""Generate no-ToUnicode subset-font book excerpts (synthetic, original text).

Variants:
  A  reportlab simple TrueType subsets (Georgia), ToUnicode removed. Running header
     and folio stay in Helvetica (standard 14, readable) - like a book whose body
     face was re-embedded by a print driver while the header used a base font.
  B  like A, but the body font is additionally flagged Symbolic with a
     /Differences encoding of meaningless glyph names (/g1, /g2 ...), the classic
     "Word -> old PDF printer" output where nothing maps back to Unicode.
  C  fpdf2 Type0/Identity-H CIDFontType2 (Georgia), ToUnicode removed.
Writes vA.pdf, vB.pdf, vC.pdf and truth.json (paragraphs per page).
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FONT = "/System/Library/Fonts/Supplemental/Georgia.ttf"
FONT_B = "/System/Library/Fonts/Supplemental/Georgia Bold.ttf"

PAGES = [
    {"heading": "Chapter One: The Keeper of Gull Point",
     "paras": [
         "The lighthouse at Gull Point had been dark for eleven years when Margaret Ellison "
         "first climbed its spiral stair. Rust had eaten the railings, and the great lens lay "
         "under a canvas sheet that smelled of salt, tar and long neglect.",
         "She had come north with two suitcases, a box of seed packets and a letter from the "
         "harbour board promising a modest salary, a cottage with a sound roof and all the "
         "firewood she could gather from the beach below the cliffs.",
         "The village children watched her from the sea wall each morning. They had heard "
         "that the new keeper talked to the gulls and kept a ledger of every ship that passed, "
         "and both rumours, as it happened, were perfectly true.",
     ]},
    {"heading": None,
     "paras": [
         "By the end of October she had scraped and painted the gallery, replaced three cracked "
         "panes and taught herself to trim a wick by lamplight. The fishermen began to nod to "
         "her on the quay, which in that village was nearly a proposal of marriage.",
         "The first storm of winter arrived on a Tuesday. It came in low and grey from the "
         "west, flattening the dune grass and driving the gulls inland, and by nightfall the "
         "waves were breaking white over the rocks at the foot of the tower.",
         "Margaret lit the lamp at four o'clock and did not leave the lantern room until dawn. "
         "Twice she thought she saw a light far out on the water, and twice it vanished before "
         "she could reach the telescope that stood beside the logbook.",
         "In the morning a small boat lay upturned on the shingle, and a boy of perhaps twelve "
         "sat beside it wrapped in a sail, shivering, silent and very much alive.",
     ]},
    {"heading": None,
     "paras": [
         "He would not say his name for three days. He ate porridge with great seriousness, "
         "studied the charts pinned above the stove and followed her up the stair each evening "
         "as though the climb were a duty he had been born to perform.",
         "On the fourth day he pointed to a bay on the chart and said one word, Kilbrannan, and "
         "Margaret understood that somewhere beyond the headland a family was waiting for news "
         "that the sea had not taken everything after all.",
         "She wrote to the harbour board that same afternoon. The letter was short and plain, "
         "and it ended with a request that she had never imagined making: permission to keep "
         "an apprentice at the light for as long as he wished to stay.",
     ]},
]
HEADER = "THE KEEPER OF GULL POINT"


def build_reportlab(path: Path):
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("BodySerif", FONT))
    pdfmetrics.registerFont(TTFont("BodySerif-Bold", FONT_B))
    w, h = A5
    c = canvas.Canvas(str(path), pagesize=A5)
    c.setTitle("The Keeper of Gull Point")
    c.setCreator("Microsoft Word")
    c.setProducer("Acrobat PDFWriter 4.0 for Windows NT")
    body = ParagraphStyle("b", fontName="BodySerif", fontSize=10.5, leading=14.5,
                          firstLineIndent=14, alignment=4)
    head = ParagraphStyle("h", fontName="BodySerif-Bold", fontSize=15, leading=19, alignment=1)
    margin = 50
    for n, page in enumerate(PAGES, 1):
        y = h - 52
        if n > 1:
            c.setFont("Helvetica", 7.5)
            c.drawCentredString(w / 2, h - 32, HEADER)
        if page["heading"]:
            p = Paragraph(page["heading"], head)
            pw, ph = p.wrap(w - 2 * margin, h)
            y -= 40
            p.drawOn(c, margin, y - ph)
            y -= ph + 24
        for text in page["paras"]:
            p = Paragraph(text, body)
            pw, ph = p.wrap(w - 2 * margin, h)
            p.drawOn(c, margin, y - ph)
            y -= ph + 4
        c.setFont("Helvetica", 8)
        c.drawCentredString(w / 2, 30, str(n))
        c.showPage()
    c.save()


def strip_tounicode(path: Path, symbolic_differences=False):
    import pikepdf
    pdf = pikepdf.open(path, allow_overwriting_input=True)
    seen = set()
    for page in pdf.pages:
        fonts = page.Resources.get("/Font", {})
        for name, font in fonts.items():
            if font.objgen in seen:
                continue
            seen.add(font.objgen)
            base = str(font.get("/BaseFont", ""))
            if "Helvetica" in base:
                continue
            if "/ToUnicode" in font:
                del font["/ToUnicode"]
            for desc in font.get("/DescendantFonts", []):
                if "/CIDToGIDMap" in desc and False:
                    pass
            if symbolic_differences and font.get("/Subtype") == "/TrueType":
                fc, lc = int(font.FirstChar), int(font.LastChar)
                diffs = [fc] + [pikepdf.Name(f"/g{i}") for i in range(fc, lc + 1)]
                font["/Encoding"] = pikepdf.Dictionary(Type=pikepdf.Name.Encoding,
                                                       Differences=pikepdf.Array(diffs))
                fd = font.FontDescriptor
                fd["/Flags"] = 4  # Symbolic
    pdf.save(path)


def build_fpdf(path: Path):
    from fpdf import FPDF
    pdf = FPDF(format="A5", unit="pt")
    pdf.set_creator("Microsoft Word")
    pdf.set_producer("Microsoft: Print To PDF")
    pdf.add_font("BodySerif", "", FONT)
    pdf.add_font("BodySerif", "B", FONT_B)
    pdf.set_margins(50, 50, 50)
    pdf.set_auto_page_break(False)
    for n, page in enumerate(PAGES, 1):
        pdf.add_page()
        if n > 1:
            pdf.set_font("Helvetica", size=7.5)
            pdf.set_xy(0, 26)
            pdf.cell(pdf.w, 10, HEADER, align="C")
        y = 60
        if page["heading"]:
            pdf.set_font("BodySerif", "B", 15)
            pdf.set_xy(50, 92)
            pdf.multi_cell(pdf.w - 100, 19, page["heading"], align="C")
            y = pdf.get_y() + 24
        pdf.set_font("BodySerif", "", 10.5)
        for text in page["paras"]:
            pdf.set_xy(50, y)
            pdf.multi_cell(pdf.w - 100, 14.5, "    " + text, align="J")
            y = pdf.get_y() + 4
        pdf.set_font("Helvetica", size=8)
        pdf.set_xy(0, pdf.h - 38)
        pdf.cell(pdf.w, 10, str(n), align="C")
    pdf.output(str(path))


if __name__ == "__main__":
    which = sys.argv[1:] or ["A", "B", "C"]
    if "A" in which:
        build_reportlab(HERE / "vA.pdf"); strip_tounicode(HERE / "vA.pdf")
    if "B" in which:
        build_reportlab(HERE / "vB.pdf"); strip_tounicode(HERE / "vB.pdf", symbolic_differences=True)
    if "C" in which:
        build_fpdf(HERE / "vC.pdf"); strip_tounicode(HERE / "vC.pdf")
    (HERE / "truth.json").write_text(json.dumps(PAGES, indent=1), "utf-8")


def cipher_codes(path: Path, seed=1909):
    """Variant D: re-encode the subset fonts with a scrambled letter encoding.

    The page renders identical English (the embedded cmap maps each new code to
    the original glyph, Widths are permuted to match) but, with no ToUnicode,
    every extractor returns printable letter salad such as "Kxu jmhxkxfazu".
    This is what font-obfuscating e-book exporters and some legacy RIPs emit.
    """
    import io
    import random
    import string
    import pikepdf
    from fontTools.ttLib import TTFont as FT

    letters = list(string.ascii_letters)
    rng = random.Random(seed)
    shuffled = letters[:]
    while any(a == b for a, b in zip(letters, shuffled)):
        rng.shuffle(shuffled)
    enc = {ord(a): ord(b) for a, b in zip(letters, shuffled)}  # original code -> new code
    table = bytes(enc.get(i, i) for i in range(256))

    pdf = pikepdf.open(path, allow_overwriting_input=True)
    targets = set()
    done = set()
    for page in pdf.pages:
        for name, font in page.Resources.Font.items():
            if font.get("/Subtype") != "/TrueType":
                continue
            targets.add(str(name))
            if font.objgen in done:
                continue
            done.add(font.objgen)
            fd = font.FontDescriptor
            tt = FT(io.BytesIO(fd.FontFile2.read_bytes()))
            for st in tt["cmap"].tables:
                st.cmap = {enc.get(c, c): g for c, g in st.cmap.items()}
            buf = io.BytesIO(); tt.save(buf)
            fd.FontFile2.write(buf.getvalue())
            fc = int(font.FirstChar)
            old = [float(x) for x in font.Widths]
            new = old[:]
            for o, n in enc.items():
                if fc <= o < fc + len(old) and fc <= n < fc + len(old):
                    new[n - fc] = old[o - fc]
            font.Widths = pikepdf.Array(new)
            if "/ToUnicode" in font:
                del font["/ToUnicode"]
        ops = pikepdf.parse_content_stream(page)
        cur = None
        out = []
        for operands, op in ops:
            if str(op) == "Tf":
                cur = str(operands[0])
            elif cur in targets and str(op) in ("Tj", "'", '"', "TJ"):
                fixed = []
                for o in operands:
                    if isinstance(o, pikepdf.String):
                        o = pikepdf.String(bytes(o).translate(table))
                    elif isinstance(o, pikepdf.Array):
                        o = pikepdf.Array([pikepdf.String(bytes(x).translate(table))
                                           if isinstance(x, pikepdf.String) else x for x in o])
                    fixed.append(o)
                operands = fixed
            out.append((operands, op))
        page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
    pdf.save(path)


if __name__ == "__main__" and "D" in (sys.argv[1:] or ["D"]):
    build_reportlab(HERE / "vD.pdf"); cipher_codes(HERE / "vD.pdf")
