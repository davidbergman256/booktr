"""Generate the Hebrew (pointed) book variants + truth json.

  lo.pdf     LibreOffice Writer "Export as PDF" of an RTL document (A5, flush right / ragged left,
             first-line indent on the right, page-number footer, chapter page breaks)
  typst.pdf  Typst export of the same text (dir: rtl, justified, first-line indent)
  ragged.pdf same as typst.pdf but flush right / ragged left (no justification)
Usage: toolsvenv-python gen.py [lo|all]; appvenv-python gen.py typst|ragged (needs typst)
"""
import json, os, subprocess, sys, tempfile, unicodedata
from xml.sax.saxutils import escape
from content import TITLE, SUBTITLE, AUTHOR, CHAPTERS

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.environ.get("HEB_FONT", "Liberation Serif")


def truth():
    units = [TITLE, SUBTITLE, AUTHOR]
    for h, ps in CHAPTERS:
        units += [h] + ps
    return {"title": TITLE, "headings": [h for h, _ in CHAPTERS],
            "paragraphs": [p for _, ps in CHAPTERS for p in ps], "units": units}


def fodt():
    body = [f'<text:p text:style-name="Title">{escape(TITLE)}</text:p>',
            f'<text:p text:style-name="Sub">{escape(SUBTITLE)}</text:p>',
            f'<text:p text:style-name="Sub">{escape(AUTHOR)}</text:p>']
    for h, ps in CHAPTERS:
        body.append(f'<text:h text:style-name="Chap" text:outline-level="1">{escape(h)}</text:h>')
        for i, p in enumerate(ps):
            body.append(f'<text:p text:style-name="{"First" if i == 0 else "Body"}">{escape(p)}</text:p>')
    font = f'style:font-name="{FONT}" style:font-name-complex="{FONT}"'
    rtl = 'style:writing-mode="rl-tb"'
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:meta="urn:oasis:names:tc:opendocument:xmlns:meta:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.text">
<office:meta><dc:title>{escape(TITLE)}</dc:title></office:meta>
<office:font-face-decls><style:font-face style:name="{FONT}" svg:font-family="'{FONT}'" style:font-family-generic="roman"/></office:font-face-decls>
<office:styles>
 <style:default-style style:family="paragraph"><style:paragraph-properties {rtl} fo:text-align="end"/>
  <style:text-properties {font} fo:font-size="12pt" style:font-size-complex="12pt" fo:language="he" fo:country="IL" style:language-complex="he" style:country-complex="IL"/></style:default-style>
 <style:style style:name="Body" style:family="paragraph"><style:paragraph-properties {rtl} fo:text-align="end" fo:text-indent="0.8cm" fo:margin-bottom="0.1cm" fo:line-height="125%"/>
  <style:text-properties {font} fo:font-size="12pt" style:font-size-complex="12pt"/></style:style>
 <style:style style:name="First" style:family="paragraph" style:parent-style-name="Body"><style:paragraph-properties fo:text-indent="0cm"/></style:style>
 <style:style style:name="Chap" style:family="paragraph"><style:paragraph-properties {rtl} fo:text-align="center" fo:break-before="page" fo:margin-top="1.5cm" fo:margin-bottom="0.8cm"/>
  <style:text-properties {font} fo:font-size="17pt" style:font-size-complex="17pt" fo:font-weight="bold" style:font-weight-complex="bold"/></style:style>
 <style:style style:name="Title" style:family="paragraph"><style:paragraph-properties {rtl} fo:text-align="center" fo:margin-top="5cm" fo:margin-bottom="0.8cm"/>
  <style:text-properties {font} fo:font-size="26pt" style:font-size-complex="26pt" fo:font-weight="bold" style:font-weight-complex="bold"/></style:style>
 <style:style style:name="Sub" style:family="paragraph"><style:paragraph-properties {rtl} fo:text-align="center" fo:margin-bottom="0.4cm"/>
  <style:text-properties {font} fo:font-size="14pt" style:font-size-complex="14pt"/></style:style>
 <style:style style:name="Foot" style:family="paragraph"><style:paragraph-properties {rtl} fo:text-align="center"/>
  <style:text-properties {font} fo:font-size="10pt" style:font-size-complex="10pt"/></style:style>
</office:styles>
<office:automatic-styles>
 <style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="14.8cm" fo:page-height="21cm" {rtl}
   fo:margin-top="1.8cm" fo:margin-bottom="1.2cm" fo:margin-left="1.8cm" fo:margin-right="1.8cm"/>
  <style:footer-style><style:header-footer-properties fo:min-height="0.6cm" fo:margin-top="0.4cm"/></style:footer-style></style:page-layout>
</office:automatic-styles>
<office:master-styles><style:master-page style:name="Standard" style:page-layout-name="pm1">
 <style:footer><text:p text:style-name="Foot"><text:page-number text:select-page="current"/></text:p></style:footer>
</style:master-page></office:master-styles>
<office:body><office:text>
{chr(10).join(body)}
</office:text></office:body></office:document>'''


def make_lo(out):
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "sipur.fodt")
        open(src, "w", encoding="utf-8").write(fodt())
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless",
                        "--convert-to", "pdf", "--outdir", tmp, src], check=True, capture_output=True, timeout=180)
        os.replace(os.path.join(tmp, "sipur.pdf"), out)


def esc(s):
    return "".join("\\" + c if c in "\\#$*_`[]<>@~=/" else c for c in s)


def make_typst(out, justify=True):
    import typst  # appvenv only; run via BOOKTR_PY
    parts = ['#set page(paper: "a5", margin: (x: 18mm, y: 20mm), footer: context align(center, text(size: 10pt, counter(page).display())))',
             f'#set text(font: "{FONT}", size: 12pt, lang: "he", dir: rtl)',
             f'#set par(justify: {str(justify).lower()}, first-line-indent: 1.5em, spacing: 0.5em, leading: 0.7em)',
             '#show heading: it => { pagebreak(weak: true); v(2em); align(center, text(size: 17pt, weight: "bold", it.body)); v(1em) }',
             f'#align(center + horizon)[#text(size: 26pt, weight: "bold")[{esc(TITLE)}] \\ #v(0.6em) #text(size: 14pt)[{esc(SUBTITLE)}] \\ #text(size: 14pt)[{esc(AUTHOR)}]]']
    for h, ps in CHAPTERS:
        parts.append(f"= {esc(h)}")
        for p in ps:
            parts.append(esc(p) + "\n")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "b.typ")
        open(src, "w", encoding="utf-8").write("\n\n".join(parts))
        open(out, "wb").write(typst.compile(src, font_paths=["/usr/share/fonts/truetype"]))


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    json.dump(truth(), open(os.path.join(HERE, "truth.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if which in ("lo", "all"):
        make_lo(os.path.join(HERE, "lo.pdf"))
    if which in ("typst",):
        make_typst(os.path.join(HERE, "typst.pdf"))
    if which in ("ragged",):  # Word-style flush-right/ragged-left body text
        make_typst(os.path.join(HERE, "ragged.pdf"), justify=False)
