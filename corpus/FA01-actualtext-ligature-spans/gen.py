"""Generate FA01 variants (toolsvenv python; needs soffice).

  lo.pdf      LibreOffice Writer "Export as PDF" (A5, FreeSerif with fi/fl ligatures, Devanagari
              conjuncts, Arabic) -- the untouched export: LO wraps every glyph cluster that is not
              1:1 with its characters in /Span <</ActualText ...>> BDC ... EMC.
  broken.pdf  the same export after a "PDF optimiser"/font-subsetting tool rewrote the fonts'
              /ToUnicode CMaps: every glyph used inside an /ActualText span (ligatures, conjunct
              and half forms, reph, matras, Arabic positional forms) is mapped to a wrong but
              plausible code (ASCII letters / Latin-1), glyphs only drawn outside spans keep their
              correct mapping. Any reader of raw glyph codes reads garbage ("Xrst", "prQ..."),
              any reader honouring /ActualText (Acrobat copy, pdf.js) reads the true text.
  nomap.pdf   same, but those glyphs are simply missing from ToUnicode (pdfminer "(cid:N)").
Usage: gen.py [all|lo|first|pua|nomap]
"""
import json, os, re, subprocess, sys, tempfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from content import TITLE, SUBTITLE, AUTHOR, CHAPTERS, units  # noqa: E402

FONT = "FreeSerif"


def fodt():
    body = [f'<text:p text:style-name="Title">{escape(TITLE)}</text:p>',
            f'<text:p text:style-name="Sub">{escape(SUBTITLE)}</text:p>',
            f'<text:p text:style-name="Sub">{escape(AUTHOR)}</text:p>']
    for h, ps in CHAPTERS:
        body.append(f'<text:h text:style-name="Chap" text:outline-level="1">{escape(h)}</text:h>')
        for i, p in enumerate(ps):
            body.append(f'<text:p text:style-name="{"First" if i == 0 else "Body"}">{escape(p)}</text:p>')
    font = (f'style:font-name="{FONT}" style:font-name-complex="{FONT}" style:font-name-asian="{FONT}"')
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
 <style:default-style style:family="paragraph"><style:paragraph-properties fo:text-align="justify"/>
  <style:text-properties {font} fo:font-size="11.5pt" style:font-size-complex="11.5pt" fo:language="en" fo:country="GB" style:language-complex="hi" style:country-complex="IN" fo:hyphenate="false"/></style:default-style>
 <style:style style:name="Body" style:family="paragraph"><style:paragraph-properties fo:text-align="justify" fo:text-indent="0.6cm" fo:margin-bottom="0.05cm" fo:line-height="125%"/>
  <style:text-properties {font} fo:font-size="11.5pt" style:font-size-complex="11.5pt"/></style:style>
 <style:style style:name="First" style:family="paragraph" style:parent-style-name="Body"><style:paragraph-properties fo:text-indent="0cm"/></style:style>
 <style:style style:name="Chap" style:family="paragraph"><style:paragraph-properties fo:text-align="center" fo:break-before="page" fo:margin-top="1.5cm" fo:margin-bottom="0.8cm"/>
  <style:text-properties {font} fo:font-size="16pt" style:font-size-complex="16pt" fo:font-weight="bold" style:font-weight-complex="bold"/></style:style>
 <style:style style:name="Title" style:family="paragraph"><style:paragraph-properties fo:text-align="center" fo:margin-top="5cm" fo:margin-bottom="0.8cm"/>
  <style:text-properties {font} fo:font-size="24pt" style:font-size-complex="24pt" fo:font-weight="bold" style:font-weight-complex="bold"/></style:style>
 <style:style style:name="Sub" style:family="paragraph"><style:paragraph-properties fo:text-align="center" fo:margin-bottom="0.4cm"/>
  <style:text-properties {font} fo:font-size="13pt" style:font-size-complex="13pt"/></style:style>
 <style:style style:name="Foot" style:family="paragraph"><style:paragraph-properties fo:text-align="center"/>
  <style:text-properties {font} fo:font-size="9pt" style:font-size-complex="9pt"/></style:style>
</office:styles>
<office:automatic-styles>
 <style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="14.8cm" fo:page-height="21cm"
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
        src = os.path.join(tmp, "breath.fodt")
        open(src, "w", encoding="utf-8").write(fodt())
        subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp}/profile", "--headless",
                        "--convert-to", "pdf", "--outdir", tmp, src], check=True, capture_output=True, timeout=180)
        os.replace(os.path.join(tmp, "breath.pdf"), out)


def _ligature(text) -> bool:
    """A glyph standing for several characters outside any span: f-ligatures, lam-alef."""
    return bool(text) and len(text) > 1


def _parse_cmap(data: bytes) -> dict[int, str]:
    out = {}
    for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            out[int(src, 16)] = bytes.fromhex(dst.decode()).decode("utf-16-be")
    return out


def _write_cmap(mapping: dict[int, str]) -> bytes:
    lines = ["/CIDInit/ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo<<", "/Registry (Adobe)", "/Ordering (UCS)", "/Supplement 0", ">> def",
             "/CMapName/Adobe-Identity-UCS def", "/CMapType 2 def",
             "1 begincodespacerange", "<00> <FF>", "endcodespacerange"]
    items = sorted(mapping.items())
    for i in range(0, len(items), 100):
        chunk = items[i:i + 100]
        lines.append(f"{len(chunk)} beginbfchar")
        lines += [f"<{k:02X}> <{v.encode('utf-16-be').hex().upper()}>" for k, v in chunk]
        lines.append("endbfchar")
    lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end", ""]
    return "\n".join(lines).encode()


def postprocess(src, out, mode):
    """Wrap ligature glyphs in /Span ActualText (Word/Skia style) and break ToUnicode.

    mode: 'first' - a glyph maps to the first character of its cluster only (Chrome/Skia,
                    Word for many Indic fonts): "office" reads "oce", "प्रा" reads "प".
          'pua'   - complex glyphs map to Private Use Area codes (legacy Indic font cmaps).
          'nomap' - complex glyphs have no ToUnicode entry at all.
    """
    import pikepdf
    pdf = pikepdf.open(src)
    fonts = {}
    for page in pdf.pages:
        for name, font in page.Resources.Font.items():
            fonts.setdefault(font.objgen, (font, _parse_cmap(font.ToUnicode.read_bytes())))
    span_codes: dict[tuple, str] = {}  # (font objgen, code) -> text of the first span it occurs in
    for page in pdf.pages:
        res_fonts = {str(k): v.objgen for k, v in page.Resources.Font.items()}
        ops = pikepdf.parse_content_stream(page)
        new = []
        font = None
        stack = []
        for operands, op in ops:
            opn = str(op)
            if opn == "Tf":
                font = res_fonts[str(operands[0])]
            if opn == "BDC":
                props = operands[1]
                text = None
                if isinstance(props, pikepdf.Dictionary) and "/ActualText" in props:
                    text = str(props.ActualText)
                stack.append(text)
            elif opn == "BMC":
                stack.append(None)
            elif opn == "EMC" and stack:
                stack.pop()
            in_span = next((t for t in reversed(stack) if t is not None), None)
            if opn in ("Tj", "TJ") and font is not None:
                cmap = fonts[font][1]
                elems = list(operands[0]) if opn == "TJ" else [operands[0]]
                if in_span is not None:
                    for e in elems:
                        if isinstance(e, pikepdf.String):
                            for b in bytes(e):
                                span_codes.setdefault((font, b), in_span)
                    new.append((operands, op))
                    continue
                if not any(isinstance(e, pikepdf.String) and any(_ligature(cmap.get(b)) for b in bytes(e))
                           for e in elems):
                    new.append((operands, op))
                    continue
                run = []
                def flush():
                    if run:
                        new.append(([pikepdf.Array(list(run))], pikepdf.Operator("TJ")))
                        run.clear()
                for e in elems:
                    if not isinstance(e, pikepdf.String):
                        run.append(e)
                        continue
                    buf = b""
                    for b in bytes(e):
                        if _ligature(cmap.get(b)):
                            if buf:
                                run.append(pikepdf.String(buf))
                                buf = b""
                            flush()
                            new.append(([pikepdf.Name("/Span"), pikepdf.Dictionary(ActualText=pikepdf.String(cmap[b]))],
                                        pikepdf.Operator("BDC")))
                            new.append(([pikepdf.String(bytes([b]))], pikepdf.Operator("Tj")))
                            new.append(([], pikepdf.Operator("EMC")))
                            span_codes.setdefault((font, b), cmap[b])
                        else:
                            buf += bytes([b])
                    if buf:
                        run.append(pikepdf.String(buf))
                flush()
                continue
            new.append((operands, op))
        page.Contents = pdf.make_stream(pikepdf.unparse_content_stream(new))
    for objgen, (font, cmap) in fonts.items():
        mapping = dict(cmap)
        for (f, code), text in span_codes.items():
            if f != objgen:
                continue
            orig = cmap.get(code)
            if orig and len(orig) == 1 and orig.isascii():
                continue  # a plain base letter (n of n + combining tilde) keeps its code
            if mode == "first":
                mapping[code] = (cmap.get(code) or text)[0]
            elif mode == "pua":
                mapping[code] = chr(0xE000 + code)
            else:
                mapping.pop(code, None)
        font.ToUnicode = pdf.make_stream(_write_cmap(mapping))
    pdf.save(out)
    return span_codes


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("all", "lo"):
        make_lo(os.path.join(HERE, "lo.pdf"))
    for mode in ("first", "pua", "nomap"):
        if what in ("all", mode):
            postprocess(os.path.join(HERE, "lo.pdf"), os.path.join(HERE, f"{mode}.pdf"), mode)
    json.dump({"title": TITLE, "headings": [h for h, _ in CHAPTERS],
               "paragraphs": [p for _, ps in CHAPTERS for p in ps], "units": units()},
              open(os.path.join(HERE, "truth.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
