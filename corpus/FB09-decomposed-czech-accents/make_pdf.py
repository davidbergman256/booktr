"""Generate an English hydrogeology paper by Czech/Slovak authors as pdfTeX
would with OT1-encoded Type1 fonts (Bitstream Charter, LaTeX `charter`
package without T1 fontenc): every Czech letter (ř š č ž ď ť ľ ů á í ...)
is built by TeX's \\accent primitive -- a separate spacing accent glyph
(caron/acute/ring, from the OT1 slots 0x13/0x14/0x17) drawn over the base
letter, raised by (height(base) - x-height) over ascenders and capitals,
emitted before the base letter, no /ToUnicode. Extraction thus yields
'ˇ' / '´' / '˚' / 'ı' next to plain letters.

Usage: make_pdf.py OUT.pdf
"""
import sys
import unicodedata
from pathlib import Path

import pikepdf

FONTDIR = Path("/usr/share/fonts/X11/Type1")
FONTS = {"R": "c0648bt_", "B": "c0632bt_", "I": "c0649bt_"}
NAMES = {"R": "MXHQSL+CharterBT-Roman", "B": "MXHQSM+CharterBT-Bold", "I": "MXHQSN+CharterBT-Italic"}

# OT1 (cmr) layout, as far as used
OT1 = {0x0C: "fi", 0x0D: "fl", 0x10: "dotlessi", 0x12: "grave", 0x13: "acute", 0x14: "caron",
       0x17: "ring", 0x22: "quotedblright", 0x5C: "quotedblleft", 0x7B: "endash", 0x7C: "emdash",
       0x27: "quoteright", 0x60: "quoteleft", 0x5E: "circumflex"}
STD = {32: "space", 33: "exclam", 35: "numbersign", 36: "dollar", 37: "percent", 38: "ampersand",
       40: "parenleft", 41: "parenright", 42: "asterisk", 43: "plus", 44: "comma", 45: "hyphen",
       46: "period", 47: "slash", 48: "zero", 49: "one", 50: "two", 51: "three", 52: "four", 53: "five",
       54: "six", 55: "seven", 56: "eight", 57: "nine", 58: "colon", 59: "semicolon", 61: "equal",
       63: "question", 64: "at", 91: "bracketleft", 93: "bracketright"}
for c in range(65, 91):
    STD[c] = chr(c)
for c in range(97, 123):
    STD[c] = chr(c)
ENC = {**STD, **OT1}
GLYPH2CODE = {v: k for k, v in ENC.items()}
CHAR2GLYPH = {"“": "quotedblleft", "”": "quotedblright", "–": "endash", "—": "emdash", "’": "quoteright",
              "‘": "quoteleft", "ı": "dotlessi"}
for code, name in STD.items():
    CHAR2GLYPH[chr(code)] = name
MARKS = {"\u0301": "acute", "\u030c": "caron", "\u030a": "ring", "\u0300": "grave", "\u0302": "circumflex"}


def read_afm(stem):
    metrics, xheight = {}, None
    for line in (FONTDIR / f"{stem}.afm").read_text(errors="replace").splitlines():
        if line.startswith("XHeight"):
            xheight = float(line.split()[1])
        if line.startswith("C "):
            parts = dict(p.strip().split(" ", 1) for p in line.split(";") if p.strip())
            b = [float(v) for v in parts["B"].split()]
            metrics[parts["N"].strip()] = (float(parts["WX"]), b)
    return metrics, xheight


AFM = {k: read_afm(v) for k, v in FONTS.items()}


def read_pfb(stem):
    data = (FONTDIR / f"{stem}.pfb").read_bytes()
    segs, i = [], 0
    while i < len(data) and data[i] == 0x80 and data[i + 1] in (1, 2):
        n = int.from_bytes(data[i + 2:i + 6], "little")
        segs.append(data[i + 6:i + 6 + n])
        i += 6 + n
    return segs[0], b"".join(segs[1:-1]) if len(segs) > 3 else segs[1], segs[-1]


def glyphs(text, style):
    """-> list of (glyph, [accents]) with ligatures fi/fl."""
    out = []
    text = unicodedata.normalize("NFD", text)
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in MARKS:
            out[-1][1].append(MARKS[ch])
            i += 1
            continue
        if text[i:i + 2] in ("fi", "fl") and (i + 2 >= len(text) or text[i + 2] not in MARKS):
            out.append((text[i:i + 2], []))
            i += 2
            continue
        name = CHAR2GLYPH[ch]
        out.append((name, []))
        i += 1
    # TeX: \'\i -- dotless i under an accent
    return [("dotlessi" if g == "i" and acc else g, acc) for g, acc in out]


def width(word, style, size):
    m = AFM[style][0]
    return sum(m[g][0] for g, _ in glyphs(word, style)) * size / 1000


class Page:
    def __init__(self):
        self.ops = []

    def word(self, x, y, word, style, size):
        metrics, xh = AFM[style]
        run, rx = [], x
        def flush():
            nonlocal run
            if run:
                s = bytes(run).replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
                self.ops.append(f"/F{style} {size:g} Tf 1 0 0 1 {rx:.3f} {y:.3f} Tm (".encode() + s + b") Tj")
            run = []
        cx = x
        for g, accents in glyphs(word, style):
            wg, bb = metrics[g]
            if accents:
                flush()
                h = max(bb[3], xh)
                for acc in accents:
                    wa = metrics[acc][0]
                    ax = cx + (wg - wa) * size / 2000
                    ay = y + (h - xh) * size / 1000
                    self.ops.append(f"/F{style} {size:g} Tf 1 0 0 1 {ax:.3f} {ay:.3f} Tm (\\{GLYPH2CODE[acc]:03o}) Tj".encode())
                rx = cx
                run = [GLYPH2CODE[g]]
                flush()
                rx = cx + wg * size / 1000
            else:
                if not run:
                    rx = cx
                run.append(GLYPH2CODE[g])
            cx += wg * size / 1000
        flush()


W, H = 595.276, 841.89
LEFT, TEXTW, TOP, BOTTOM = 125.0, 345.0, 760.0, 110.0


class Doc:
    def __init__(self):
        self.pages = [Page()]
        self.y = TOP

    def need(self, dy):
        if self.y - dy < BOTTOM:
            self.pages.append(Page())
            self.y = TOP

    def para(self, text, style="R", size=10, lead=12.0, indent=15.0, justify=True, center=False, space_after=0.0):
        words = text.split()
        lines, cur = [], []
        avail = TEXTW - indent
        for w in words:
            trial = cur + [w]
            if cur and sum(width(t, style, size) for t in trial) + .333 * size * (len(trial) - 1) > avail:
                lines.append(cur)
                cur, avail = [w], TEXTW
            else:
                cur = trial
        lines.append(cur)
        for n, line in enumerate(lines):
            self.need(lead)
            self.y -= lead
            x0 = LEFT + (indent if n == 0 else 0)
            ws = [width(w, style, size) for w in line]
            room = (TEXTW - (indent if n == 0 else 0)) - sum(ws)
            if center:
                gap = max(.333 * size, 3.6)
                x0 = LEFT + (TEXTW - sum(ws) - gap * (len(line) - 1)) / 2
            elif justify and n < len(lines) - 1 and len(line) > 1:
                gap = room / (len(line) - 1)
            else:
                gap = max(.333 * size, 3.6)
            x = x0
            for w, wd in zip(line, ws):
                self.pages[-1].word(x, self.y, w, style, size)
                x += wd + gap
        self.y -= space_after

    def heading(self, text, size=12):
        self.need(40)
        self.y -= 10
        self.para(text, "B", size, lead=size * 1.25, indent=0, justify=False, space_after=4)


TITLE = "Groundwater Recharge Dynamics in the Upper Sázava Basin, Bohemian–Moravian Highlands"
AUTHORS = "Jiří Řehák, Pavla Šťastná and Ľubomír Ďurčo"
AFFIL = ["Přírodovědecká fakulta, Univerzita Karlova, Albertov 6, 128 43 Praha 2",
         "Ústav geoniky AV ČR, Studentská 1768, 708 00 Ostrava-Poruba"]
ABSTRACT = ("Abstract. We quantify diffuse groundwater recharge in the crystalline headwaters of the "
            "Sázava River near Žďár nad Sázavou using fourteen years of soil moisture records and "
            "chloride mass balance. Recharge averaged 96 mm per year but fell by a third after the "
            "drought of 2015, when the springs of the Žďárské vrchy protected landscape area dried for "
            "the first time since records began at Křižánky.")
BODY = [
    ("1 Introduction", [
        "The Bohemian–Moravian Highlands form the main European watershed between the North Sea and the "
        "Black Sea. Their thin weathered mantle over gneiss and granite stores little water, yet the region "
        "supplies drinking water to Jihlava, Třebíč and parts of Brno through the reservoirs at Vír and Švařec. "
        "Local water managers at Povodí Vltavy and Povodí Moravy have long relied on spring discharge as the "
        "only indicator of aquifer health.",
        "Earlier work by Kněžek and Šindelář described the shallow fractured zone as a single reservoir. "
        "Later tracer tests near Ždírec nad Doubravou and Přibyslav showed instead that fast flow through "
        "the upper fractures bypasses the weathered zone during snowmelt, which the Czech literature calls "
        "“rychlý odtok” or fast runoff. Our study revisits these observations with a longer record.",
    ]),
    ("2 Study Area", [
        "The catchment above the gauge at Světlá nad Sázavou covers 302 square kilometres between Žďár, "
        "Hlinsko and Chotěboř. Forest dominates the higher ground around Devět skal and Žákova hora, while "
        "meadows and arable land surround the villages of Škrdlovice, Velká Losenice and Sázava. The ponds "
        "of Velké Dářko and Řeka regulate the upper course of the river.",
        "Mean annual precipitation reaches 760 mm at the station of Vojnův Městec and decreases to 640 mm "
        "near Přibyslav. Snow cover usually lasts from December to late March. The bedrock belongs to the "
        "Moldanubian zone; the soils are mostly acid cambisols with stagnic horizons in the valley bottoms "
        "near Ďáblov and Loďenice.",
    ]),
    ("3 Methods", [
        "Soil moisture was measured at eleven profiles operated by the Czech Hydrometeorological Institute "
        "(Český hydrometeorologický ústav, ČHMÚ) and by the Ústav geoniky in Ostrava. Recharge was estimated "
        "from the water balance of each profile and checked against the chloride content of spring water "
        "sampled monthly at Křižánky, Krátká and Herálec.",
        "Our Slovak colleague Ľubomír Ďurčo adapted the water balance model originally written for the "
        "Liptovská kotlina in Slovakia. Parameters were calibrated on the years 2004 to 2010 and tested "
        "on the years 2011 to 2018 without further changes.",
    ]),
    ("4 Results", [
        "Recharge ranged from 41 mm in 2015 to 158 mm in 2010, with a long term mean of 96 mm per year. "
        "Almost two thirds of the annual total arrived between February and April. After 2015 the "
        "springs below Žákova hora and at Šlakhamry stopped flowing for several weeks every summer, "
        "and the shallow wells in Škrdlovice and Účelná had to be deepened.",
        "The chloride mass balance gave slightly lower values than the soil water balance, which we "
        "attribute to dry deposition under the spruce stands. The difference was largest at the forest "
        "profile of Řásná and smallest in the meadows near Šťáhlavy.",
    ]),
    ("5 Discussion", [
        "Our results confirm the warning of Šťastná and Řehák that the springs of the Highlands respond to "
        "drought within a single season. Water managers in Žďár nad Sázavou and Jihlava should therefore "
        "treat spring discharge as an early signal rather than a lagging one, and they should protect the "
        "recharge zones on the upper slopes from further drainage.",
    ]),
]
SOUHRN = ("Souhrn. Studie hodnotí doplňování podzemních vod v horním povodí Sázavy u Žďáru nad Sázavou. "
          "Průměrné doplňování činilo 96 mm ročně, po suchu v roce 2015 však kleslo o třetinu a prameny "
          "Žďárských vrchů poprvé vyschly.")
REFS = [
    "Kněžek, M., Šindelář, P. (1994): Hydrogeologie krystalinika Českomoravské vrchoviny. Český geologický ústav, Praha.",
    "Řehák, J., Šťastná, P. (2017): Odezva pramenů na sucho v Žďárských vrších. Vodní hospodářství 67, 12–19.",
    "Ďurčo, Ľ. (2009): Bilančný model pôdnej vlhkosti pre Liptovskú kotlinu. Acta Hydrologica Slovaca 10, 33–41.",
]


def build(out):
    d = Doc()
    d.y -= 20
    d.para(TITLE, "B", 17, lead=21, indent=0, center=True, space_after=10)
    d.para(AUTHORS, "R", 12, lead=15, indent=0, center=True, space_after=4)
    for a in AFFIL:
        d.para(a, "I", 9, lead=11, indent=0, center=True)
    d.y -= 14
    d.para(ABSTRACT, "R", 9, lead=11, indent=0, space_after=6)
    for head, paras in BODY:
        d.heading(head)
        for n, p in enumerate(paras):
            d.para(p, indent=0 if n == 0 else 15)
    d.heading("Souhrn")
    d.para(SOUHRN, "I", 10, indent=0)
    d.heading("References")
    for r in REFS:
        d.para(r, "R", 9, lead=11, indent=0, justify=False, space_after=2)

    pdf = pikepdf.new()
    pdf.docinfo["/Producer"] = "pdfTeX-1.40.21"
    pdf.docinfo["/Creator"] = "LaTeX with hyperref"
    pdf.docinfo["/Title"] = TITLE.replace("–", "-")
    fonts = {}
    for style, stem in FONTS.items():
        a, b, c = read_pfb(stem)
        ff = pikepdf.Stream(pdf, a + b + c)
        ff["/Length1"], ff["/Length2"], ff["/Length3"] = len(a), len(b), len(c)
        metrics, xh = AFM[style]
        desc = pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name("/" + NAMES[style]),
                                  Flags=34 + (64 if style == "I" else 0), FontBBox=[-162, -237, 1194, 963],
                                  ItalicAngle=-11 if style == "I" else 0, Ascent=737, Descent=-237,
                                  CapHeight=672, XHeight=xh, StemV=80 if style == "R" else 120, FontFile=ff)
        diffs = [0]
        for code in range(0, 128):
            diffs.append(pikepdf.Name("/" + ENC.get(code, ".notdef")))
        widths = [metrics.get(ENC.get(code, ""), (0,))[0] for code in range(0, 128)]
        fonts["/F" + style] = pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name("/" + NAMES[style]),
            FirstChar=0, LastChar=127, Widths=widths, FontDescriptor=pdf.make_indirect(desc),
            Encoding=pikepdf.Dictionary(Type=pikepdf.Name.Encoding, Differences=diffs)))
    for n, page in enumerate(d.pages, 1):
        folio = Page()
        folio.word(W / 2 - 2.5, 70, str(n), "R", 10)
        content = b"BT\n" + b"\n".join(page.ops + folio.ops) + b"\nET\n"
        pg = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, W, H],
                                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(fonts)),
                                Contents=pdf.make_stream(content))
        pdf.pages.append(pikepdf.Page(pg))
    pdf.save(out, compress_streams=True)


if __name__ == "__main__":
    build(sys.argv[1])
