"""Generate owner-password-only (P=-3904, AES-256 R6) English booklets for FA07.

Every variant opens WITHOUT a password (empty user password); an owner password denies
print, modify, copy/extract, annotate, form fill, accessibility extraction and assembly
(P = -3904, every permission bit cleared), as Acrobat "Restrict editing and printing",
library e-book exporters and "secure PDF" print drivers produce.

  a_word_restricted_xmp.pdf   - Word-style booklet (Carlito), title page, contents page with
                                internal links, bookmarks, illustration, folios; AES-256 R6,
                                object streams, EncryptMetadata false (Acrobat "Encrypt all
                                document contents except metadata": clear-text XMP with dc:title).
  b_scan_restricted.pdf       - the same booklet as a phone-scan app saves it ("Protect PDF:
                                prevent copying"): every page one grayscale JPEG, no text layer.
  c_linearized_restricted.pdf - (a) linearized (Fast Web View) with encrypted metadata, as
                                Acrobat "Save as Optimized" writes a secured file.
Run with the tools venv: python make_pdfs.py
"""
import io
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/crosextra")
TITLE = "Herbs of the Cottage Garden"
OWNER = "Lib-Owner#2024"

CHAPTERS = [
    ("Chapter 1: Basil and Its Cousins", [
        "Basil arrived in European gardens from India more than two thousand years ago, and the Greeks called it basilikon, the royal herb, because they believed only a king should cut it with a golden sickle.",
        "Sow the seeds indoors in late April on a warm windowsill, keep the compost damp but never wet, and move the young plants outside only when the nights stay above ten degrees.",
        "Pinch out the flower buds as soon as they appear. A basil plant that is allowed to flower puts its strength into seed and the leaves become small, tough and bitter within a week.",
    ]),
    ("Chapter 2: Rosemary in Winter", [
        "Rosemary grows wild on the dry hills around the Mediterranean, so it hates wet roots far more than it hates the cold; plant it in gravelly soil against a sunny wall.",
        "My grandmother, who came from a village near Třeboň, hung bunches of rosemary above the kitchen door and swore that no fever could cross the threshold while the leaves stayed green.",
        "Cut long stems in late summer and dry them upside down in a paper bag. The needles fall off by themselves and keep their scent in a glass jar until the following spring.",
    ]),
    ("Chapter 3: Mint That Will Not Stop", [
        "Mint spreads by runners under the ground and will cover a whole bed in two seasons, so grow it in an old bucket with holes drilled in the bottom and sunk up to its rim.",
        "Peppermint, spearmint and apple mint all cross readily, which is why plants grown from bought seed rarely taste like the mint you remember from a friend's garden.",
        "A handful of fresh leaves in a jug of cold water with a slice of lemon is the simplest summer drink there is, and children who refuse every vegetable will happily pick it themselves.",
    ]),
]


def illustration() -> bytes:
    img = Image.new("RGB", (600, 400), (236, 230, 210))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 300, 600, 400], fill=(120, 90, 60))
    for x in (90, 250, 410):
        d.polygon([(x, 300), (x + 25, 230), (x + 100, 230), (x + 125, 300)], fill=(170, 80, 50), outline=(80, 40, 20))
        for i in range(9):
            d.ellipse([x + 10 + i * 11, 120 + (i % 3) * 30, x + 40 + i * 11, 160 + (i % 3) * 30], fill=(60, 130 + i * 8, 60))
        d.line([(x + 62, 230), (x + 62, 140)], fill=(40, 90, 40), width=5)
    d.text((240, 360), "thyme  basil  mint", fill=(250, 250, 240))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def build_book() -> bytes:
    pdfmetrics.registerFont(TTFont("Carlito", str(FONTS / "Carlito-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("Carlito-Bold", str(FONTS / "Carlito-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Carlito-Italic", str(FONTS / "Carlito-Italic.ttf")))
    body = ParagraphStyle("body", fontName="Carlito", fontSize=11, leading=15, spaceAfter=8)
    head = ParagraphStyle("head", fontName="Carlito-Bold", fontSize=16, leading=20, spaceAfter=12,
                          textColor=(0.18, 0.33, 0.59))
    title = ParagraphStyle("title", fontName="Carlito-Bold", fontSize=26, leading=32, alignment=1)
    sub = ParagraphStyle("sub", fontName="Carlito-Italic", fontSize=12, leading=16, alignment=1)
    toc = ParagraphStyle("toc", fontName="Carlito", fontSize=11, leading=18)
    cap = ParagraphStyle("cap", fontName="Carlito-Italic", fontSize=9, leading=11, alignment=1, spaceBefore=4)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A5, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=TITLE, author="Eleanor Whitcombe",
                            creator="Microsoft® Word for Microsoft 365", producer="Microsoft® Word for Microsoft 365")
    story = [Spacer(1, 45 * mm), Paragraph(TITLE, title), Spacer(1, 8 * mm),
             Paragraph("A practical guide by Eleanor Whitcombe", sub), PageBreak(),
             Paragraph("Contents", head)]
    for n, (name, _) in enumerate(CHAPTERS):
        story.append(Paragraph(f'<a href="#ch{n}">{name}</a> .......... {n + 3}', toc))
    for n, (name, paras) in enumerate(CHAPTERS):
        story += [PageBreak(), Paragraph(f'<a name="ch{n}"/>{name}', head)]
        story += [Paragraph(p, body) for p in paras]
        if n == 0:
            story += [RLImage(io.BytesIO(illustration()), width=90 * mm, height=60 * mm),
                      Paragraph("Figure 1. Three pots on a sunny windowsill.", cap)]

    def page(canvas, d):
        canvas.bookmarkPage(f"p{d.page}")
        if d.page > 1:
            canvas.setFont("Carlito", 9)
            canvas.drawCentredString(A5[0] / 2, 10 * mm, str(d.page))
        if d.page >= 3:
            canvas.addOutlineEntry(CHAPTERS[d.page - 3][0], f"p{d.page}", level=0)
    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()


XMP = f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:pdf="http://ns.adobe.com/pdf/1.3/">
<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{TITLE}</rdf:li></rdf:Alt></dc:title>
<dc:creator><rdf:Seq><rdf:li>Eleanor Whitcombe</rdf:li></rdf:Seq></dc:creator>
<pdf:Producer>Microsoft® Word for Microsoft 365</pdf:Producer>
</rdf:Description></rdf:RDF></x:xmpmeta>
<?xpacket end="w"?>"""


def restricted(metadata: bool) -> pikepdf.Encryption:
    none = pikepdf.Permissions(accessibility=False, extract=False, modify_annotation=False, modify_assembly=False,
                               modify_form=False, modify_other=False, print_lowres=False, print_highres=False)
    return pikepdf.Encryption(owner=OWNER, user="", R=6, aes=True, metadata=metadata, allow=none)


def force_p(path: Path, p_value: int = -3904) -> None:
    """Rewrite /P and the R6 /Perms check block: qpdf always grants accessibility (P=-3392).

    Acrobat's "Restrict editing and printing" with "Enable text access for screen readers"
    unticked writes P = -3904 (every permission bit cleared). /P and /Perms are written
    unencrypted in the /Encrypt dictionary, so a same-length rewrite keeps all offsets valid.
    """
    import re
    import struct
    from pypdf._crypt_providers import aes_ecb_decrypt, aes_ecb_encrypt
    from pypdf._encryption import AlgV5

    data = path.read_bytes()
    with pikepdf.open(path) as pdf:
        enc = pdf.trailer.Encrypt
        key = AlgV5.verify_user_password(6, b"", bytes(enc.U), bytes(enc.UE))
        assert key, "empty user password must open the file"
        old_perms = bytes(enc.Perms)
    block = aes_ecb_decrypt(key, old_perms)
    new_perms = aes_ecb_encrypt(key, struct.pack("<i", p_value) + block[4:])
    old_p = re.search(rb"/P (-?\d+) /Perms <([0-9a-f]{32})>", data)
    new = b"/P %d /Perms <%s>" % (p_value, new_perms.hex().encode())
    assert len(new) == len(old_p[0]), (old_p[0], new)
    path.write_bytes(data[:old_p.start()] + new + data[old_p.end():])


def with_xmp(data: bytes) -> pikepdf.Pdf:
    pdf = pikepdf.open(io.BytesIO(data))
    pdf.Root.Metadata = pdf.make_stream(XMP.encode("utf-8"), Type=pikepdf.Name.Metadata, Subtype=pikepdf.Name.XML)
    pdf.Root.Lang = pikepdf.String("en-GB")
    return pdf


def scan_pages(data: bytes) -> bytes:
    import pymupdf
    src = pymupdf.open(stream=data, filetype="pdf")
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        jpg = io.BytesIO()
        img.save(jpg, "JPEG", quality=70)
        new = out.new_page(width=page.rect.width, height=page.rect.height)
        new.insert_image(new.rect, stream=jpg.getvalue())
    out.set_metadata({"title": "Scan 2024-03-11 14.22", "producer": "Adobe Scan for Android 24.02", "creator": "Adobe Scan"})
    return out.tobytes(garbage=3, deflate=True)


def main():
    book = build_book()
    with with_xmp(book) as pdf:
        pdf.save(HERE / "a_word_restricted_xmp.pdf", encryption=restricted(metadata=False),
                 object_stream_mode=pikepdf.ObjectStreamMode.generate)
    with pikepdf.open(io.BytesIO(scan_pages(book))) as pdf:
        pdf.save(HERE / "b_scan_restricted.pdf", encryption=restricted(metadata=True))
    with with_xmp(book) as pdf:
        pdf.save(HERE / "c_linearized_restricted.pdf", encryption=restricted(metadata=True), linearize=True)
    for name in ("a_word_restricted_xmp.pdf", "b_scan_restricted.pdf", "c_linearized_restricted.pdf"):
        force_p(HERE / name)
    (HERE / "ocr_truth.json").write_text(__import__("json").dumps(page_texts(book), ensure_ascii=False, indent=1),
                                         encoding="utf-8")


def page_texts(data: bytes) -> list[str]:
    import pymupdf
    return [page.get_text().strip() for page in pymupdf.open(stream=data, filetype="pdf")]


if __name__ == "__main__":
    main()
