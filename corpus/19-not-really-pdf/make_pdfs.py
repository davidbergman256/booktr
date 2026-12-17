"""Generate "not really a PDF" inputs that a Windows user could plausibly pick as book.pdf.

Base: an ordinary 3-page English novel excerpt (Word "Save as PDF" metadata, A5) plus a small
illustration, then:
  a_php_warning_prefix.pdf  - the real PDF preceded by ~2.3 KB of PHP warning/notice HTML that a
                              library/course website's download script printed before streaming the
                              file ("<br /><b>Warning</b>: Cannot modify header information ...").
                              The %PDF header sits beyond PDFium's 1024-byte search window; all xref
                              offsets are shifted by the prefix length.
  b_mime_prefix.pdf         - the real PDF preceded by ~400 bytes of MIME part headers (an e-mail
                              attachment saved "raw" by a webmail/Outlook add-in): %PDF within 1 KB.
  c_html_download_page.pdf  - an HTML "your download will start shortly / sign in" page saved as .pdf.
  d_docx_renamed.pdf        - a Word .docx (ZIP) renamed to .pdf.
  e_zero_bytes.pdf          - an empty file (interrupted download / OneDrive placeholder).
Run with the tools venv: python make_pdfs.py
"""
import io
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
PARAS = [
    "The house at the end of Willow Lane had been empty for eleven winters before the Hartley family arrived with their two trunks and a cat that refused to leave its basket.",
    "Margaret walked through the cold rooms slowly, touching the faded wallpaper as if it could tell her who had lived there before and why they had gone away so suddenly.",
    "Her husband, Thomas, was more practical. He counted the broken windows, measured the chimney, and wrote long lists of repairs in a small notebook he kept in his coat pocket.",
    "By the first evening they had lit a fire in the kitchen stove, and the smell of wood smoke filled the narrow hallway like a promise that the house might yet become a home.",
    "In the morning the children discovered the garden, which was wild and overgrown, with apple trees bent low under the weight of fruit that nobody had picked for years.",
]


def illustration() -> io.BytesIO:
    img = Image.new("RGB", (480, 300), (235, 225, 200))
    d = ImageDraw.Draw(img)
    d.polygon([(120, 150), (240, 60), (360, 150)], fill=(150, 60, 50))
    d.rectangle([140, 150, 340, 270], fill=(200, 190, 160), outline=(60, 50, 40), width=4)
    d.rectangle([220, 200, 260, 270], fill=(90, 60, 40))
    for x in (40, 420):
        d.ellipse([x - 35, 90, x + 35, 170], fill=(60, 130, 60))
        d.rectangle([x - 6, 170, x + 6, 270], fill=(100, 70, 40))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    buf.seek(0)
    return buf


def build_book() -> bytes:
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(buf, pagesize=A5, title="The House on Willow Lane", author="Eleanor Grey",
                            creator="Microsoft® Word for Microsoft 365", producer="Microsoft® Word for Microsoft 365")
    story = [Paragraph("The House on Willow Lane", styles["Title"]), Spacer(1, 12)]
    names = ["One", "Two", "Three"]
    for i, name in enumerate(names):
        if i:
            story.append(PageBreak())
        story.append(Paragraph(f"Chapter {name}", styles["Heading2"]))
        for p in PARAS:
            story += [Paragraph(p, styles["BodyText"]), Spacer(1, 6)]
        if i == 1:
            story.append(RLImage(illustration(), width=240, height=150))
    doc.build(story)
    return buf.getvalue()


PHP_WARNING = (
    "<br />\n<b>Deprecated</b>:  Creation of dynamic property Library\\Download\\Streamer::$mime is deprecated in "
    "<b>/var/www/html/library/vendor/download/src/Streamer.php</b> on line <b>{n}</b><br />\n"
)
PHP_HEADERS = (
    "<br />\n<b>Warning</b>:  Cannot modify header information - headers already sent by (output started at "
    "/var/www/html/library/vendor/download/src/Streamer.php:{n}) in <b>/var/www/html/library/download.php</b> "
    "on line <b>{m}</b><br />\n"
)


def php_prefix() -> bytes:
    text = "".join(PHP_WARNING.format(n=40 + i) for i in range(6))
    text += "".join(PHP_HEADERS.format(n=46, m=112 + i) for i in range(4))
    return text.encode("ascii")


def mime_prefix() -> bytes:
    return (
        "------=_Part_48213_1983461240.1765900000000\r\n"
        "Content-Type: application/pdf; name=\"The House on Willow Lane.pdf\"\r\n"
        "Content-Transfer-Encoding: binary\r\n"
        "Content-Disposition: attachment; filename=\"The House on Willow Lane.pdf\"\r\n"
        "Content-ID: <f_m4b8k2xq0>\r\n"
        "X-Attachment-Id: f_m4b8k2xq0\r\n\r\n"
    ).encode("ascii")


HTML_PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>The House on Willow Lane.pdf - Download</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{font-family:Segoe UI,Arial,sans-serif;background:#f4f4f4}main{max-width:640px;margin:60px auto;background:#fff;padding:32px}</style>
</head><body><main>
<h1>The House on Willow Lane.pdf</h1>
<p>Google Drive can't scan this file for viruses.</p>
<p>The House on Willow Lane.pdf (14M) is too large for Google to scan for viruses. Would you still like to download this file?</p>
<form id="download-form" action="https://drive.usercontent.example/download" method="get">
<input type="submit" id="uc-download-link" value="Download anyway">
<input type="hidden" name="id" value="1Xk9Qz_willow_lane"><input type="hidden" name="confirm" value="t">
</form>
<p class="small">Your download will start shortly. If it does not, <a href="#">click here</a>.</p>
</main></body></html>
"""


def docx_bytes() -> bytes:
    buf = io.BytesIO()
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in PARAS)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
                   f'{body}</w:body></w:document>')
    return buf.getvalue()


def main():
    raw = build_book()
    (HERE / "a_php_warning_prefix.pdf").write_bytes(php_prefix() + raw)
    (HERE / "b_mime_prefix.pdf").write_bytes(mime_prefix() + raw)
    (HERE / "c_html_download_page.pdf").write_text(HTML_PAGE, encoding="utf-8")
    (HERE / "d_docx_renamed.pdf").write_bytes(docx_bytes())
    (HERE / "e_zero_bytes.pdf").write_bytes(b"")
    for p in sorted(HERE.glob("*.pdf")):
        data = p.read_bytes()
        print(p.name, len(data), "%PDF at", data.find(b"%PDF"))


if __name__ == "__main__":
    main()
