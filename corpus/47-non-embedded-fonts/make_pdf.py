"""Generate 47-non-embedded-fonts variants.

A 4-page A4 local-history society paper exported by an old Windows print/PDF
pipeline that did NOT embed any font (the "Do not embed fonts" job option of
PDF printer drivers, older PDFCreator/Ghostscript profiles, report writers):

* body in non-embedded TrueType "Times New Roman" / "Times New Roman,Italic"
  (BaseFont names with spaces -> /Times#20New#20Roman,Italic),
* headings in non-embedded TrueType "Arial,Bold",
* figure caption and pull quote in a non-embedded TrueType font whose
  BaseFont is the UTF-8 name of Yu Mincho (author's Word was set to a
  Japanese locale; Word writes /#E6#B8#B8#E6#98#8E#E6#9C#9D),
* Greek letters and bullets in the standard-14 Symbol font,
  check marks in standard-14 ZapfDingbats, running header in Helvetica.

Variants (python make_pdf.py VARIANT OUT.pdf):
  widths   - every TrueType font has /FirstChar /LastChar /Widths (spec-correct)
  nowidths - the non-embedded TrueType fonts omit /Widths (sloppy report
             writers / PHP libraries treat "Arial" and "Times New Roman" as
             if they were base-14 fonts); viewers use the system font metrics
  (No footnotes: the stock --mock pseudo rewrites [[FN:..]] tokens.)
  symbolic - like widths, but fonts are flagged Symbolic (Flags 4) with no
             /Encoding, as Distiller writes for TrueType fonts with a (3,0) cmap
"""
import io
import sys

import pikepdf
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw
from reportlab.pdfbase.pdfmetrics import getFont

LIB = "/usr/share/fonts/truetype/liberation/"
W, H = 595.0, 842.0
LM, RM = 72.0, 72.0
TEXT_W = W - LM - RM


class TT:
    def __init__(self, path):
        f = TTFont(path)
        self.cmap = f.getBestCmap()
        self.hmtx = f["hmtx"]
        self.upem = f["head"].unitsPerEm

    def width(self, ch):
        code = ord(ch)
        g = self.cmap.get(code)
        if g is None:
            return 500
        return self.hmtx[g][0] * 1000 / self.upem


class AFM:
    def __init__(self, name):
        self.f = getFont(name)

    def width(self, ch):
        return self.f.stringWidth(ch, 1000) if ch else 0


FONTS = {
    # key: (BaseFont bytes, subtype, metrics, flags)
    "R": (b"Times New Roman", "TrueType", TT(LIB + "LiberationSerif-Regular.ttf"), 34),
    "I": (b"Times New Roman,Italic", "TrueType", TT(LIB + "LiberationSerif-Italic.ttf"), 98),
    "B": (b"Arial,Bold", "TrueType", TT(LIB + "LiberationSans-Bold.ttf"), 262176),
    "Y": ("游明朝".encode("utf-8"), "TrueType", TT(LIB + "LiberationSerif-Regular.ttf"), 34),
    "S": (b"Symbol", "Type1", None, 4),
    "Z": (b"ZapfDingbats", "Type1", None, 4),
    "H": (b"Helvetica", "Type1", None, 32),
}
SYMBOL = AFM("Symbol")
# Symbol font codes for the Greek letters used (Adobe Symbol encoding)
SYMBOL_CODES = {"α": "a", "β": "b", "λ": "l", "μ": "m", "≈": "\xbb", "•": "\xb7", "°": "\xb0", "×": "\xb4"}


def width(font, text, size):
    if font == "^":
        return width("R", text, size * .6)
    if font == "S":
        return sum(SYMBOL.width(SYMBOL_CODES[c]) for c in text) * size / 1000
    if font == "Z":
        return 0.79 * size * len(text)
    if font == "H":
        return getFont("Helvetica").stringWidth(text, size)
    m = FONTS[font][2]
    return sum(m.width(c) for c in text) * size / 1000


def encode(font, text):
    if font == "S":
        return "".join(SYMBOL_CODES[c] for c in text).encode("latin-1")
    if font == "Z":
        return b"4" * len(text)  # a20: check mark
    return text.encode("cp1252")


def esc(b):
    return b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def runs_of(markup, base):
    """'*x*' italic, '{α}' symbol, '[v]' dingbat check."""
    out, font, buf = [], base, ""
    i = 0
    while i < len(markup):
        c = markup[i]
        if c == "*":
            if buf:
                out.append((font, buf))
            buf = ""
            font = "I" if font != "I" else base
        elif c == "{":
            j = markup.index("}", i)
            if buf:
                out.append((font, buf))
            buf = ""
            out.append(("S", markup[i + 1:j]))
            i = j
        elif c == "^":
            if buf:
                out.append((font, buf))
            buf = ""
            out.append(("^", markup[i + 1]))
            i += 1
        elif c == "[":
            j = markup.index("]", i)
            if buf:
                out.append((font, buf))
            buf = ""
            out.append(("Z", "v"))
            i = j
        else:
            buf += c
        i += 1
    if buf:
        out.append((font, buf))
    return out


def words_of(runs):
    """Split runs into words, each word a list of (font, text) runs; keep spaces as separators."""
    words, cur = [], []
    for font, text in runs:
        parts = text.split(" ")
        for k, part in enumerate(parts):
            if k > 0:
                words.append(cur)
                cur = []
            if part:
                cur.append((font, part))
    words.append(cur)
    return [w for w in words if w]


def wrap(markup, base, size, measure, indent=0.0):
    words = words_of(runs_of(markup, base))
    space = width(base, " ", size)
    lines, cur, cur_w = [], [], 0.0
    for w in words:
        ww = sum(width(f, t, size) for f, t in w)
        avail = measure - (indent if not lines else 0)
        if cur and cur_w + space + ww > avail:
            lines.append(cur)
            cur, cur_w = [w], ww
        else:
            cur_w += (space if cur else 0) + ww
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines, space


class Page:
    def __init__(self):
        self.ops = []
        self.used = set()
        self.images = []

    def line(self, x, y, line_words, base, size, extra_space=0.0):
        """One BT block per line, as print drivers write it: font switches
        inside the line, real space characters, Tw for justification."""
        runs = []
        for n, w in enumerate(line_words):
            if n:
                runs.append([base, " "])
            for font, text in w:
                if runs and runs[-1][0] == font:
                    runs[-1][1] += text
                else:
                    runs.append([font, text])
        # merge a lone space run into the preceding run of another font
        merged = []
        for font, text in runs:
            if text == " " and merged and merged[-1][0] not in ("S", "Z", "^"):
                merged[-1][1] += " "
            elif merged and merged[-1][0] == font:
                merged[-1][1] += text
            else:
                merged.append([font, text])
        ops = [b"BT %.3f Tw 1 0 0 1 %.2f %.2f Tm" % (extra_space, x, y)]
        for font, text in merged:
            if font == "^":
                self.used.add("R")
                ops.append(b"/FR %.2f Tf %.2f Ts (%s) Tj 0 Ts" % (size * .6, size * .38, esc(text.encode())))
                continue
            self.used.add(font)
            ops.append(b"/F%s %.2f Tf (%s) Tj" % (font.encode(), size, esc(encode(font, text))))
        ops.append(b"ET")
        self.ops.append(b" ".join(ops))

    def text(self, x, y, font, size, s):
        self.used.add(font)
        self.ops.append(b"BT /F%s %.2f Tf %.2f %.2f Td (%s) Tj ET" % (font.encode(), size, x, y, esc(encode(font, s))))

    def para(self, y, markup, base="R", size=11.0, lead=14.0, indent=18.0, justify=True, measure=TEXT_W, x0=LM):
        lines, space = wrap(markup, base, size, measure, indent)
        for k, ln in enumerate(lines):
            x = x0 + (indent if k == 0 else 0)
            extra = 0.0
            if justify and k < len(lines) - 1 and len(ln) > 1:
                natural = sum(sum(width(f, t, size) for f, t in w) for w in ln) + space * (len(ln) - 1)
                extra = (measure - (indent if k == 0 else 0) - natural) / (len(ln) - 1)
            self.line(x, y, ln, base, size, extra)
            y -= lead
        return y


def font_dict(pdf, key, variant):
    base, subtype, metrics, flags = FONTS[key]
    d = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name("/" + subtype),
                           BaseFont=pikepdf.Name("/" + base.decode("utf-8")))
    if key == "H":
        d.Encoding = pikepdf.Name.WinAnsiEncoding
    if subtype == "TrueType":
        if variant == "symbolic":
            flags = (flags & ~32) | 4
        else:
            d.Encoding = pikepdf.Name.WinAnsiEncoding
        fd = pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor,
                                FontName=pikepdf.Name("/" + base.decode("utf-8")),
                                Flags=flags, FontBBox=[-568, -216, 2000, 891], ItalicAngle=-15 if key == "I" else 0,
                                Ascent=891, Descent=-216, CapHeight=662, StemV=80 if key != "B" else 136)
        d.FontDescriptor = pdf.make_indirect(fd)
        if variant != "nowidths":
            d.FirstChar = 32
            d.LastChar = 255
            ws = []
            for code in range(32, 256):
                try:
                    ch = bytes([code]).decode("cp1252")
                    ws.append(round(metrics.width(ch)))
                except UnicodeDecodeError:
                    ws.append(0)
            d.Widths = pikepdf.Array(ws)
    return pdf.make_indirect(d)


def mill_png():
    im = Image.new("RGB", (900, 560), (236, 230, 214))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 380, 900, 560], fill=(120, 150, 170))
    for k in range(10):
        dr.line([0, 400 + k * 16, 900, 404 + k * 16], fill=(90, 120, 140), width=3)
    dr.rectangle([260, 150, 640, 390], fill=(150, 110, 80), outline=(60, 40, 30), width=6)
    dr.polygon([(240, 150), (450, 40), (660, 150)], fill=(90, 60, 50))
    dr.ellipse([590, 250, 760, 420], outline=(40, 30, 20), width=10)
    for k in range(12):
        import math
        a = k * math.pi / 6
        dr.line([675, 335, 675 + 85 * math.cos(a), 335 + 85 * math.sin(a)], fill=(40, 30, 20), width=6)
    for x in (320, 420, 520):
        dr.rectangle([x, 220, x + 50, 290], fill=(230, 210, 140), outline=(60, 40, 30), width=4)
    dr.rectangle([430, 310, 490, 390], fill=(70, 50, 40))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70)
    return im.size, buf.getvalue()


ABSTRACT = ("Tidal mills once ground corn along both banks of the Severn estuary. This paper gathers the "
            "surviving leases, estate maps and a single photograph to describe four of them, and argues that "
            "their decline after 1850 owed more to the railway than to the silting of their ponds.")

P1 = [
    "Few visitors to the estuary today notice the low banks of stone that once enclosed the mill ponds at Lydney, "
    "Purton and Awre. At high water the ponds filled through a flap gate; as the tide fell the miller released the "
    "stored water through his wheel, working for perhaps four hours in every twelve. The arrangement was ancient, "
    "cheap to build and entirely dependent on the moon.",
    "The documentary record is thin. Estate surveys mention the mills only as rent-paying tenements, and the "
    "parish registers name a miller now and then without saying which mill he worked. What follows is therefore a "
    "reconstruction, assembled from leases held at Gloucester, two printed county histories and the recollections "
    "of families who lived beside the ponds within living memory.",
]
P2 = [
    "The mill at Lydney stood at the mouth of the Pill, where a stone dam closed a natural creek. A lease of 1712 "
    "describes it as *a water corn mill driven by the flowing of the sea*, with a pond of roughly three acres. "
    "Measured from the estate map, the usable head was small: a fall of {≈} 1.8 metres at the start of each "
    "ebb, declining to almost nothing as the pond emptied.",
    "Using the simple relation P = {α} {μ} g Q h, with an overall efficiency {α} of about 0.6 for an undershot "
    "wheel of this kind, the mill could have delivered between three and five horsepower for the first hour of "
    "each working tide. That is enough for a single pair of stones, which agrees with the inventory of 1748.",
    "The surviving accounts list three regular kinds of work done at the mill:",
]
BULLETS = [
    "grinding barley and oats for the farms of the manor, paid in multure;",
    "grinding wheat for the bakers of Lydney town, paid in coin;",
    "occasional fulling of cloth, recorded only in the years before 1760.",
]
P3 = [
    "By the middle of the nineteenth century the mill was let to the same family for three generations. "
    "The census of 1851 records the miller, his wife, two sons and a servant; the census of 1871 lists the "
    "building as *uninhabited*. Between those dates the South Wales Railway opened along the shore, and with it "
    "came cheap flour milled by steam in Bristol and Gloucester.",
    "Silting has often been blamed for the end of the tidal mills, and the pond at Purton certainly filled with "
    "mud once its gate was neglected. Yet the leases show that the ponds were dredged regularly while the mills "
    "paid their way. Silting followed abandonment; it did not cause it.",
]
QUOTE = ("\u201cThe old mill pond was full of eels, and we children were told never to go near the gate when "
         "the tide was making.\u201d \u2014 Mrs. E. Harper, recorded at Purton in 1978.")
P4 = [
    "Four conclusions may be drawn. First, the tidal mills of the estuary were small, each with a single pair of "
    "stones. Second, they were profitable for as long as local grain was ground locally. Third, the railway "
    "removed that condition within twenty years. Fourth, the physical remains are now so slight that they deserve "
    "recording before the next sea defence scheme removes them altogether.",
    "Checklist for field recording, as used by the society\u2019s volunteers:",
]
CHECKS = [
    "photograph the dam and the gate opening from both sides;",
    "measure the pond area from the current Ordnance Survey map;",
    "note any surviving stones, iron work or timber in the wheel pit.",
]
NOTES = {
    1: "1 Gloucestershire Archives, D421/E12, lease of 12 March 1712.",
    2: "2 Values of {λ} and {β} follow the notation of the 1932 survey; the figure assumes a pond depth of 1.2 m.",
    3: "3 The National Archives, HO 107/1959 (1851) and RG 10/2633 (1871).",
}


def header(p, n):
    p.text(LM, H - 40, "H", 8, "Transactions of the Severn Estuary History Society \u2014 Vol. 41 (2019)")
    p.text(W / 2 - 4, 36, "H", 9, str(n))


def footnote(p, y, markup):
    p.ops.append(b"0.5 w %.2f %.2f m %.2f %.2f l S" % (LM, y + 12, LM + 140, y + 12))
    return p.para(y, markup, base="R", size=8.5, lead=10.5, indent=0, justify=False)


def build(variant, out):
    pdf = pikepdf.new()
    pdf.docinfo = pdf.make_indirect(pikepdf.Dictionary(Title="Tidal mills of the Severn estuary", Author="M. J. Pritchard",
                                     Creator="Microsoft Word - tidal_mills_final.doc",
                                     Producer="PDFCreator 0.9.3 / GPL Ghostscript 8.54"))
    fonts = {k: font_dict(pdf, k, variant) for k in FONTS}
    pages = []

    # ---- page 1: title + abstract + intro
    p = Page()
    header(p, 1)
    title = "Tidal Mills of the Severn Estuary"
    p.text((W - width("B", title, 20)) / 2, H - 110, "B", 20, title)
    by = "M. J. Pritchard"
    p.text((W - width("I", by, 12)) / 2, H - 135, "I", 12, by)
    p.text(LM, H - 180, "B", 11, "Abstract")
    y = p.para(H - 197, ABSTRACT, base="R", size=10, lead=12.5, indent=0, measure=TEXT_W)
    y -= 14
    p.text(LM, y, "B", 13, "1. Introduction")
    y -= 20
    for t in P1:
        y = p.para(y, t) - 4
    pages.append(p)

    # ---- page 2: Lydney, formula with Greek, bullets, footnotes
    p = Page()
    header(p, 2)
    y = H - 80
    p.text(LM, y, "B", 13, "2. The mill at Lydney")
    y -= 20
    y = p.para(y, P2[0], base="R") - 4
    y = p.para(y, P2[1]) - 4
    y = p.para(y, P2[2]) - 4
    for b in BULLETS:
        p.used.add("S")
        p.ops.append(b"BT /FS 11 Tf %.2f %.2f Td (\xb7) Tj ET" % (LM + 14, y))
        y = p.para(y, b, indent=0, measure=TEXT_W - 30, x0=LM + 30, justify=False) - 2
    pages.append(p)

    # ---- page 3: figure + caption + decline
    p = Page()
    header(p, 3)
    y = H - 80
    p.text(LM, y, "B", 13, "3. Decline after 1850")
    y -= 20
    y = p.para(y, P3[0]) - 8
    (iw, ih), jpg = mill_png()
    dw = 300
    dh = dw * ih / iw
    ix = (W - dw) / 2
    iy = y - dh
    p.images.append((jpg, iw, ih))
    p.ops.append(b"q %.2f 0 0 %.2f %.2f %.2f cm /Im0 Do Q" % (dw, dh, ix, iy))
    y = iy - 14
    cap = "Figure 1. The Lydney tidal mill about 1890, from a glass negative in a private collection."
    y = p.para(y, cap, base="Y", size=9, lead=11, indent=0, justify=False, measure=TEXT_W - 60, x0=LM + 30) - 12
    y = p.para(y, P3[1]) - 8
    y = p.para(y, QUOTE, base="Y", size=10, lead=12.5, indent=0, justify=False, measure=TEXT_W - 60, x0=LM + 30)
    pages.append(p)

    # ---- page 4: conclusions + check list
    p = Page()
    header(p, 4)
    y = H - 80
    p.text(LM, y, "B", 13, "4. Conclusions")
    y -= 20
    y = p.para(y, P4[0]) - 4
    y = p.para(y, P4[1]) - 4
    for b in CHECKS:
        p.used.add("Z")
        p.ops.append(b"BT /FZ 10 Tf %.2f %.2f Td (4) Tj ET" % (LM + 12, y))
        y = p.para(y, b, indent=0, measure=TEXT_W - 30, x0=LM + 30, justify=False) - 2
    pages.append(p)

    for p in pages:
        res = pikepdf.Dictionary(Font=pikepdf.Dictionary({"/F" + k: fonts[k] for k in sorted(p.used | {"H"})}))
        if p.images:
            jpg, iw, ih = p.images[0]
            img = pikepdf.Stream(pdf, jpg, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=iw,
                                 Height=ih, ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8,
                                 Filter=pikepdf.Name.DCTDecode)
            res.XObject = pikepdf.Dictionary(Im0=img)
        content = pikepdf.Stream(pdf, b"\n".join(p.ops))
        page = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, W, H], Resources=res, Contents=content)
        pdf.pages.append(pikepdf.Page(page))
    pdf.save(out, compress_streams=True)


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
