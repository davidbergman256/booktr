"""Generate the 40-metadata-title-chaos corpus PDFs (run with the tools venv).

A 4-page English short-story booklet laid out like Word "Save as PDF" output
(A4, embedded Carlito = metric-compatible Calibri, ToUnicode), with chaotic
document metadata:

var_a.pdf  "Adobe PDF printer" style: Info /Title is "Microsoft Word - Document1"
           (UTF-16BE), XMP dc:title is the real title, /Author carries a U+202E
           RTL override, /Keywords has CR/LF/TAB/BEL, /Subject is 5,000 chars.
           Saved as "Microsoft Word - Document1.pdf" (the printer's default name).
var_b.pdf  Library e-book style: Info /Title is a 5,000-char title with newlines,
           U+202E/U+202C, U+0007, U+FEFF and a NUL; XMP has a different (also
           long) rdf:Alt title with several languages; an incremental update
           appended a SECOND Info dict with yet another title.
var_c.pdf  Broken-producer style: Info /Title is a hex string with an odd number
           of UTF-16 bytes and an unpaired surrogate, /Author is a name object,
           /CreationDate is garbage, XMP packet is malformed XML.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONT = "/usr/share/fonts/truetype/crosextra/"
pdfmetrics.registerFont(TTFont("Carlito", FONT + "Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", FONT + "Carlito-Bold.ttf"))

TITLE = "The Lighthouse Keeper's Daughter"
AUTHOR = "Margaret A. Hollis"
CHAPTERS = [
    ("Chapter One: The Storm", [
        "The storm arrived a little after midnight, long before anyone in the village had expected it. "
        "Eliza woke to the sound of the shutters banging against the stone walls of the tower.",
        "Her father was already climbing the iron stairs with a lantern in one hand and a coil of rope over his "
        "shoulder. He told her to stay in the kitchen and keep the stove burning until he came back.",
        "She did not stay in the kitchen. She pulled on her brother's old coat, which still smelled of tar and "
        "salt, and followed the swinging light up into the dark.",
    ]),
    ("Chapter Two: The Wreck", [
        "From the gallery at the top of the tower they could see the ship clearly whenever the lightning came. "
        "It was a small schooner, already listing badly, driven toward the rocks below the northern cliff.",
        "Her father said nothing for a long moment. Then he handed her the lantern and asked whether she still "
        "remembered the signals he had taught her during the summer.",
        "Eliza nodded, although her hands were shaking so much that the flame jumped inside the glass. "
        "She lifted the lantern and began to swing it slowly from left to right.",
    ]),
    ("Chapter Three: Morning", [
        "By morning the wind had dropped and the sea lay grey and exhausted under a low sky. Seven sailors sat "
        "around the kitchen table, wrapped in every blanket the house possessed.",
        "The youngest of them, a boy no older than Eliza, could not stop thanking her. She did not know what "
        "to say, so she poured him another cup of tea and looked out of the window.",
        "Down on the rocks the broken schooner was still visible, and gulls were already circling above it. "
        "Her father stood on the shore with his hands in his pockets, watching the tide go out.",
    ]),
]
CAPTION = "Figure 1. The lighthouse at Gull Point, drawn by the author."

LONG_SUBJECT = ("A story about courage, the sea and a family that keeps a light burning. " * 80)[:5000]


def illustration() -> bytes:
    img = Image.new("RGB", (480, 360), (214, 230, 242))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 250, 480, 360], fill=(70, 110, 150))
    d.polygon([(0, 260), (180, 210), (260, 260)], fill=(110, 100, 90))
    d.polygon([(200, 240), (225, 70), (255, 70), (280, 240)], fill=(245, 245, 240))
    for y in (110, 150, 190):
        d.rectangle([215, y, 265, y + 15], fill=(200, 40, 40))
    d.rectangle([218, 45, 262, 70], fill=(250, 220, 90))
    d.polygon([(214, 45), (240, 20), (266, 45)], fill=(60, 60, 60))
    d.polygon([(262, 50), (470, 10), (470, 90)], fill=(252, 240, 170))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        cand = f"{cur} {word}".strip()
        if pdfmetrics.stringWidth(cand, font, size) <= width:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def body_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    left, width = 72, w - 144
    c.setFont("Carlito-Bold", 26)
    c.drawCentredString(w / 2, h - 300, TITLE)
    c.setFont("Carlito", 15)
    c.drawCentredString(w / 2, h - 335, AUTHOR)
    c.showPage()
    img = ImageReader(io.BytesIO(illustration()))
    for number, (heading, paragraphs) in enumerate(CHAPTERS):
        y = h - 90
        c.setFont("Carlito-Bold", 18)
        c.drawString(left, y, heading)
        y -= 36
        for para in paragraphs:
            first = True
            for line in wrap(para, "Carlito", 12, width - 18):
                c.setFont("Carlito", 12)
                c.drawString(left + (18 if first else 0), y, line)
                first = False
                y -= 16
            y -= 10
        if number == 1:
            c.drawImage(img, left + 60, y - 260, 320, 240)
            c.setFont("Carlito", 10)
            c.drawCentredString(w / 2, y - 280, CAPTION)
        c.setFont("Carlito", 10)
        c.drawCentredString(w / 2, 40, str(number + 2))
        c.showPage()
    c.save()
    return buf.getvalue()


def xmp_packet(dc_title: str, extra_alt: str = "", creator_tool="Microsoft® Word for Microsoft 365") -> str:
    return f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="3.1-701">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:format>application/pdf</dc:format>
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{dc_title}</rdf:li>{extra_alt}</rdf:Alt></dc:title>
<dc:creator><rdf:Seq><rdf:li>{AUTHOR}</rdf:li></rdf:Seq></dc:creator>
</rdf:Description>
<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/">
<xmp:CreatorTool>{creator_tool}</xmp:CreatorTool>
<xmp:CreateDate>2024-03-11T09:12:44+01:00</xmp:CreateDate>
</rdf:Description>
<rdf:Description rdf:about="" xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
<pdf:Producer>Acrobat Distiller 23.0 (Windows)</pdf:Producer>
</rdf:Description>
</rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""


def attach_xmp(pdf: pikepdf.Pdf, text: str) -> None:
    stream = pikepdf.Stream(pdf, text.encode("utf-8"))
    stream.Type = pikepdf.Name.Metadata
    stream.Subtype = pikepdf.Name.XML
    pdf.Root.Metadata = pdf.make_indirect(stream)


def utf16(text: str) -> pikepdf.String:
    return pikepdf.String(b"\xfe\xff" + text.encode("utf-16-be", "surrogatepass"))


def variant_a(base: bytes) -> Path:
    pdf = pikepdf.open(io.BytesIO(base))
    info = pikepdf.Dictionary(
        Title=utf16("Microsoft Word - Document1"),
        Author=utf16("\u202eSILLOH .A TERAGRAM\u202c (mhollis)"),
        Subject=pikepdf.String(LONG_SUBJECT),
        Keywords=pikepdf.String("lighthouse;\r\nstorm;\tsea\x07\x08;shipwreck"),
        Creator=pikepdf.String("PScript5.dll Version 5.2.2"),
        Producer=pikepdf.String("Acrobat Distiller 23.0 (Windows)"),
        CreationDate=pikepdf.String("D:20240311091244+01'00'"),
    )
    pdf.trailer.Info = pdf.make_indirect(info)
    attach_xmp(pdf, xmp_packet(TITLE))
    out = HERE / "Microsoft Word - Document1.pdf"
    pdf.save(out, fix_metadata_version=False)
    return out


def variant_b(base: bytes) -> Path:
    pdf = pikepdf.open(io.BytesIO(base))
    chaos = ("The Lighthouse Keeper's Daughter\r\n\u202eA Novel\u202c\x07\ufeff \u0000 "
             + "and Other Stories of the Northern Coast, Collected and Annotated; " * 80)[:5000]
    pdf.trailer.Info = pdf.make_indirect(pikepdf.Dictionary(
        Title=utf16(chaos), Author=pikepdf.String(AUTHOR),
        Producer=pikepdf.String("calibre 6.11.0 [https://calibre-ebook.com]")))
    alt = ('<rdf:li xml:lang="de">Die Tochter des Leuchtturmw\u00e4rters</rdf:li>'
           '<rdf:li xml:lang="he">\u05d1\u05ea \u05e9\u05d5\u05de\u05e8 \u05d4\u05de\u05d2\u05d3\u05dc\u05d5\u05e8</rdf:li>')
    attach_xmp(pdf, xmp_packet("Untitled-1 &#x202E;2v_LANIF&#x202C;" + " untitled" * 600, alt, "calibre 6.11.0"))
    first = io.BytesIO()
    pdf.save(first, fix_metadata_version=False)
    # incremental update with a second, conflicting Info dictionary
    raw = first.getvalue()
    pdf2 = pikepdf.open(io.BytesIO(raw))
    size = int(pdf2.trailer.Size)
    startxref = int(raw[raw.rindex(b"startxref") + 9:].split()[0])
    obj = (f"{size} 0 obj\n<< /Title (Microsoft Word - Document1) /Producer (Adobe Acrobat Pro 2020) "
           f"/ModDate (D:20250102) >>\nendobj\n").encode("latin-1")
    offset = len(raw)
    xref = f"xref\n0 1\n0000000000 65535 f \n{size} 1\n{offset:010d} 00000 n \n".encode()
    root = pdf2.Root.objgen
    trailer = (f"trailer\n<< /Size {size + 1} /Root {root[0]} {root[1]} R /Info {size} 0 R /Prev {startxref} >>\n"
               f"startxref\n{offset + len(obj)}\n%%EOF\n").encode()
    out = HERE / "var_b.pdf"
    out.write_bytes(raw + obj + xref + trailer)
    return out


def variant_c(base: bytes) -> Path:
    pdf = pikepdf.open(io.BytesIO(base))
    pdf.trailer.Info = pdf.make_indirect(pikepdf.Dictionary(
        Title=pikepdf.String(b"\xfe\xff\x00T\x00h\x00e\xd8\x00\x00 \x00L\x00i\x00g\x00h\x00t"),  # odd + lone surrogate
        Author=pikepdf.Name("/Hollis"),
        Subject=pikepdf.Array([pikepdf.String("nested"), pikepdf.Array([pikepdf.Integer(1)])]),
        CreationDate=pikepdf.String("D:2024-13-45T99:99:99"),
        Producer=pikepdf.String("PDFCreator Free 4.4.0"),
    ))
    attach_xmp(pdf, xmp_packet("<b>Broken & unescaped <title</b>").replace("</rdf:RDF>", ""))
    out = HERE / "var_c.pdf"
    pdf.save(out, fix_metadata_version=False)
    return out


def main() -> None:
    base = body_pdf()
    for fn in (variant_a, variant_b, variant_c):
        print(fn(base))
    units = [TITLE, AUTHOR]
    for heading, paragraphs in CHAPTERS:
        units.append(heading)
        units.extend(paragraphs)
    units.append(CAPTION)
    (HERE / "truth.json").write_text(json.dumps({"title": TITLE, "author": AUTHOR, "units": units,
                                                 "caption": CAPTION}, indent=1), "utf-8")


if __name__ == "__main__":
    main()
