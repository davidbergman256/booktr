"""Variant A ("Word Save-as-PDF"-like): HarfBuzz-shaped Arabic/Hebrew, UAX#9 bidi,
glyph runs in visual order, ToUnicode maps shaped glyphs to base letters.
Rendered with Typst (same shaping stack as Word/LibreOffice exports), then the
document info is rewritten to what Word puts there. Usage: toolsvenv-python gen_word.py OUT.pdf [controls]"""
import sys, json
from content import TITLE, SUBTITLE, CHAPTERS
import re as _re, unicodedata as _ud
if len(sys.argv) > 2 and sys.argv[2] == "latin":
    # control: every RTL quotation replaced by a Latin placeholder of the same word count
    def _lat(m):
        words = m.group(1).split()
        return "\u201c" + " ".join("quotedword" for _ in words) + "\u201d"
    CHAPTERS = [(h, [_re.sub(r"\u201c([^\u201d]*[\u0590-\u06ff][^\u201d]*)\u201d", _lat, p) for p in ps]) for h, ps in CHAPTERS]
    CHAPTERS = [(h, [_re.sub(r"[\u0660-\u0669\u06f0-\u06f9]+", "345", p) for p in ps]) for h, ps in CHAPTERS]

controls = len(sys.argv) > 2 and sys.argv[2] == "controls"
if len(sys.argv) > 2 and sys.argv[2] == "plain":
    # unpointed Hebrew (no niqqud), as in most modern Israeli print
    CHAPTERS = [(h, ["".join(c for c in p if not ("\u0591" <= c <= "\u05c7")) for p in ps]) for h, ps in CHAPTERS]

def esc(s):
    return "".join("\\" + c if c in "\\#$*_`[]<>@~=/" else c for c in s)

def mark(s):
    if not controls:
        return s
    # Word/Outlook users who paste from RTL sources get explicit embeddings and marks:
    # RLE ... PDF around every RTL quotation, LRM after the closing quote, an
    # LRE ... PDF around a Western number inside Hebrew, and RLM after a geresh.
    import re
    s = re.sub(r"(\d[\d,]*\d)(?= [\u0590-\u05ff])", "\u202a\\1\u202c", s)  # LRE 2,450 PDF inside Hebrew
    s = re.sub(r"\u201c([^\u201d]*[\u0590-\u06ff][^\u201d]*)\u201d", "\u201c\u202b\\1\u202c\u201d\u200e", s)  # “RLE..PDF”LRM
    s = s.replace("\u05d1\u05f3", "\u05d1\u05f3\u200f")  # RLM after geresh
    return s

parts = ['#set page(paper: "a5", margin: (x: 18mm, y: 20mm))',
         '#set text(font: "Times New Roman", size: 11pt, lang: "en")',
         '#set par(justify: true, first-line-indent: 1.2em, spacing: 0.7em, leading: 0.6em)',
         '#show heading: it => { pagebreak(weak: true); v(1em); text(size: 15pt, it.body); v(0.8em) }',
         f'#align(center + horizon)[#text(size: 22pt)[{esc(TITLE)}] \\ #v(0.6em) #text(size: 12pt, style: "italic")[{esc(SUBTITLE)}]]']
for head, paras in CHAPTERS:
    parts.append(f"= {esc(head)}")
    for p in paras:
        parts.append(esc(mark(p)))
        parts.append("")
src = "\n\n".join(parts)
out = sys.argv[1]
open(out + ".typ", "w", encoding="utf-8").write(src)
import subprocess
subprocess.run([os.environ.get("BOOKTR_PY","python3"), "-c", "import typst,sys; typst.compile(sys.argv[1], output=sys.argv[2])", out + ".typ", out], check=True)
import os; os.remove(out + ".typ")
import pikepdf
with pikepdf.open(out, allow_overwriting_input=True) as pdf:
    with pdf.open_metadata() as meta:
        meta["dc:title"] = TITLE
        meta["xmp:CreatorTool"] = "Microsoft\u00ae Word for Microsoft 365"
        meta["pdf:Producer"] = "Microsoft\u00ae Word for Microsoft 365"
    pdf.docinfo["/Title"] = TITLE
    pdf.docinfo["/Creator"] = "Microsoft\u00ae Word for Microsoft 365"
    pdf.docinfo["/Producer"] = "Microsoft\u00ae Word for Microsoft 365"
    pdf.save(out)
