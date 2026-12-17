"""Generate the 45-portfolio-attachments variants (run: toolsvenv/bin/python make_pdf.py OUTDIR).

The real book (a 6-page digital English novella excerpt, reportlab) is only
present as an EMBEDDED FILE; the visible pages are a wrapper:
  * acrobat-portfolio.pdf : Acrobat PDF Portfolio (/Collection in the catalog,
    /Names/EmbeddedFiles holding the book + a readme.txt) whose only page is
    Acrobat's stock "open this PDF portfolio in Acrobat" placeholder.
  * ill-delivery.pdf      : interlibrary-loan style cover letter (3 short
    paragraphs saying "the article is attached, click the paperclip") with a
    /FileAttachment annotation on page 1 plus /EmbeddedFiles entry -> the book.
  * blank-portfolio.pdf   : /Collection portfolio whose cover page is empty.
Also writes truth.json with the book's body paragraphs.
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pikepdf
from reportlab.lib.pagesizes import A5, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

TITLE = "The Lantern Keeper of Gull Island"
CHAPTERS = {
    "Chapter One: The Storm": [
        "Martha Quill had kept the lantern on Gull Island for eleven winters, and in all that time she had never seen the sea turn the colour of slate before noon.",
        "She climbed the iron stairs twice before breakfast, counting the steps aloud as her father had taught her, because counting kept the wind out of her head.",
        "By the third climb the rain came sideways off the headland, and the gulls that gave the island its name had vanished into the cracks of the cliffs.",
        "From the gallery she saw a fishing boat labouring past the reef, its mast leaning like a tired man, and she knew at once that it would not reach the harbour alone.",
    ],
    "Chapter Two: The Rope": [
        "There was a coil of tarred rope in the oil store, heavy enough to hold a cart horse, and Martha dragged it down to the landing stage with both arms aching.",
        "The boat struck the outer rocks with a sound like a door slammed in an empty church, and two figures scrambled onto the slick stones of the reef.",
        "She tied the rope to the old mooring ring, braced her boots against the granite step, and threw the loose end as far as the wind would allow.",
        "On the fourth throw a hand caught it, and for a long moment the whole weight of the sea seemed to pull against her shoulders.",
    ],
    "Chapter Three: The Morning After": [
        "The two fishermen slept beside the kitchen stove until the storm wore itself out, wrapped in the grey blankets that the lighthouse board sent every spring.",
        "When they woke they asked her name, and then they asked why a woman kept the light alone, and Martha told them that the light had never once asked her that question.",
        "At dawn the sea lay flat and innocent, and the gulls returned to the cliffs as though nothing in the world had happened during the night.",
        "Martha wrote the date in the logbook, added a single line about the rescue, and went upstairs to trim the wick before the next evening came.",
    ],
}


def book_pdf() -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A5, title=TITLE, author="E. M. Harrow",
                            leftMargin=50, rightMargin=50, topMargin=60, bottomMargin=60)
    title = ParagraphStyle("t", fontName="Times-Bold", fontSize=20, leading=24, alignment=1)
    head = ParagraphStyle("h", fontName="Times-Bold", fontSize=15, leading=19, spaceAfter=12)
    body = ParagraphStyle("b", fontName="Times-Roman", fontSize=11, leading=14.5, firstLineIndent=14,
                          spaceAfter=4, alignment=4)
    story = [Spacer(1, 120), Paragraph(TITLE, title), Spacer(1, 20),
             Paragraph("E. M. Harrow", ParagraphStyle("a", parent=title, fontSize=13, fontName="Times-Roman")),
             PageBreak()]
    for heading, paras in CHAPTERS.items():
        story.append(Paragraph(heading, head))
        story.extend(Paragraph(p, body) for p in paras)
        story.append(PageBreak())
    doc.build(story)
    return buf.getvalue()


def wrapper_page(lines: list[tuple[str, str, float]], pagesize=letter) -> bytes:
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=pagesize)
    c.setTitle("")
    y = pagesize[1] - 90
    for font, text, size in lines:
        c.setFont(font, size)
        # crude wrap
        words, line = text.split(), ""
        for word in words:
            if c.stringWidth(line + " " + word, font, size) > pagesize[0] - 144:
                c.drawString(72, y, line.strip()); y -= size * 1.35; line = ""
            line += " " + word
        if line.strip():
            c.drawString(72, y, line.strip()); y -= size * 1.35
        y -= size * .9
    c.showPage()
    c.save()
    return buf.getvalue()


def embed(pdf: pikepdf.Pdf, name: str, data: bytes, mime: str, desc: str) -> pikepdf.Dictionary:
    stream = pikepdf.Stream(pdf, data)
    stream.Type = pikepdf.Name.EmbeddedFile
    stream.Subtype = pikepdf.Name("/" + mime.replace("/", "#2F"))
    stream.Params = pikepdf.Dictionary(Size=len(data), ModDate="D:20231104101500Z")
    spec = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Filespec, F=name, UF=name, Desc=desc,
        EF=pikepdf.Dictionary(F=stream, UF=stream), AFRelationship=pikepdf.Name.Data))
    return spec


def finish(cover: bytes, files: list[tuple[str, bytes, str, str]], out: Path, collection: bool, annot: bool) -> None:
    pdf = pikepdf.open(io.BytesIO(cover))
    specs = [embed(pdf, *f) for f in files]
    names = pikepdf.Array()
    for (name, *_), spec in zip(files, specs):
        names.extend([pikepdf.String(name), spec])
    pdf.Root.Names = pikepdf.Dictionary(EmbeddedFiles=pikepdf.Dictionary(Names=names))
    pdf.Root.AF = pikepdf.Array(specs)
    if collection:
        pdf.Root.Collection = pikepdf.Dictionary(
            Type=pikepdf.Name.Collection, View=pikepdf.Name.D, D=pikepdf.String(files[0][0]),
            Schema=pikepdf.Dictionary(
                FileName=pikepdf.Dictionary(Subtype=pikepdf.Name.F, N="Name", O=1, V=True),
                Desc=pikepdf.Dictionary(Subtype=pikepdf.Name.Desc, N="Description", O=2, V=True),
                Size=pikepdf.Dictionary(Subtype=pikepdf.Name.Size, N="Size", O=3, V=True)),
            Sort=pikepdf.Dictionary(S=pikepdf.Name.FileName, A=True))
        pdf.Root.PageMode = pikepdf.Name.UseAttachments
    if annot:
        page = pdf.pages[0]
        ann = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.FileAttachment,
            Rect=[72, 540, 92, 565], Name=pikepdf.Name.PushPin, FS=specs[0],
            Contents=files[0][3], T="ILL Office", F=4))
        page.Annots = pikepdf.Array([ann])
        pdf.Root.PageMode = pikepdf.Name.UseAttachments
    pdf.docinfo["/Producer"] = "Adobe Acrobat Pro 23.6.20320"
    pdf.save(out)


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    book = book_pdf()
    readme = b"Gull Island excerpt - reading group pack. Open the PDF for the text.\r\n"
    files = [("The Lantern Keeper of Gull Island.pdf", book, "application/pdf", "Full text of the novella excerpt"),
             ("readme.txt", readme, "text/plain", "Reading group notes")]
    acrobat = wrapper_page([
        ("Helvetica-Bold", "For the best experience, open this PDF portfolio in Acrobat X or Adobe Reader X, or later.", 14),
        ("Helvetica", "Get Adobe Reader Now!", 12)])
    finish(acrobat, files, out / "acrobat-portfolio.pdf", collection=True, annot=False)
    letter_page = wrapper_page([
        ("Helvetica-Bold", "Interlibrary Loan Electronic Delivery", 16),
        ("Helvetica", "The item you requested is attached to this PDF file. This first page is only a delivery cover sheet and is not part of the requested text.", 11),
        ("Helvetica", "To read the item, open the Attachments panel in Adobe Reader (the paperclip icon on the left side of the window) and double-click the file named The Lantern Keeper of Gull Island.pdf.", 11),
        ("Helvetica", "Please note that this delivery will expire thirty days after it was sent. Material supplied under copyright law may be used for private study only.", 11),
        ("Helvetica-Oblique", "Request number 4417825. Lending library: Harbour County Public Library.", 10)])
    finish(letter_page, files[:1], out / "ill-delivery.pdf", collection=False, annot=True)
    blank = wrapper_page([])
    finish(blank, files, out / "blank-portfolio.pdf", collection=True, annot=False)
    truth = {"title": TITLE, "chapters": list(CHAPTERS), "paragraphs": [p for ps in CHAPTERS.values() for p in ps]}
    (out / "truth.json").write_text(json.dumps(truth, indent=1), "utf-8")


if __name__ == "__main__":
    main()
