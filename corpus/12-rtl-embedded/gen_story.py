"""Variant A: Word-like export. MuPDF Story = HarfBuzz shaping + UAX#9 bidi, glyphs in visual order."""
import html, sys
import pymupdf
from content import TITLE, SUBTITLE, CHAPTERS
import unicodedata as ud

FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"

def wrap_rtl(text):
    # Word marks RTL runs as separate spans with dir=rtl; emulate with <span dir=rtl>
    out, run, cur = [], "", None
    def is_rtl(c):
        return ud.bidirectional(c) in ("R", "AL")
    for c in text:
        kind = "r" if is_rtl(c) or (cur == "r" and ud.bidirectional(c) in ("NSM", "AN", "WS", "EN", "CS") and c not in "“”") else "l"
        if kind != cur and run:
            out.append((cur, run)); run = ""
        cur = kind; run += c
    if run: out.append((cur, run))
    # trailing spaces/digits back to ltr side handled by bidi anyway
    return "".join(f'<span dir="rtl" lang="he">{html.escape(r)}</span>' if k == "r" else html.escape(r) for k, r in out)

body = [f'<h1 style="text-align:center;font-size:24pt">{html.escape(TITLE)}</h1>',
        f'<p style="text-align:center;font-style:normal;font-size:14pt">{html.escape(SUBTITLE)}</p>']
for i, (head, paras) in enumerate(CHAPTERS):
    body.append(f'<h2 style="font-size:16pt;page-break-before:always">{html.escape(head)}</h2>')
    for p in paras:
        body.append(f'<p style="text-align:justify;text-indent:1em">{wrap_rtl(p)}</p>')
css = "@font-face {font-family: tnr; src: url(tnr.ttf);} * {font-family: tnr; font-size: 11.5pt; line-height: 1.35;} h1,h2 {font-weight:normal}"
arch = pymupdf.Archive()
arch.add(open(FONT, "rb").read(), "tnr.ttf")
story = pymupdf.Story(html="".join(body), user_css=css, archive=arch)
out = sys.argv[1]
writer = pymupdf.DocumentWriter(out)
MED = pymupdf.paper_rect("a5")
WHERE = MED + (50, 55, -50, -55)
more = 1
while more:
    dev = writer.begin_page(MED)
    more, _ = story.place(WHERE)
    story.draw(dev)
    writer.end_page()
writer.close()
doc = pymupdf.open(out)
doc.set_metadata({"title": TITLE, "creator": "Microsoft® Word for Microsoft 365", "producer": "Microsoft® Word for Microsoft 365"})
doc.save(out + ".tmp.pdf", garbage=3, deflate=True)
import os; os.replace(out + ".tmp.pdf", out)
print(len(doc), "pages")
