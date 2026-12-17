"""Generate an English LaTeX (OT1, pdfTeX) history-of-mathematics paper full of
Czech, Hungarian, German and Polish names, the way pdfTeX writes it with
`\\usepackage{charter}` and no `fontenc` (OT1) and no `cmap` package:

* every accented letter is TeX's \\accent primitive: a separate *spacing*
  accent glyph (caron 0x14, acute 0x13, ring 0x17, double acute/hungarumlaut
  0x7D, dieresis 0x7F, grave 0x12) followed by the base letter, inside the
  same TJ array, kerned back over it (`(Dvo) -110 (\\024) 390 (r) -85 (\\023)
  415 (ak)`), with the dotless i under accents (\\'\\i);
* over x-height letters the accent is not raised, so the whole line stays one
  text object on one baseline (PDFium's simple-text fast path accepts it);
* over capitals/ascenders (Č, Š, Ö, ď) pdfTeX raises the accent with a
  separate Td move;
* word spaces are TJ kerns (no space glyphs), no /ToUnicode.

Usage: make_pdf.py OUT.pdf [--variant lower|mixed]   (corpus file: tex_names_lower.pdf = lower)
  lower: capitals with accents only in the references (body pages: lowercase
         accents on the baseline only)
  mixed: capital accents in the body text too (Čech, Čapek, Ödön, Šarkovskii)
"""
import sys
import unicodedata
from pathlib import Path

import pikepdf

FONTDIR = Path("/usr/share/fonts/X11/Type1")
FONTS = {"R": "c0648bt_", "B": "c0632bt_", "I": "c0649bt_"}
NAMES = {"R": "QJXRVA+CharterBT-Roman", "B": "QJXRVB+CharterBT-Bold", "I": "QJXRVC+CharterBT-Italic"}

# OT1 slots as used by LaTeX's OT1 encoding
OT1 = {0x0B: "ff", 0x0C: "fi", 0x0D: "fl", 0x10: "dotlessi", 0x11: "dotlessj", 0x12: "grave", 0x13: "acute",
       0x14: "caron", 0x15: "breve", 0x16: "macron", 0x17: "ring", 0x19: "germandbls", 0x1C: "oslash",
       0x22: "quotedblright", 0x5C: "quotedblleft", 0x7B: "endash", 0x7C: "emdash", 0x7D: "hungarumlaut",
       0x7E: "tilde", 0x7F: "dieresis", 0x27: "quoteright", 0x60: "quoteleft", 0x5E: "circumflex"}
STD = {33: "exclam", 35: "numbersign", 37: "percent", 38: "ampersand",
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
              "‘": "quoteleft", "ı": "dotlessi", "ß": "germandbls", "ø": "oslash"}
for code, name in STD.items():
    CHAR2GLYPH[chr(code)] = name
MARKS = {"\u0301": "acute", "\u030c": "caron", "\u030a": "ring", "\u0300": "grave", "\u0302": "circumflex",
         "\u030b": "hungarumlaut", "\u0308": "dieresis"}
LIGS = ("ffi", "ffl", "ff", "fi", "fl")


def read_afm(stem):
    metrics, xheight, kerns = {}, None, {}
    for line in (FONTDIR / f"{stem}.afm").read_text(errors="replace").splitlines():
        if line.startswith("XHeight"):
            xheight = float(line.split()[1])
        if line.startswith("C "):
            parts = dict(p.strip().split(" ", 1) for p in line.split(";") if p.strip())
            b = [float(v) for v in parts["B"].split()]
            metrics[parts["N"].strip()] = (float(parts["WX"]), b)
        if line.startswith("KPX "):
            _, a, b, v = line.split()
            kerns[(a, b)] = float(v)
    return metrics, xheight, kerns


AFM = {k: read_afm(v) for k, v in FONTS.items()}
for style in AFM:  # Charter has no ff ligature: build it as f+f widths
    m = AFM[style][0]
    if "ff" not in m:
        m["ff"] = (2 * m["f"][0], m["f"][1])


def read_pfb(stem):
    data = (FONTDIR / f"{stem}.pfb").read_bytes()
    segs, i = [], 0
    while i < len(data) and data[i] == 0x80 and data[i + 1] in (1, 2):
        n = int.from_bytes(data[i + 2:i + 6], "little")
        segs.append(data[i + 6:i + 6 + n])
        i += 6 + n
    return segs[0], b"".join(segs[1:-1]) if len(segs) > 3 else segs[1], segs[-1]


def glyphs(text):
    """-> list of (glyph, [accents])."""
    out = []
    text = unicodedata.normalize("NFD", text)
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in MARKS:
            out[-1][1].append(MARKS[ch])
            i += 1
            continue
        lig = next((l for l in ("fi", "fl") if text.startswith(l, i)
                    and (i + len(l) >= len(text) or text[i + len(l)] not in MARKS)), None)
        if lig:
            out.append((lig, []))
            i += len(lig)
            continue
        out.append((CHAR2GLYPH[ch], []))
        i += 1
    return [("dotlessi" if g == "i" and acc else g, acc) for g, acc in out]


def width(word, style, size):
    m = AFM[style][0]
    return sum(m[g][0] for g, _ in glyphs(word)) * size / 1000


def esc(code):
    b = bytes([code])
    if b in (b"(", b")", b"\\") or code < 32 or code > 126:
        return f"\\{code:03o}"
    return b.decode("latin-1")


class Line:
    """One printed line as pdfTeX writes it: TJ arrays with kerns."""

    def __init__(self, x, y, style, size):
        self.x, self.y, self.style, self.size = x, y, style, size
        self.ops = []

    def build(self, words, gap):
        metrics, xh, _ = AFM[self.style]
        size = self.size
        items = []  # pending TJ elements: str (codes) or number (kern)
        start_x = self.x
        cx = self.x

        def flush():
            nonlocal items
            if items:
                parts = []
                for it in items:
                    if isinstance(it, str):
                        parts.append("(" + it + ")")
                    else:
                        parts.append(f"{it:.0f}" if abs(it - round(it)) < .01 else f"{it:.2f}")
                self.ops.append(f"/F{self.style} {size:g} Tf 1 0 0 1 {start_x:.3f} {self.y:.3f} Tm [{''.join(parts) if False else ' '.join(parts)}] TJ")
            items = []

        def emit(code):
            if items and isinstance(items[-1], str):
                items[-1] += esc(code)
            else:
                items.append(esc(code))

        for wn, word in enumerate(words):
            if wn:
                if items:
                    items.append(-gap * 1000 / size)
                cx += gap
            for g, accents in glyphs(word):
                wg, bb = metrics[g]
                if accents:
                    h = max(bb[3], xh)
                    raise_ = h - xh
                    for acc in accents:
                        wa = metrics[acc][0]
                        a = (wg - wa) / 2
                        if raise_ > 25:  # overshoot of round letters is not a raise (TFM heights)
                            # pdfTeX: the raised accent box is a separate move
                            flush()
                            ax = cx + a * size / 1000
                            self.ops.append(f"/F{self.style} {size:g} Tf 1 0 0 1 {ax:.3f} {self.y + raise_ * size / 1000:.3f} Tm "
                                            f"({esc(GLYPH2CODE[acc])}) Tj")
                            start_x = cx
                        else:
                            if not items:
                                start_x = cx
                            if a:
                                items.append(-a)
                            emit(GLYPH2CODE[acc])
                            items.append(a + wa)
                if not items:
                    start_x = cx
                emit(GLYPH2CODE[g])
                cx += wg * size / 1000
        flush()
        return self.ops


W, H = 595.276, 841.89
LEFT, TEXTW, TOP, BOTTOM = 133.77, 327.6, 735.0, 130.0


class Doc:
    def __init__(self):
        self.pages = [[]]
        self.y = TOP

    def need(self, dy):
        if self.y - dy < BOTTOM:
            self.pages.append([])
            self.y = TOP

    def para(self, text, style="R", size=10, lead=12.0, indent=15.0, justify=True, center=False, space_after=0.0,
             hang=0.0):
        words = text.split()
        lines, cur = [], []
        avail = TEXTW - indent
        for w in words:
            trial = cur + [w]
            if cur and sum(width(t, style, size) for t in trial) + .333 * size * (len(trial) - 1) > avail:
                lines.append(cur)
                cur, avail = [w], TEXTW - hang
            else:
                cur = trial
        lines.append(cur)
        for n, line in enumerate(lines):
            self.need(lead)
            self.y -= lead
            off = indent if n == 0 else hang
            x0 = LEFT + off
            ws = [width(w, style, size) for w in line]
            room = (TEXTW - off) - sum(ws)
            if center:
                gap = .333 * size
                x0 = LEFT + (TEXTW - sum(ws) - gap * (len(line) - 1)) / 2
            elif justify and n < len(lines) - 1 and len(line) > 1:
                gap = room / (len(line) - 1)
            else:
                gap = .333 * size
            self.pages[-1] += Line(x0, self.y, style, size).build(line, gap)
        self.y -= space_after

    def heading(self, text, size=12):
        self.need(40)
        self.y -= 12
        self.para(text, "B", size, lead=size * 1.25, indent=0, justify=False, space_after=4)


TITLE = "Central European Roots of Extremal Combinatorics, 1926–1970"
AUTHORS = "Margaret A. Holloway and Thomas J. Reed"
AFFIL = ["Department of Mathematics, University of Leeds, Leeds LS2 9JT, United Kingdom"]
ABSTRACT = ("Abstract. We trace how a small group of mathematicians in Budapest, Prague, Brno and Vienna "
            "shaped extremal graph theory before it became a field of its own. Starting from the minimum "
            "spanning tree problem solved by Borůvka in 1926 and rediscovered by Jarník in 1930, we follow "
            "the ideas through the work of Kőnig, Turán and Erdős to the regularity lemma of Szemerédi, "
            "and we argue that the correspondence between Erdős and Rényi shaped the probabilistic method "
            "more than their published papers suggest.")
BODY_LOWER = [
    ("1 Introduction", [
        "Few branches of mathematics owe as much to a single region as extremal combinatorics owes to the "
        "old Austro-Hungarian lands. Dénes Kőnig taught the first course on graph theory in Budapest, Paul "
        "Erdős and Pál Turán met as students there, and in Brno the engineer turned mathematician Otakar "
        "Borůvka solved a problem about electrical networks that later became the minimum spanning tree "
        "problem. Vojtěch Jarník in Prague found a second algorithm for the same problem only four years later.",
        "Our aim is not to retell the familiar anecdotes about Erdős. We rely instead on letters kept in "
        "Budapest and Prague, on lecture notes of Kőnig, and on the reports that Jarník wrote for the "
        "Royal Bohemian Society of Sciences. These sources show a lively exchange of problems across the "
        "borders long before the conferences of the sixties made such exchanges routine.",
    ]),
    ("2 Spanning trees in Brno and Prague", [
        "In 1926 Borůvka was asked by a friend at the West Moravian power company how to connect a set of "
        "villages to the grid at the lowest possible cost. His paper, written in Czech with a German "
        "summary, gave the first algorithm for what we now call the minimum spanning tree. Jarník read it "
        "and in a letter to Borůvka proposed a simpler method that grows a single tree from one vertex.",
        "The method of Jarník was rediscovered by Prim in 1957 and by Dijkstra in 1959, and for decades "
        "it carried their names only. The Czech papers were known in Brno and Prague, but the German "
        "summaries were short and the journals were rarely read abroad. Graham and Hell were the first to "
        "give Borůvka and Jarník proper credit in English.",
    ]),
    ("3 Kőnig, Turán and the forbidden subgraph problem", [
        "The theorem of Kőnig on matchings in bipartite graphs appeared in 1931, together with a similar "
        "result of Egerváry. Turán, then a young teacher without a permanent post, used the same language "
        "of graphs when he asked how many edges a graph may have without containing a complete subgraph "
        "of a given size. He found the answer in 1941 while serving in a labour camp.",
        "Erdős and Stone extended the theorem of Turán in 1946, and Erdős and Simonovits later showed how "
        "the chromatic number of the forbidden graph governs the answer. Gödel, who had left Vienna for "
        "Princeton by then, followed these developments only from a distance, but his correspondence with "
        "Erdős shows that he was aware of them.",
    ]),
    ("4 Random graphs and the probabilistic method", [
        "The famous papers of Erdős and Rényi on the evolution of random graphs appeared between 1959 and "
        "1961. In their letters, however, the two men had discussed random constructions since the early "
        "fifties, when Rényi was building the probability school at the Mathematical Institute of the "
        "Hungarian Academy. A letter from Rényi to Erdős written in 1953 already contains the threshold "
        "for connectivity, stated without proof.",
        "We also note the role of Pólya, whose problem book with Szegő trained a whole generation of "
        "Hungarian students in the art of counting. Both Erdős and Turán later said that they learned "
        "more from the problems of Pólya and Szegő than from any lecture course.",
    ]),
    ("5 Regularity and its aftermath", [
        "The regularity lemma of Szemerédi, published in 1975 as a tool for his theorem on arithmetic "
        "progressions, closes our story. It shows the same spirit as the work of Turán and Erdős: a hard "
        "question about all large structures answered by showing that every large structure looks "
        "random in a precise sense. Lovász and Simonovits later gave the lemma the form now used in "
        "computer science.",
        "The Prague school did not stand still either. Nešetřil and Rödl proved their partite lemma in "
        "the seventies, and the seminar of Jarník and Kössler continued to meet every week until the "
        "death of Jarník in 1970.",
    ]),
    ("6 Logic and set theory in Prague", [
        "Combinatorics in Prague grew next to logic. Petr Vopěnka founded his seminar on set theory in the "
        "early sixties, and his students included Petr Hájek and later Pavel Pudlák, who both wrote on "
        "the arithmetic of finite sets. The partition calculus of Erdős and Rado was studied there with "
        "great care, and Vopěnka himself proposed a principle about large cardinals that still bears his name.",
        "Hájek and Pudlák wrote the standard monograph on the metamathematics of first order arithmetic, "
        "in which the theorems of Gödel are proved in full detail. Their treatment of the finite Ramsey "
        "theorem shows how close the two subjects had become. Pudlák later turned to proof complexity, "
        "a field where combinatorial lower bounds decide questions of logic.",
        "The seminar also welcomed visitors. Erdős came to Prague several times, and the letters between "
        "Erdős and Vopěnka show how quickly problems travelled between the two cities. Dvořák, a student "
        "of Nešetřil in a later generation, recalled that every visit of Erdős left a list of open "
        "problems on the blackboard that nobody dared to erase for weeks.",
    ]),
    ("7 The Budapest school after the war", [
        "After the war the Budapest school became a centre of graph theory. Gallai, Hajnal and Sós "
        "continued the tradition of Kőnig and Turán, while Lovász and Szemerédi joined the group as "
        "students in the sixties. Turán organised a weekly seminar where problems were posed in the "
        "style of Pólya, and the solutions were often published in the journal of the Bolyai Society.",
        "The work of Rényi on probability and of Erdős on random structures met in this seminar. Many of "
        "the younger participants, including Bollobás and Füredi, later moved abroad and carried the "
        "style of the seminar to Cambridge, Urbana and Atlanta, where it still shapes the way the "
        "subject is taught today.",
        "It is worth recalling that Kőnig, Turán and Rényi all wrote textbooks that were translated into "
        "many languages. The book of Kőnig on finite and infinite graphs was the first monograph on the "
        "subject anywhere, and Turán dedicated his collected papers to the memory of Kőnig, who died in 1944.",
    ]),
]
BODY_MIXED_EXTRA = ("6 Topology and analysis", [
    "Eduard Čech, who taught both in Brno and in Prague, contributed little to combinatorics but much "
    "to the culture in which it grew. Čech organised the topological seminar where Borůvka first "
    "presented his work on trees, and the Stone–Čech compactification still carries his name. The "
    "writer Karel Čapek, who coined the word robot, was a frequent guest at that seminar.",
    "In Budapest, Ödön Fekete and György Pólya worked on polynomials and analytic functions, and "
    "Šarkovskii’s theorem from Kiev reached the Hungarian school through a lecture of Ákos Császár.",
])
REFS = [
    "O. Borůvka, O jistém problému minimálním, Práce Moravské přírodovědecké společnosti 3 (1926), 37–58.",
    "V. Jarník, O jistém problému minimálním, Práce Moravské přírodovědecké společnosti 6 (1930), 57–63.",
    "D. Kőnig, Gráfok és mátrixok, Matematikai és Fizikai Lapok 38 (1931), 116–119.",
    "P. Turán, Egy gráfelméleti szélsőértékfeladatról, Matematikai és Fizikai Lapok 48 (1941), 436–452.",
    "P. Erdős and A. Rényi, On the evolution of random graphs, Publ. Math. Inst. Hung. Acad. Sci. 5 (1960), 17–61.",
    "E. Szemerédi, Regular partitions of graphs, Problèmes combinatoires et théorie des graphes, Orsay 1976, 399–401.",
    "K. Gödel, Über formal unentscheidbare Sätze der Principia Mathematica, Monatshefte für Mathematik und Physik 38 (1931), 173–198.",
    "J. Nešetřil and V. Rödl, Partitions of finite relational and set systems, J. Combin. Theory Ser. A 22 (1977), 289–312.",
]


def build(out, variant="lower"):
    d = Doc()
    d.y -= 10
    d.para(TITLE, "B", 17, lead=21, indent=0, center=True, space_after=10)
    d.para(AUTHORS, "R", 12, lead=15, indent=0, center=True, space_after=4)
    for a in AFFIL:
        d.para(a, "I", 9, lead=11, indent=0, center=True)
    d.y -= 14
    d.para(ABSTRACT, "R", 9, lead=11, indent=0, space_after=6)
    body = list(BODY_LOWER)
    if variant == "mixed":
        body.insert(4, BODY_MIXED_EXTRA)
    for head, paras in body:
        d.heading(head)
        for n, p in enumerate(paras):
            d.para(p, indent=0 if n == 0 else 15)
    d.heading("References")
    for n, r in enumerate(REFS, 1):
        # thebibliography: "[n]" label, hanging indent
        d.para(f"[{n}] {r}", "R", 9, lead=11, indent=0, justify=True, space_after=2, hang=14)

    pdf = pikepdf.new()
    pdf.docinfo["/Producer"] = "pdfTeX-1.40.25"
    pdf.docinfo["/Creator"] = "LaTeX with hyperref"
    pdf.docinfo["/Title"] = TITLE.replace("–", "-")
    pdf.docinfo["/PTEX.Fullbanner"] = "This is pdfTeX, Version 3.141592653-2.6-1.40.25 (TeX Live 2023) kpathsea version 6.3.5"
    fonts = {}
    for style, stem in FONTS.items():
        a, b, c = read_pfb(stem)
        ff = pikepdf.Stream(pdf, a + b + c)
        ff["/Length1"], ff["/Length2"], ff["/Length3"] = len(a), len(b), len(c)
        metrics, xh, _ = AFM[style]
        desc = pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name("/" + NAMES[style]),
                                  Flags=4 + (64 if style == "I" else 0), FontBBox=[-162, -237, 1194, 963],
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
    for n, ops in enumerate(d.pages, 1):
        folio = Line(W / 2 - 2.5, 95, "R", 10).build([str(n)], 0)
        content = ("BT\n" + "\n".join(ops + folio) + "\nET\n").encode("latin-1")
        pg = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, W, H],
                                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(fonts)),
                                Contents=pdf.make_stream(content))
        pdf.pages.append(pikepdf.Page(pg))
    pdf.save(out, compress_streams=True)


if __name__ == "__main__":
    variant = sys.argv[sys.argv.index("--variant") + 1] if "--variant" in sys.argv else "lower"
    build(sys.argv[1], variant)
