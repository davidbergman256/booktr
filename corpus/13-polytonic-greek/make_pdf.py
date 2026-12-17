"""Generate the polytonic-Greek commentary PDF variants.

  python make_pdf.py lo     -> v_lo.pdf     (LibreOffice Writer export of NFD text, like Word Save-as-PDF)
  python make_pdf.py naive  -> v_naive.pdf  (reportlab, NFD text drawn codepoint by codepoint, no shaping)
"""
import html
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from content import BODY, TITLE  # noqa: E402

HERE = Path(__file__).resolve().parent


def nfd_greek(text):
    """Decompose Greek words only (as pasted from Beta-code converters); Latin stays NFC."""
    out = []
    for ch in text:
        if "\u0370" <= ch <= "\u03ff" or "\u1f00" <= ch <= "\u1fff":
            out.append(unicodedata.normalize("NFD", ch))
        else:
            out.append(ch)
    return "".join(out)


def lo(dest):
    font = "Liberation Serif"
    parts = [f"<html><head><meta charset='utf-8'><title>{html.escape(TITLE)}</title>"
             f"<style>body{{font-family:'{font}';font-size:11pt}} p{{text-align:justify;margin:0 0 6pt 0}}"
             f" h1{{font-size:16pt;text-align:center}} h2{{font-size:14pt}}"
             f" .v{{margin:0 0 0 2cm;text-align:left}}</style></head><body>"]
    parts.append(f"<h1>{html.escape(TITLE)}</h1>")
    parts.append("<p style='text-align:center'><i>Notes for the second-year Greek and Latin reading group</i></p>")
    for kind, value in BODY:
        if kind == "h":
            parts.append(f"<h2>{html.escape(value)}</h2>")
        elif kind == "p":
            parts.append(f"<p>{html.escape(nfd_greek(value))}</p>")
        else:
            lines = "<br/>".join(html.escape(nfd_greek(line)) for line in value)
            parts.append(f"<p class='v'>{lines}</p>")
    parts.append("</body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "commentary.html"
        src.write_text("".join(parts), encoding="utf-8")
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless",
                        "--infilter=HTML (StarWriter)", "--convert-to", "pdf:writer_pdf_Export",
                        "--outdir", tmp, str(src)], check=True, capture_output=True, timeout=180)
        shutil.copyfile(Path(tmp) / "commentary.pdf", dest)


def naive(dest):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("FS", "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"))
    pdfmetrics.registerFont(TTFont("FSB", "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf"))
    c = canvas.Canvas(str(dest), pagesize=A4)
    c.setTitle(TITLE)
    W, H = A4
    left, right, top, bottom = 72, W - 72, H - 72, 72
    y = top

    def newpage():
        nonlocal y
        c.showPage()
        y = top

    def wrap(text, font, size, width):
        words, lines, cur = text.split(" "), [], ""
        for w in words:
            trial = (cur + " " + w).strip()
            if pdfmetrics.stringWidth(trial, font, size) > width and cur:
                lines.append(cur)
                cur = w
            else:
                cur = trial
        if cur:
            lines.append(cur)
        return lines

    def emit(line, font, size, x, lead):
        nonlocal y
        if y - lead < bottom:
            newpage()
        y -= lead
        c.setFont(font, size)
        c.drawString(x, y, line)

    for line in wrap(TITLE, "FSB", 16, right - left):
        emit(line, "FSB", 16, left, 22)
    emit("Notes for the second-year Greek and Latin reading group", "FS", 11, left, 18)
    y -= 12
    for kind, value in BODY:
        if kind == "h":
            y -= 10
            emit(value, "FSB", 13, left, 20)
            y -= 4
        elif kind == "p":
            for line in wrap(nfd_greek(value), "FS", 11, right - left):
                emit(line, "FS", 11, left, 14)
            y -= 6
        else:
            for line in value:
                emit(nfd_greek(line), "FS", 11, left + 50, 14)
            y -= 8
    c.save()


if __name__ == "__main__":
    which = sys.argv[1]
    {"lo": lo, "naive": naive}[which](HERE / f"v_{which}.pdf")
    print("wrote", HERE / f"v_{which}.pdf")
