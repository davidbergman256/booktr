"""Base document for 18-corrupt-xref: a 6-page English memoir excerpt, Word-like.

Writes base.pdf + truth.json (paragraphs per page) into the directory given as argv[1].
Every body paragraph carries a page-specific tag word (e.g. "Ashcombe" on page 2) so a
reader can tell which source page it came from.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab import rl_config
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer)

rl_config.invariant = 1  # reproducible bytes (fixed dates and /ID)
OUT = Path(sys.argv[1])
FONTS = "/usr/share/fonts/truetype/crosextra/"
pdfmetrics.registerFont(TTFont("Caladea", FONTS + "Caladea-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Caladea-Bold", FONTS + "Caladea-Bold.ttf"))

TITLE = "The Orchard Years"
AUTHOR = "Margaret Ellison"
PAGES = [
    # page 1: title page (handled separately)
    {"heading": "Chapter One: Ashcombe", "paras": [
        "We moved to Ashcombe in the spring of my eighth year, when the lane was still mud and the orchard "
        "behind the cottage had not been pruned for a decade. My father said the trees were older than the "
        "house, and he was probably right.",
        "The cottage at Ashcombe had three rooms downstairs and two under the roof. My sister and I shared the "
        "smaller one, which smelled of apples in autumn and of damp plaster for the rest of the year.",
        "Every morning the postman left his bicycle against the Ashcombe gate and walked the last stretch, "
        "because the ruts were deep enough to swallow a wheel. He brought news, gossip and, once, a goose.",
    ]},
    {"heading": None, "paras": [
        "Our neighbour at Brindle Farm kept bees in white hives along the hedge. She wore no veil and claimed "
        "the bees knew her, which none of us children dared to test for ourselves.",
        "In July the Brindle honey was taken off in a single afternoon. We were allowed to turn the handle of "
        "the extractor, and for days afterwards everything we touched was faintly sticky.",
        "Mother traded our Brindle honey for eggs and, when the hens were laying well, for a bag of flour from "
        "the mill at the bottom of the valley.",
    ], "image": True},
    {"heading": "Chapter Two: The Winter of the Flood", "paras": [
        "The river at Cobbold Bridge rose in the night and by morning it had crossed the lower meadow. We "
        "watched from the bedroom window as fence posts drifted past like slow brown boats.",
        "Father waded out to the Cobbold sheep pen with a lantern and a length of rope. He came back soaked to "
        "the chest, carrying a lamb under each arm and laughing at himself.",
        "For a week the Cobbold road was closed, and the village sent bread across in a rowing boat that the "
        "vicar had borrowed from a cousin who fished on the estuary.",
    ]},
    {"heading": None, "paras": [
        "When the water at Dunmore Lane finally went down it left a line of silt along every wall, a tidemark "
        "that my mother scrubbed at for months and never quite removed.",
        "The Dunmore orchard survived, although two of the oldest trees leaned towards the river ever after, "
        "as though they were still listening for it.",
        "That summer the Dunmore apples were the best we ever had. My father said the flood had fed them, and "
        "for once nobody argued with him about anything.",
    ]},
    {"heading": "Chapter Three: Leaving", "paras": [
        "We left Elverton station on a grey September morning with two trunks, a crate of preserves and the "
        "cat in a basket that she disliked intensely.",
        "From the Elverton train I could see the orchard for perhaps half a minute, a smudge of green above the "
        "hedges, and then the cutting closed around us and it was gone.",
        "I have been back to Elverton only once since then. The cottage is a holiday let now, and somebody has "
        "cut down every one of the apple trees.",
    ]},
]


def illustration(path: Path):
    img = Image.new("RGB", (900, 560), (250, 246, 232))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 380, 900, 560], fill=(120, 160, 80))
    for x in range(60, 900, 160):
        d.rectangle([x + 40, 250, x + 58, 400], fill=(100, 70, 40))
        d.ellipse([x, 140, x + 100, 280], fill=(60, 130, 60))
        for k in range(5):
            d.ellipse([x + 15 + 15 * k, 190 + (k % 2) * 30, x + 27 + 15 * k, 202 + (k % 2) * 30], fill=(200, 30, 30))
    d.polygon([(380, 380), (520, 380), (520, 300), (450, 240), (380, 300)], fill=(220, 210, 190), outline=(60, 40, 30))
    d.rectangle([435, 330, 465, 380], fill=(90, 60, 40))
    img.save(path, "JPEG", quality=80)


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    jpg = OUT / "_orchard.jpg"
    illustration(jpg)
    body = ParagraphStyle("body", fontName="Caladea", fontSize=11, leading=14.5, firstLineIndent=14,
                          spaceAfter=4, alignment=4)
    head = ParagraphStyle("head", fontName="Caladea-Bold", fontSize=16, leading=20, spaceAfter=14, spaceBefore=6)
    title = ParagraphStyle("title", fontName="Caladea-Bold", fontSize=28, leading=34, alignment=1)
    byline = ParagraphStyle("by", fontName="Caladea", fontSize=14, leading=18, alignment=1)
    caption = ParagraphStyle("cap", fontName="Caladea", fontSize=9, leading=11, alignment=1)
    story = [Spacer(1, 140), Paragraph(TITLE, title), Spacer(1, 18), Paragraph(AUTHOR, byline), PageBreak()]
    truth = {"title": TITLE, "author": AUTHOR, "pages": [[TITLE, AUTHOR]]}
    for n, page in enumerate(PAGES):
        texts = []
        if page["heading"]:
            story.append(Paragraph(page["heading"], head))
            texts.append(page["heading"])
        for para in page["paras"]:
            story.append(Paragraph(para, body))
            texts.append(para)
        if page.get("image"):
            story.append(Spacer(1, 8))
            story.append(RLImage(str(jpg), width=300, height=300 * 560 / 900))
            story.append(Paragraph("The orchard behind the cottage, drawn by my sister in 1952.", caption))
            texts.append("The orchard behind the cottage, drawn by my sister in 1952.")
        truth["pages"].append(texts)
        if n < len(PAGES) - 1:
            story.append(PageBreak())
    doc = SimpleDocTemplate(str(OUT / "base.pdf"), pagesize=A5, leftMargin=50, rightMargin=50,
                            topMargin=50, bottomMargin=50, title=TITLE, author=AUTHOR,
                            creator="Microsoft\u00ae Word for Microsoft 365",
                            producer="Microsoft\u00ae Word for Microsoft 365")
    doc.build(story)
    jpg.unlink()
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    build()
