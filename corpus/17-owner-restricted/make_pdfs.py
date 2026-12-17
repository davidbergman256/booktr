"""Generate owner-password-only (permissions-restricted) English book PDFs.

All variants OPEN WITHOUT A PASSWORD (empty user password) but are encrypted with an
owner password and deny copy/extract, print, modify (as Acrobat "Restrict editing and
printing", library e-book exporters and some publishers' "secured" PDFs do).

  a_aes256_restricted.pdf  - AES-256 (R6), all permissions denied, object streams,
                             embedded TrueType text, illustration, web link.
  b_aes256_annots.pdf      - as (a) plus a previous reader's typewriter (FreeText)
                             note and a filled AcroForm text field ("Reader's name"),
                             added before the restrictions were applied.
  c_aes256_r5.pdf          - Acrobat 9 style AES-256 (deprecated R5), EncryptMetadata false.
  e_aes256_edited.pdf      - THE CASE PDF: (d) plus one incremental update, saved by a tool that
                             ignores encryption, with a new document-info dictionary (title/author
                             fixed) and a publisher web link on the last page, both written in
                             CLEAR TEXT although the file is AES-256 encrypted.
  f_aes256_link_added.pdf  - (d) plus only the clear-text link annotation update.
  d_aes256_plain_empty_info.pdf - as (a) with a classic xref table, where the securing tool
                             wrote the document-info /Subject and /Keywords as plain empty
                             strings "()" instead of encrypted ones (a common producer bug that
                             Acrobat, Edge, Chrome/PDFium, MuPDF and qpdf all tolerate).
Run with the tools venv: python make_pdfs.py
"""
import io
import re
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
TITLE = "The Lighthouse Keeper's Daughter"

CH1 = [
    "Every evening at a quarter past six, Annie climbed the one hundred and twelve steps of the Gull Point lighthouse with a can of paraffin in one hand and a cloth in the other.",
    "Her father had kept the light for thirty years, and in all that time the lamp had never failed, not even on the night of the great storm when the sea came over the rocks and into the kitchen.",
    "She polished the brass until she could see her own face in it, trimmed the wick with the small silver scissors, and wrote the hour in the logbook in her careful, rounded hand.",
    "From the gallery she could see the fishing boats coming home, their sails dark against the orange sky, and she counted them one by one until every boat was safely inside the harbour.",
]
CH2 = [
    "The letter arrived on a Tuesday, carried up the cliff path by the postman, who was out of breath and complained, as he always did, that nobody sensible would build a house so far from the road.",
    "It was from the Lighthouse Board in Edinburgh. The light at Gull Point was to be fitted with an automatic lamp, and a keeper would no longer be needed after the end of the summer.",
    "Annie read the letter twice and then folded it into a small square and put it in her apron pocket, where it stayed for three days before she found the courage to show it to her father.",
    "He read it slowly, nodded once, and went outside to look at the sea for a long time. When he came back in, he said only that the kettle should be put on, because there was much to think about.",
]
CH3 = [
    "On the last night of August the whole village walked up the cliff path carrying lanterns, and for one hour the lighthouse was surrounded by small yellow lights, like a second harbour on the hill.",
    "Annie climbed the steps for the final time and lit the lamp as she had done thousands of times before, and when the beam swept across the water the people below cheered and waved their hats.",
    "Years later, when she had a house of her own in the town, she still woke at a quarter past six every evening and looked towards the point, where the light went on turning without her.",
]


def illustration() -> bytes:
    img = Image.new("RGB", (600, 400), (205, 225, 240))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 280, 600, 400], fill=(60, 90, 130))
    d.polygon([(0, 300), (180, 230), (330, 300)], fill=(110, 100, 90))
    d.polygon([(250, 260), (290, 70), (330, 70), (370, 260)], fill=(240, 240, 235), outline=(40, 40, 40))
    for y in (110, 160, 210):
        d.rectangle([270 + (y - 70) // 10, y, 350 - (y - 70) // 10, y + 18], fill=(190, 40, 40))
    d.rectangle([280, 45, 340, 70], fill=(255, 220, 90), outline=(40, 40, 40))
    d.polygon([(275, 45), (310, 20), (345, 45)], fill=(40, 40, 40))
    d.polygon([(340, 55), (600, 0), (600, 110)], fill=(255, 245, 180))
    for i in range(30):
        d.line([(i * 20, 330 + (i % 3) * 15), (i * 20 + 12, 330 + (i % 3) * 15)], fill=(200, 220, 240), width=2)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def build_book() -> bytes:
    pdfmetrics.registerFont(TTFont("LiberationSerif", str(FONTS / "LiberationSerif-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("LiberationSerif-Bold", str(FONTS / "LiberationSerif-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("LiberationSerif-Italic", str(FONTS / "LiberationSerif-Italic.ttf")))
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="LiberationSerif", fontSize=10.5,
                          leading=14, firstLineIndent=12, spaceAfter=4)
    head = ParagraphStyle("head", parent=ss["Heading2"], fontName="LiberationSerif-Bold", fontSize=15,
                          leading=19, spaceBefore=6, spaceAfter=10)
    title = ParagraphStyle("title", parent=ss["Title"], fontName="LiberationSerif-Bold", fontSize=22, leading=28)
    sub = ParagraphStyle("sub", parent=ss["Normal"], fontName="LiberationSerif-Italic", fontSize=12,
                         leading=16, alignment=1)
    cap = ParagraphStyle("cap", parent=ss["Normal"], fontName="LiberationSerif-Italic", fontSize=9,
                         leading=11, alignment=1, spaceBefore=4, spaceAfter=8)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=TITLE, author="Margaret Ross",
                            creator="Acrobat PDFMaker 23 for Word", producer="Adobe PDF Library 23.1.175")
    story = [Spacer(1, 50 * mm), Paragraph(TITLE, title), Spacer(1, 6 * mm),
             Paragraph("A short story by Margaret Ross", sub), Spacer(1, 4 * mm),
             Paragraph('Published by Harbour Lights Press &#183; <link href="https://example.org/harbour-lights">'
                       'harbourlights.example.org</link>', sub), PageBreak(),
             Paragraph("Chapter One: The Lamp", head)]
    story += [Paragraph(p, body) for p in CH1]
    story += [RLImage(io.BytesIO(illustration()), width=90 * mm, height=60 * mm),
              Paragraph("The Gull Point light, drawn by the author.", cap)]
    story += [PageBreak(), Paragraph("Chapter Two: The Letter", head)]
    story += [Paragraph(p, body) for p in CH2]
    story += [PageBreak(), Paragraph("Chapter Three: The Last Night", head)]
    story += [Paragraph(p, body) for p in CH3]

    def folio(canvas, d):
        if d.page > 1:
            canvas.setFont("LiberationSerif", 9)
            canvas.drawCentredString(A5[0] / 2, 10 * mm, str(d.page))
    doc.build(story, onFirstPage=folio, onLaterPages=folio)
    return buf.getvalue()


def add_reader_annotations(pdf: pikepdf.Pdf):
    """A typewriter note and a filled form field, as a previous owner added them in Acrobat."""
    page = pdf.pages[3]
    helv = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                                BaseFont=pikepdf.Name.Helvetica,
                                                Encoding=pikepdf.Name.WinAnsiEncoding))
    note_text = "Read aloud to Grandma, Christmas 2019."
    ap = pdf.make_stream(f"BT /Helv 9 Tf 0 0 0.6 rg 2 4 Td ({note_text}) Tj ET".encode(),
                         Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=[0, 0, 200, 16],
                         Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(Helv=helv)))
    free = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.FreeText, Rect=[60, 120, 260, 136], F=4,
        Contents=pikepdf.String(note_text), DA=pikepdf.String("/Helv 9 Tf 0 0 0.6 rg"),
        IT=pikepdf.Name.FreeTextTypewriter, AP=pikepdf.Dictionary(N=ap)))
    field_ap = pdf.make_stream(b"/Tx BMC BT /Helv 10 Tf 0 g 2 5 Td (Annie M. Ross) Tj ET EMC",
                               Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Form, BBox=[0, 0, 160, 18],
                               Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(Helv=helv)))
    p1 = pdf.pages[0]
    field = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget, FT=pikepdf.Name.Tx, T=pikepdf.String("ReaderName"),
        TU=pikepdf.String("This book belongs to"), V=pikepdf.String("Annie M. Ross"), Rect=[150, 60, 310, 78],
        F=4, DA=pikepdf.String("/Helv 10 Tf 0 g"), P=p1.obj, AP=pikepdf.Dictionary(N=field_ap)))
    page.obj.Annots = page.obj.get("/Annots", pikepdf.Array())
    page.obj.Annots.append(free)
    p1.obj.Annots = p1.obj.get("/Annots", pikepdf.Array())
    p1.obj.Annots.append(field)
    pdf.Root.AcroForm = pikepdf.Dictionary(Fields=[field], DA=pikepdf.String("/Helv 0 Tf 0 g"),
                                           DR=pikepdf.Dictionary(Font=pikepdf.Dictionary(Helv=helv)))


NONE = pikepdf.Permissions(accessibility=False, extract=False, modify_annotation=False, modify_assembly=False,
                           modify_form=False, modify_other=False, print_lowres=False, print_highres=False)


def _plain_empty_info_strings(data: bytes, info_num: int, keys=(b"Subject", b"Keywords")) -> bytes:
    """Replace encrypted Info strings by unencrypted "()" and rebuild the classic xref table."""
    head = re.search(rb"\n%d 0 obj" % info_num, data)
    end = data.index(b"endobj", head.end())
    obj = data[head.end():end]
    for key in keys:
        obj, n = re.subn(rb"/" + key + rb"\s*(<[0-9a-fA-F\s]*>|\((?:\\.|[^\\)])*\))", b"/" + key + b" ()", obj)
        assert n == 1, key
    data = data[:head.end()] + obj + data[end:]
    xref = data.rindex(b"\nxref\n") + 1
    m = re.match(rb"xref\n0 (\d+)\n", data[xref:])
    count = int(m.group(1))
    entries = [b"0000000000 65535 f \n"]
    for num in range(1, count):
        pos = re.search(rb"\n%d 0 obj" % num, data).start() + 1
        entries.append(b"%010d 00000 n \n" % pos)
    table_start = xref + m.end()
    table_end = table_start + 20 * count
    data = data[:table_start] + b"".join(entries) + data[table_end:]
    return re.sub(rb"startxref\n\d+", b"startxref\n%d" % xref, data)


def _plain_update(data: bytes, title: str | None, author: str | None, link_page: int | None) -> bytes:
    """Append an incremental update written in CLEAR TEXT to an AES-256 encrypted file.

    This is what a PDF/e-book tool that ignores encryption produces when a library user fixes
    the title/author of a secured e-book or adds a link: new objects carry plain strings
    although the file is encrypted. Acrobat, PDFium (Chrome/Edge), MuPDF and qpdf open such
    files and show every page normally.
    """
    with pikepdf.open(io.BytesIO(data)) as pdf:
        size = int(pdf.trailer.Size)
        root = pdf.Root.objgen[0]
        page = pdf.pages[link_page].obj if link_page is not None else None
        page_num = page.objgen[0] if page is not None else None
        page_raw = (pikepdf.Dictionary({k: v for k, v in page.items()}).unparse()
                    if page is not None else None)
    trailer = re.findall(rb"trailer\s*<<(.*?)>>\s*startxref", data, re.S)[-1]
    enc_ref = re.search(rb"/Encrypt\s+(\d+ \d+ R)", trailer).group(1)
    ident = re.search(rb"/ID\s*(\[.*?\])", trailer, re.S).group(1)
    info_ref = re.search(rb"/Info\s+(\d+ \d+ R)", trailer).group(1)
    prev = int(re.findall(rb"startxref\s+(\d+)", data)[-1])

    def lit(text):
        return b"(" + text.encode("latin-1").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"
    if not data.endswith(b"\n"):
        data += b"\n"
    objects = []  # (num, body)
    next_num = size
    if title is not None:
        info_ref = b"%d 0 R" % next_num
        objects.append((next_num, b"<< /Title " + lit(title) + b" /Author " + lit(author)
                        + b" /Producer (Adobe PDF Library 23.1.175) /ModDate (D:20240311094512+01'00') >>"))
        next_num += 1
    if link_page is not None:
        objects.append((next_num, b"<< /Type /Annot /Subtype /Link /Rect [150 30 270 44] /Border [0 0 0] "
                                  b"/Contents (Publisher) /A << /S /URI /URI (https://example.org/hl) >> >>"))
        objects.append((page_num, page_raw[:-2] + b" /Annots [%d 0 R] >>" % next_num))
        next_num += 1
    body = b""
    offsets = {}
    for num, obj in objects:
        offsets[num] = len(data) + len(body)
        body += b"%d 0 obj\n" % num + obj + b"\nendobj\n"
    xref = len(data) + len(body)
    table = b"xref\n" + b"".join(b"%d 1\n%010d 00000 n \n" % (num, offsets[num]) for num in sorted(offsets))
    tail = (table + b"trailer\n<< /Size %d /Root %d 0 R /Info " % (next_num, root) + info_ref + b" /Encrypt "
            + enc_ref + b" /ID " + ident + b" /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (prev, xref))
    return data + body + tail


def main():
    raw = build_book()
    variants = {
        "a_aes256_restricted.pdf": (pikepdf.Encryption(owner="Harbour#Lights2023", user="", R=6, allow=NONE), False),
        "b_aes256_annots.pdf": (pikepdf.Encryption(owner="Harbour#Lights2023", user="", R=6, allow=NONE), True),
        "c_aes256_r5.pdf": (pikepdf.Encryption(owner="Harbour#Lights2023", user="", R=5, allow=NONE,
                                               metadata=False), False),
    }
    with pikepdf.open(io.BytesIO(raw)) as pdf:
        with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta["dc:title"] = TITLE
        pdf.docinfo["/Subject"] = ""
        pdf.docinfo["/Keywords"] = ""
        info_num = pdf.trailer.Info.objgen[0]
        out = io.BytesIO()
        pdf.save(out, encryption=pikepdf.Encryption(owner="Harbour#Lights2023", user="", R=6, allow=NONE),
                 object_stream_mode=pikepdf.ObjectStreamMode.disable, static_id=True)
    with pikepdf.open(out) as check:
        info_num = check.trailer.Info.objgen[0]
    (HERE / "d_aes256_plain_empty_info.pdf").write_bytes(_plain_empty_info_strings(out.getvalue(), info_num))
    print("wrote d_aes256_plain_empty_info.pdf")
    (HERE / "e_aes256_edited.pdf").write_bytes(_plain_update(out.getvalue(), TITLE, "Margaret Ross", 3))
    print("wrote e_aes256_edited.pdf")
    (HERE / "f_aes256_link_added.pdf").write_bytes(_plain_update(out.getvalue(), None, None, 3))
    print("wrote f_aes256_link_added.pdf")
    for name, (enc, annots) in variants.items():
        with pikepdf.open(io.BytesIO(raw)) as pdf:
            with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
                meta["dc:title"] = TITLE
                meta["pdf:Producer"] = "Adobe PDF Library 23.1.175"
            if annots:
                add_reader_annotations(pdf)
            pdf.save(HERE / name, encryption=enc, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        print("wrote", name)


if __name__ == "__main__":
    main()
