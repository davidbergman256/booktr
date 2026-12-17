"""Generate FB16 inputs: an ordinary digital English booklet saved under a file name whose
emoji was cut in half by a byte-limited zip tool / downloader.

On Windows the stem holds a lone UTF-16 surrogate (e.g. "...Garden \\ud83c" from 🌻 U+1F33B);
on the Linux harness the same accident is an undecodable UTF-8 byte tail (b"\\xf0\\x9f\\x8c"),
which Python surfaces as surrogate escapes "\\udcf0\\udc9f\\udc8c".

  toolsvenv/bin/python make_pdf.py OUTDIR [a|b|c]
    a: "The Sunflower Garden 🌻"[:-1 byte]  (truncated emoji at end of stem)
    b: "Pro mamku 🌻"[:-1 byte] - Copy (2)  (renamed for the reader; no printed title in the name, so
       the file name itself becomes the book title)
    c: "Zahradn\\xed kniha"  (cp1250 byte from a non-UTF-8 zip; Linux-only analogue)
"""
import os
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

TITLE = "The Sunflower Garden"
AUTHOR = "Helen Marsh"
CHAPTERS = [
    ("Chapter One", [
        "The garden behind the old mill had been empty for eleven years when Clara first pushed open its rusted gate.",
        "She found a wooden box of seeds under the potting bench, each packet labelled in her grandmother's careful hand.",
        "By the end of April the first green shoots had pushed through the dark soil along the southern wall.",
    ]),
    ("Chapter Two", [
        "In July the sunflowers stood taller than the fence, and their heavy faces turned slowly to follow the sun.",
        "Neighbours who had never spoken to Clara began to stop at the gate and ask what she had planted.",
        "When the autumn rain came she saved the largest heads to dry in the attic for next spring.",
    ]),
]
NAMES = {
    "a": b"The Sunflower Garden \xf0\x9f\x8c.pdf",
    "b": b"Pro mamku \xf0\x9f\x8c - Copy (2).pdf",
    "c": b"Zahradn\xed kniha - The Sunflower Garden.pdf",
}


def build(path: bytes) -> None:
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName="Times-Roman", fontSize=11, leading=15,
                          firstLineIndent=14, spaceAfter=6)
    story = [Spacer(1, 120), Paragraph(TITLE, ss["Title"]), Spacer(1, 20),
             Paragraph(AUTHOR, ParagraphStyle("a", parent=ss["Normal"], alignment=1, fontSize=14)), PageBreak()]
    for head, paras in CHAPTERS:
        story.append(Paragraph(head, ss["Heading1"]))
        story += [Paragraph(p, body) for p in paras]
        story.append(PageBreak())
    doc = SimpleDocTemplate(os.fsdecode(path), pagesize=A5, title="", author="", creator="Microsoft® Word for Microsoft 365",
                            producer="Microsoft® Word for Microsoft 365")
    doc.build(story)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    for key in (sys.argv[2:] or ["a"]):
        target = os.fsencode(out) + b"/" + NAMES[key]
        build(target)
        print(os.fsdecode(target).encode("unicode_escape").decode())
