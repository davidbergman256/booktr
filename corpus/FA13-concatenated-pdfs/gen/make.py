"""Generator for FA13-concatenated-pdfs: two complete PDFs byte-joined into one file.

Scenario: the user had a short English novella as two PDFs ("part1.pdf" = title page, chapters 1-2
with an illustration; "part2.pdf" = chapters 3-4) and joined them on Windows with
`copy /b part1.pdf+part2.pdf book.pdf`. The result has two %PDF headers, two xref tables,
two trailers and two %%EOF; part 2's xref offsets are relative to its own start (copy /b never
rewrites them), and both parts reuse the same object numbers (1 0 obj, 2 0 obj, ...).
Viewers (PDFium/Edge, Acrobat repair) show only the LAST document: part 1 disappears.

Variants (argv[1] = output dir):
  a_copyb_word.pdf       both halves Word-like, classic xref tables (reportlab), joined raw.
  b_copyb_xrefstream.pdf both halves PDF 1.5 with object streams + xref streams (Word 2013+/
                         "Microsoft Print to PDF" style, re-saved via pikepdf), joined raw.
  c_copyb_three.pdf      three parts (front matter + ch 1-2 / ch 3 / ch 4) -> only the last survives.
Writes truth.json: {"parts": [[page texts...], ...]} for a_ (parts 1,2) and the 3-way split.
"""
import io
import json
import sys
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw
from reportlab import rl_config
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

rl_config.invariant = 1
OUT = Path(sys.argv[1])
FONTS = "/usr/share/fonts/truetype/crosextra/"
pdfmetrics.registerFont(TTFont("Carlito", FONTS + "Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", FONTS + "Carlito-Bold.ttf"))

TITLE = "The Salt Road"
AUTHOR = "Thomas Albright"
CAPTION = "The salt pans at Harrowmere at low tide, from an engraving of 1871."
# Each body page carries a unique tag word so the oracle can tell which source page text came from.
CHAPTERS = [
    ("Chapter One: Harrowmere", [
        ["The village of Harrowmere stood at the end of the salt road, where the marsh gave way to grey mud "
         "and the sea came in twice a day without much enthusiasm.",
         "My grandfather worked the Harrowmere pans for forty years. He said the salt knew when it was being "
         "watched, and that it only crystallised properly when everyone had gone home for supper.",
         "Visitors to Harrowmere rarely stayed longer than an afternoon. There was a chapel, a public house and "
         "a row of cottages, and the wind took care of anything else."],
        ["Behind the Quillon sheds lay the boiling house, a low building of tarred planks that smoked from "
         "September to March and smelled of seaweed and woodsmoke in equal measure.",
         "The Quillon brothers ran the boiling house and argued about everything except the price of coal, "
         "which they agreed was a scandal and the fault of people in London."],
    ], True),
    ("Chapter Two: The Carters", [
        ["Salt left Brackenford on carts drawn by two patient horses called Duke and Matilda. The carters sang "
         "to keep themselves awake and the horses ignored them completely.",
         "The Brackenford carters knew every pothole on the road by name. One of them, a deep hole near the "
         "milestone, was called the Bishop, for reasons nobody could remember.",
         "When the railway reached Brackenford the carters went quiet for a whole winter, and then most of "
         "them found work on the new line, laying the sleepers they had sworn to hate."],
    ], False),
    ("Chapter Three: The Storm Tide", [
        ["In the autumn of the storm tide the sea at Wexcombe came over the bank in a single grey sheet and "
         "filled the pans to the brim with water that was suddenly worthless.",
         "My grandfather stood on the Wexcombe sluice gate all night with a lantern, shouting the depth to men "
         "who could not hear him over the wind and did not need to.",
         "By morning the Wexcombe pans were a lake. Gulls sat on it in long rows, facing the same way, as if "
         "waiting for somebody to explain what had happened."],
        ["It took the whole of Orlington parish two months to dig the channels clear. The children were let "
         "out of school to help and considered it the best winter of their lives.",
         "The Orlington vicar preached a sermon on patience that was much admired, and then went out in his "
         "boots and dug alongside everyone else until dark."],
    ], False),
    ("Chapter Four: The Last Season", [
        ["The last season at Pellinghurst was a good one, which made it harder. The salt came up white and "
         "dry, and the carts went out full every morning until the end of August.",
         "In September the Pellinghurst company sent a letter that was read aloud in the public house. "
         "Afterwards nobody said very much, and the landlord did not charge for the second round.",
         "I still have a jar of Pellinghurst salt on my kitchen shelf. I have never opened it, and I do not "
         "suppose I ever will."],
    ], False),
]


def illustration() -> bytes:
    img = Image.new("RGB", (900, 520), (236, 232, 220))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 900, 200], fill=(200, 214, 226))
    for i, x in enumerate(range(20, 900, 150)):
        d.rectangle([x, 260 + (i % 2) * 20, x + 120, 420], fill=(245, 245, 240), outline=(90, 90, 90), width=3)
    d.polygon([(600, 230), (760, 230), (760, 150), (680, 100), (600, 150)], fill=(120, 90, 60))
    d.line([(0, 440), (900, 470)], fill=(60, 60, 60), width=4)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


STYLES = dict(
    body=ParagraphStyle("body", fontName="Carlito", fontSize=11, leading=14.5, firstLineIndent=14,
                        spaceAfter=4, alignment=4),
    head=ParagraphStyle("head", fontName="Carlito-Bold", fontSize=16, leading=20, spaceAfter=14, spaceBefore=6),
    title=ParagraphStyle("title", fontName="Carlito-Bold", fontSize=28, leading=34, alignment=1),
    by=ParagraphStyle("by", fontName="Carlito", fontSize=14, leading=18, alignment=1),
    cap=ParagraphStyle("cap", fontName="Carlito", fontSize=9, leading=11, alignment=1),
)


def half(chapters, with_title: bool, doc_title: str) -> tuple[bytes, list[list[str]]]:
    jpg = OUT / "_salt.jpg"
    jpg.write_bytes(illustration())
    story, pages = [], []
    if with_title:
        story += [Spacer(1, 140), Paragraph(TITLE, STYLES["title"]), Spacer(1, 18),
                  Paragraph(AUTHOR, STYLES["by"]), PageBreak()]
        pages.append([TITLE, AUTHOR])
    for ci, (heading, chunks, image) in enumerate(chapters):
        for pi, paras in enumerate(chunks):
            texts = []
            if pi == 0:
                story.append(Paragraph(heading, STYLES["head"]))
                texts.append(heading)
            for p in paras:
                story.append(Paragraph(p, STYLES["body"]))
                texts.append(p)
            if image and pi == len(chunks) - 1:
                story += [Spacer(1, 8), RLImage(str(jpg), width=300, height=300 * 520 / 900),
                          Paragraph(CAPTION, STYLES["cap"])]
                texts.append(CAPTION)
            pages.append(texts)
            if not (ci == len(chapters) - 1 and pi == len(chunks) - 1):
                story.append(PageBreak())
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A5, leftMargin=50, rightMargin=50, topMargin=50, bottomMargin=50,
                      title=doc_title, author=AUTHOR, creator="Microsoft\u00ae Word for Microsoft 365",
                      producer="Microsoft\u00ae Word for Microsoft 365").build(story)
    jpg.unlink()
    return buf.getvalue(), pages


def objstm(data: bytes) -> bytes:
    """Re-save as PDF 1.5 with object streams and an xref stream (Word 2013+ style)."""
    with pikepdf.open(io.BytesIO(data)) as pdf:
        out = io.BytesIO()
        pdf.save(out, object_stream_mode=pikepdf.ObjectStreamMode.generate, deterministic_id=True,
                 min_version="1.5")
        return out.getvalue()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    p1, t1 = half(CHAPTERS[:2], True, f"{TITLE} (part 1)")
    p2, t2 = half(CHAPTERS[2:], False, f"{TITLE} (part 2)")
    (OUT / "a_copyb_word.pdf").write_bytes(p1 + p2)               # copy /b part1.pdf+part2.pdf
    (OUT / "b_copyb_xrefstream.pdf").write_bytes(objstm(p1) + objstm(p2))
    q1, u1 = half(CHAPTERS[:2], True, f"{TITLE} (1)")
    q2, u2 = half(CHAPTERS[2:3], False, f"{TITLE} (2)")
    q3, u3 = half(CHAPTERS[3:], False, f"{TITLE} (3)")
    (OUT / "c_copyb_three.pdf").write_bytes(q1 + q2 + q3)
    # Controls (not committed): each part alone, and a properly merged book.
    if len(sys.argv) > 2 and sys.argv[2] == "--controls":
        (OUT / "runs").mkdir(exist_ok=True)
        merged = pikepdf.new()
        for part in (p1, p2):
            merged.pages.extend(pikepdf.open(io.BytesIO(part)).pages)
        merged.save(OUT / "runs" / "control_merged.pdf")
    truth = {"title": TITLE, "author": AUTHOR, "caption": CAPTION,
             "parts": {"a": [t1, t2], "b": [t1, t2], "c": [u1, u2, u3]}}
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
