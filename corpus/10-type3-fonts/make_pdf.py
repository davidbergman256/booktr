"""Synthesize an old arXiv-style preprint whose ENTIRE text is set in Type3 bitmap fonts.

This mimics a 1990s LaTeX paper run through dvips with Metafont PK (bitmap) fonts and then
ps2pdf (Ghostscript): every glyph is a Type3 CharProc that paints a 1-bit inline image mask
(`d1` + `BI /IM true ... EI`) at 300 dpi. No TrueType/Type1 font, no ToUnicode CMap.
No space glyphs exist: inter-word gaps are TJ kerning, like dvips output.

Variants (--variant):
  std   : y-up user space, FontMatrix = 1/em-pixels, `Tf 10`; standard glyph names in /Differences
  flip  : dvips coordinate system: page CTM `0.24 0 0 -0.24 0 792 cm` (y-down, 300 dpi units),
          FontMatrix [1 0 0 -1 0 0], `Tf 1`; standard glyph names
  opaque: like flip, but Ghostscript-style opaque glyph names (/a0 /a1 ...) with codes assigned in
          first-use order -> the text layer is not decodable; only the rendered glyphs are readable.
Writes <out>.pdf and <out>.truth.json (per-page OCR-mock JSON with the true text).
"""
import argparse
import json
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFont

DPI = 300
PT = DPI / 72.0
FONTDIR = "/System/Library/Fonts/Supplemental/"

TITLE = "Relaxation Dynamics of Weakly Coupled Oscillator Chains"
AUTHORS = "J. R. Whitcombe and E. Fréchet"
AFFIL = "Department of Physics, University of Leeds"
PAGES = [
    [
        ("title", TITLE),
        ("center", AUTHORS),
        ("center", AFFIL),
        ("heading", "Abstract"),
        ("para", "We study the relaxation of a chain of weakly coupled anharmonic oscillators towards "
                 "thermal equilibrium. Using a simple kinetic description, we show that the decay rate "
                 "scales with the square of the coupling constant α and is insensitive to the boundary "
                 "conditions for sufficiently long chains."),
        ("heading", "1. Introduction"),
        ("para", "The question of how an isolated mechanical system reaches equilibrium is as old as "
                 "statistical mechanics itself. Fermi, Pasta and Ulam found that a nonlinear chain could "
                 "return almost exactly to its initial state, a result that surprised its authors and "
                 "inspired several decades of numerical experiments."),
        ("para", "In this note we revisit the problem with modest computational means. Our aim is not to "
                 "settle the debate but to offer a clear picture of the first stage of relaxation, in which "
                 "energy flows from a few long waves to the short waves of the chain."),
    ],
    [
        ("heading", "2. The model"),
        ("para", "We consider N identical particles of unit mass joined by springs with a quartic "
                 "correction of strength β. The ends of the chain are either fixed or periodic, and the "
                 "initial energy is placed in the lowest normal mode only."),
        ("para", "The equations of motion are integrated with a symplectic scheme of fourth order. The time "
                 "step is chosen so that the total energy is conserved to one part in a million over the "
                 "longest runs, which extend to several million periods of the fundamental mode."),
        ("para", "To measure the approach to equilibrium we follow the spectral entropy of the mode "
                 "energies. This quantity is close to zero when the energy sits in a single mode and reaches "
                 "its maximum when the energy is shared evenly, as in the classical picture of Schrödinger."),
    ],
    [
        ("heading", "3. Results and discussion"),
        ("para", "For small coupling the entropy remains nearly constant for a long time and then rises "
                 "rapidly. The waiting time grows as an inverse power of the energy density, with an "
                 "exponent γ that agrees with simple resonance arguments within our numerical accuracy."),
        ("para", "These findings support the view that the chain does relax, but on time scales that can "
                 "exceed any practical simulation. We thank the computing staff of our department for "
                 "their patient help and the referee for several useful remarks on the first draft."),
    ],
]

LIGS = {"fi": "ﬁ", "fl": "ﬂ"}
STD_NAMES = {"ﬁ": ("fi", 0x0C), "ﬂ": ("fl", 0x0D), "é": ("eacute", 0xE9),
             "ö": ("odieresis", 0xF6), "α": ("alpha", 0x0B), "β": ("beta", 0x0C), "γ": ("gamma", 0x0D)}
PUNCT_NAMES = {",": "comma", ".": "period", "-": "hyphen", ":": "colon", ";": "semicolon",
               "(": "parenleft", ")": "parenright", "'": "quoteright"}
DIGITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"]


def std_name(ch):
    if ch in STD_NAMES:
        return STD_NAMES[ch]
    if ch.isascii() and ch.isalpha():
        return ch, ord(ch)
    if ch.isdigit():
        return DIGITS[int(ch)], ord(ch)
    return PUNCT_NAMES[ch], ord(ch)


class BitmapFont:
    def __init__(self, ttf, size_pt, opaque, key):
        self.px = size_pt * PT  # em in device pixels
        self.font = ImageFont.truetype(FONTDIR + ttf, round(self.px))
        self.opaque = opaque
        self.key = key
        self.codes = {}  # char -> (code, name)
        self.procs = {}

    def code(self, ch):
        if ch not in self.codes:
            if self.opaque:
                n = len(self.codes) + 1
                self.codes[ch] = (n, f"a{n}")
            else:
                name, c = std_name(ch)
                self.codes[ch] = (c, name)
        return self.codes[ch][0]

    def adv(self, ch):
        return round(self.font.getlength(ch))  # PK fonts have integer pixel escapements

    def charproc(self, ch):
        x0, y0, x1, y1 = self.font.getbbox(ch)
        asc, _ = self.font.getmetrics()
        w, h = max(1, x1 - x0), max(1, y1 - y0)
        img = Image.new("L", (w, h), 255)
        ImageDraw.Draw(img).text((-x0, -y0), ch, font=self.font, fill=0)
        bits = img.point(lambda v: 0 if v < 128 else 255, "1")  # 0 = ink (paints with Decode [0 1])
        data = bits.tobytes()
        llx, lly, urx, ury = x0, asc - y1, x0 + w, asc - y0
        head = (f"{self.adv(ch)} 0 {llx} {lly} {urx} {ury} d1\n"
                f"q {w} 0 0 {h} {llx} {lly} cm\nBI /IM true /W {w} /H {h} /BPC 1 /D [0 1] ID ").encode()
        return head + data + b"\nEI Q\n"

    def build(self, pdf, flip):
        codes = sorted(self.codes.values())
        first, last = codes[0][0], codes[-1][0]
        widths = [0] * (last - first + 1)
        diffs = []
        procs = pikepdf.Dictionary()
        bbox = [0, 0, 0, 0]
        for ch, (c, name) in sorted(self.codes.items(), key=lambda kv: kv[1][0]):
            widths[c - first] = self.adv(ch)
            diffs += [c, pikepdf.Name("/" + name)]
            procs[pikepdf.Name("/" + name)] = pdf.make_stream(self.charproc(ch))
            gx0, gy0, gx1, gy1 = self.font.getbbox(ch)
            asc, _ = self.font.getmetrics()
            bbox = [min(bbox[0], gx0), min(bbox[1], asc - gy1), max(bbox[2], gx1), max(bbox[3], asc - gy0)]
        s = 1.0 if flip else 1.0 / self.px
        return pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type3,
            FontBBox=bbox, FontMatrix=[s, 0, 0, -s if flip else s, 0, 0],
            CharProcs=procs, FirstChar=first, LastChar=last, Widths=widths,
            Encoding=pikepdf.Dictionary(Type=pikepdf.Name.Encoding, Differences=diffs),
            Resources=pikepdf.Dictionary(),
        ))


def ligate(word):
    for k, v in LIGS.items():
        word = word.replace(k, v)
    return word


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["std", "flip", "opaque"], default="flip")
    ap.add_argument("out")
    a = ap.parse_args()
    flip = a.variant in ("flip", "opaque")
    opaque = a.variant == "opaque"
    rm = BitmapFont("Times New Roman.ttf", 10, opaque, "T3_0")
    bf = BitmapFont("Times New Roman Bold.ttf", 12, opaque, "T3_1")
    big = BitmapFont("Times New Roman Bold.ttf", 16, opaque, "T3_2")
    mi = BitmapFont("Times New Roman Italic.ttf", 10, opaque, "T3_3")
    W, H = 612, 792
    margin, lead = 72 * PT, 12 * PT  # device pixels
    textw = (W - 144) * PT

    def runs(word, base):
        out = []
        for ch in word:
            f = mi if ch in "αβγ" else base
            if out and out[-1][0] is f:
                out[-1][1].append(ch)
            else:
                out.append([f, [ch]])
        return out

    def word_w(word, base):
        return sum(f.adv(c) for f, cs in runs(word, base) for c in cs)

    pdf = pikepdf.new()
    truth = []
    for blocks in PAGES:
        ops = []  # (x_px, ybase_px_from_top, word-runs list)
        y = margin
        tblocks = []
        for kind, text in blocks:
            base = {"title": big, "heading": bf}.get(kind, rm)
            size = {"title": 16, "heading": 12}.get(kind, 10)
            y += (8 if kind in ("heading", "title") else 2) * PT
            words = [ligate(w) for w in text.split()]
            space = round(base.px * 0.25)
            lines, cur, cw = [], [], 0
            for w in words:
                ww = word_w(w, base)
                if cur and cw + space + ww > textw:
                    lines.append((cur, cw)); cur, cw = [], 0
                cw += (space if cur else 0) + ww
                cur.append(w)
            lines.append((cur, cw))
            for i, (lw, cw) in enumerate(lines):
                y += size * 1.2 * PT
                x = margin + (textw - cw) / 2 if kind in ("title", "center") else margin
                if kind == "para" and i == 0:
                    x += 15 * PT
                ops.append((x, y, lw, base, space))
            tblocks.append({"type": "heading" if kind in ("title", "heading") else "paragraph",
                            "text": text})
        truth.append(json.dumps({"blocks": tblocks, "footnotes": [], "figures": [],
                                 "decorative_cover": False}, ensure_ascii=False))
        # emit content
        if flip:
            body = ["q 0.24 0 0 -0.24 0 792 cm", "BT"]
        else:
            body = ["BT"]
        cur_font = None
        for x, yb, lw, base, space in ops:
            pieces = []  # list of (font, bytes, kern_before)
            for wi, w in enumerate(lw):
                for ri, (f, cs) in enumerate(runs(w, base)):
                    kern = space if (wi and ri == 0) else 0
                    pieces.append((f, bytes(f.code(c) for c in cs), kern))
            if flip:
                tm = f"1 0 0 1 {x:.2f} {yb:.2f} Tm"
            else:
                tm = f"1 0 0 1 {x / PT:.3f} {(H - yb / PT):.3f} Tm"
            body.append(tm)
            # group consecutive pieces with same font into TJ arrays
            i = 0
            while i < len(pieces):
                f = pieces[i][0]
                fs = 1 if flip else 10 if f in (rm, mi) else (12 if f is bf else 16)
                if f is not cur_font:
                    body.append(f"/{f.key} {fs} Tf")
                    cur_font = f
                arr = []
                while i < len(pieces) and pieces[i][0] is f:
                    _, b, kern = pieces[i]
                    if kern:
                        # TJ units: thousandths of text space (x font size); text unit = 1 px (flip) or em/px
                        k = kern * 1000 if flip else kern / f.px * 1000
                        arr.append(f"{-k:.0f}")
                    arr.append("<" + b.hex() + ">")
                    i += 1
                body.append("[" + " ".join(arr) + "] TJ")
                if i < len(pieces):
                    # next font run in same line: continue at current point (Tm unchanged; text advances)
                    pass
        body.append("ET")
        if flip:
            body.append("Q")
        ops_bytes = "\n".join(body).encode()
        page = pikepdf.Page(pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, W, H]))
        pdf.pages.append(page)
        pdf.pages[-1].obj.Contents = pdf.make_stream(ops_bytes)
        pdf._pending = getattr(pdf, "_pending", []) + [pdf.pages[-1]]
    fonts = pikepdf.Dictionary()
    for f in (rm, bf, big, mi):
        if f.codes:
            fonts[pikepdf.Name("/" + f.key)] = f.build(pdf, flip)
    for p in pdf.pages:
        p.obj.Resources = pikepdf.Dictionary(Font=fonts, ProcSet=[pikepdf.Name.PDF, pikepdf.Name.Text,
                                                                     pikepdf.Name.ImageB])
    pdf.docinfo["/Creator"] = "dvips(k) 5.86 Copyright 1999 Radical Eye Software"
    pdf.docinfo["/Producer"] = "GPL Ghostscript 7.07"
    pdf.docinfo["/Title"] = "oscchain.dvi"
    out = Path(a.out)
    pdf.save(out.with_suffix(".pdf"))
    out.with_suffix(".truth.json").write_text(json.dumps(truth, ensure_ascii=False), "utf-8")
    print(out.with_suffix(".pdf"))


if __name__ == "__main__":
    main()
