"""Generate the small digital English book used by case 39 (Windows filename edge cases).

The PDF content is ordinary (Word "Save as PDF"-like, Liberation Serif); the niche is the
*filename* the user saved it under. Usage: make_pdf.py OUT_DIR  -> writes base.pdf and the
filename variants listed in VARIANTS (same bytes, different names) into OUT_DIR.
"""
import sys
from reportlab import rl_config
rl_config.invariant = 1  # reproducible bytes
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("LibSerif", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("LibSerifB", FONTS + "LiberationSerif-Bold.ttf"))

BODY = [
    ["The ferry left the harbour an hour before dawn, when the water was still black and the gulls "
     "had not yet begun their quarrel over the fishing boats. Anna stood at the rail with her coat "
     "buttoned to the chin and watched the lights of the town shrink behind her.",
     "She had promised her mother that she would write every Sunday, and she meant to keep the promise, "
     "although she already suspected that the letters would grow shorter as the weeks went by.",
     "On the lower deck a man in a grey cap was mending a net with quick, patient fingers. He nodded to "
     "her as if they had met before, and perhaps they had, years ago, at the market by the old bridge."],
    ["The island was smaller than the map had promised. A single road climbed from the pier to the "
     "lighthouse, passing six cottages, a chapel with a broken bell and a shop that sold everything "
     "from candles to rope.",
     "The keeper's widow met her at the top of the hill. She was a tall woman with a voice that seemed "
     "to come from somewhere far below the ground, and she did not waste a single word on welcome.",
     "That evening Anna climbed the spiral stairs for the first time and counted them: one hundred and "
     "twelve steps, each worn into a shallow bowl by a century of boots."],
]


def build(path: Path):
    styles = {
        "title": ParagraphStyle("t", fontName="LibSerifB", fontSize=24, leading=30, alignment=1, spaceAfter=18),
        "h": ParagraphStyle("h", fontName="LibSerifB", fontSize=16, leading=20, spaceAfter=12),
        "author": ParagraphStyle("a", fontName="LibSerif", fontSize=16, leading=20, alignment=1),
        "p": ParagraphStyle("p", fontName="LibSerif", fontSize=12, leading=16, firstLineIndent=18,
                            spaceAfter=6, alignment=4),
    }
    doc = SimpleDocTemplate(str(path), pagesize=A4, title="The Lighthouse Keeper\u2019s Daughter",
                            author="Margaret Ellison", creator="Microsoft Word")
    story = [Spacer(1, 220), Paragraph("The Lighthouse Keeper\u2019s Daughter", styles["title"]),
             Paragraph("Margaret Ellison", styles["author"]), PageBreak(), Paragraph("Chapter One", styles["h"])]
    for n, chapter in enumerate(BODY):
        if n:
            story += [PageBreak(), Paragraph("Chapter Two", styles["h"])]
        story += [Paragraph(t, styles["p"]) for t in chapter]
    doc.build(story)


# The committed case PDF: an ebook-download style name (Windows keeps it as-is): 160+ chars,
# underscores instead of spaces, URL escapes (%5B/%5D), # & ; and an 8.3-style "~1" tail.
MAIN = ("The_Lighthouse_Keepers_Daughter_-_A_Novel_by_Margaret_Ellison_"
        "(Second_Edition_Revised_and_Expanded_with_Readers_Guide_and_Discussion_Questions)"
        "_%5BEbook%5D_#2_&_notes;_ocr_final_LIGHTH~1.pdf")
# Other names tried on the same bytes (pass on 25300fb unless noted):
#   "nul.pdf" (reserved device stem) -> "Kniha – _nul (česky).pdf"
#   spaces version of MAIN with "- Copy (2)" -> success, but title page prints the filename junk
#   emoji + NFD Czech + Japanese ("\U0001F4DA Maja\u0301k ... \u706F\u53F0 (1).pdf") -> typeset audit
#     failure, but only because --mock pseudo inserts "š" between a letter and its combining
#     accent (not reproducible with a real translator); clean NFD/emoji/CJK titles pass.

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    build(out / "base.pdf")
    data = (out / "base.pdf").read_bytes()
    (out / MAIN).write_bytes(data)
    print("\n".join(sorted(p.name for p in out.iterdir())))
