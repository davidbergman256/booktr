"""Generate password-protected (user/open password) English book PDFs.

Variants (all need a password just to OPEN the file):
  a_aes256.pdf   - AES-256 (R6), like Word "Encrypt with password" / Acrobat 10+
  b_rc4_128.pdf  - RC4 128-bit (R3), like older printers-to-PDF / Acrobat 5
  c_aes128_plainmeta.pdf - AES-128 (R4) with EncryptMetadata=false, so XMP
                   metadata (title) is readable while all content is locked.
Run with the tools venv: python make_pdfs.py
"""
import io
from pathlib import Path
import pikepdf
from reportlab.lib.pagesizes import A5
from reportlab.platypus import SimpleDocTemplate, Paragraph, PageBreak, Spacer
from reportlab.lib.styles import getSampleStyleSheet

HERE = Path(__file__).resolve().parent
PARAS = [
    "The house at the end of Willow Lane had been empty for eleven winters before the Hartley family arrived with their two trunks and a cat that refused to leave its basket.",
    "Margaret walked through the cold rooms slowly, touching the faded wallpaper as if it could tell her who had lived there before and why they had gone away so suddenly.",
    "Her husband, Thomas, was more practical. He counted the broken windows, measured the chimney, and wrote long lists of repairs in a small notebook he kept in his coat pocket.",
    "By the first evening they had lit a fire in the kitchen stove, and the smell of wood smoke filled the narrow hallway like a promise that the house might yet become a home.",
    "In the morning the children discovered the garden, which was wild and overgrown, with apple trees bent low under the weight of fruit that nobody had picked for years.",
    "Old Mrs. Penrose from the farm across the valley came by with a basket of eggs and a warning that the well water tasted of iron and should always be boiled first.",
]

def build_book() -> bytes:
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=A5, title="The House on Willow Lane",
                            author="Eleanor Grey", creator="Microsoft Word",
                            producer="Microsoft: Print To PDF")
    story = [Paragraph("The House on Willow Lane", styles["Title"]), Spacer(1, 12),
             Paragraph("Chapter One", styles["Heading2"])]
    for chapter in range(1, 4):
        if chapter > 1:
            story += [PageBreak(), Paragraph(f"Chapter {['One','Two','Three'][chapter-1]}", styles["Heading2"])]
        for p in PARAS:
            story.append(Paragraph(p, styles["BodyText"]))
            story.append(Spacer(1, 6))
    doc.build(story)
    return buf.getvalue()

def main():
    raw = build_book()
    variants = {
        "a_aes256.pdf": pikepdf.Encryption(user="maminka", owner="Owner#2026", R=6),
        "b_rc4_128.pdf": pikepdf.Encryption(user="1234", owner="Owner#2026", R=3, aes=False, metadata=False),
        "c_aes128_plainmeta.pdf": pikepdf.Encryption(user="kniha", owner="Owner#2026", R=4, aes=True,
                                                     metadata=False),
    }
    for name, enc in variants.items():
        with pikepdf.open(io.BytesIO(raw)) as pdf:
            with pdf.open_metadata() as meta:
                meta["dc:title"] = "The House on Willow Lane"
            pdf.save(HERE / name, encryption=enc)
        print("wrote", name)

if __name__ == "__main__":
    main()
