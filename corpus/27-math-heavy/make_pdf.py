"""Generate the 27-math-heavy corpus PDF (Word/LaTeX-style statistics chapter).

Usage: toolsvenv/bin/python make_pdf.py OUT_DIR [a|b]
  a: footnotes at the page foot (superscript markers 1-3) on the same pages
     as inline exponents (x^2, sigma^2, ...): the exponent "2" shares its
     label with footnote 2.
  b: same chapter without footnotes (plain exponents, subscripts, display
     equations only).
Writes math-<v>.pdf and truth-<v>.json.

Typesetting mimics a real math document: body 11 pt Liberation Serif,
variables in italic, Greek and operators in DejaVu Serif, superscripts and
subscripts as separate 7.5 pt runs raised/lowered with text rise, display
equations centred with stacked fractions (filled hairline fraction bars, as
pdfTeX/Word draw them), big operators with limits above/below and equation
numbers "(3.n)" flush right.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

LIB = "/usr/share/fonts/truetype/liberation/"
DJV = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("Rm", LIB + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("It", LIB + "LiberationSerif-Italic.ttf"))
pdfmetrics.registerFont(TTFont("Bf", LIB + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Sym", DJV + "DejaVuSerif.ttf"))

W, H = letter
LM, RM, TOP, BOTTOM = 72, 72, 72, 72
BODY, SMALL, LEAD = 11.0, 7.5, 14.0
FN_SIZE, FN_LEAD = 8.5, 10.5

# ---------------------------------------------------------------- inline markup
# words separated by spaces; inside a word: ^{..} superscript, _{..} subscript,
# $..$ toggles italic (variables), Greek/operators automatically use Sym.
GREEK_SYM = set("μσπθλΦΣ∫∑√∞≤≥≈−⋯…→·∂αβγδεζηκνξρτφχψωΓΔΘΛΞΠΥΨΩ")


def runs_of(word: str, italic=False):
    """Split one marked-up word into (text, font, size, rise) runs."""
    runs, i, buf = [], 0, ""
    state = {"it": italic}

    def flush(text, size=BODY, rise=0.0):
        for ch in text:
            font = "Sym" if ch in GREEK_SYM else ("It" if state["it"] else "Rm")
            if runs and runs[-1][1] == font and runs[-1][2] == size and runs[-1][3] == rise:
                runs[-1] = (runs[-1][0] + ch, font, size, rise)
            else:
                runs.append((ch, font, size, rise))

    while i < len(word):
        c = word[i]
        if c == "$":
            flush(buf); buf = ""
            state["it"] = not state["it"]
            i += 1
        elif c in "^_" and word[i + 1:i + 2] == "{":
            flush(buf); buf = ""
            j = word.index("}", i)
            flush(word[i + 2:j], SMALL, 4.2 if c == "^" else -2.4)
            i = j + 1
        else:
            buf += c
            i += 1
    flush(buf)
    return runs, state["it"]


def plain(word: str) -> str:
    return re.sub(r"[$]", "", re.sub(r"[\^_]\{([^}]*)\}", r"\1", word))


def unicode_math(word: str) -> str:
    """Reader's form: superscripts as Unicode superscripts where possible."""
    sup = str.maketrans("0123456789+−-n()", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁻ⁿ⁽⁾")
    word = re.sub(r"\^\{([^}]*)\}", lambda m: m[1].translate(sup), word)
    word = re.sub(r"_\{([^}]*)\}", r"\1", word)
    return word.replace("$", "")


def width(runs):
    return sum(pdfmetrics.stringWidth(t, f, s) for t, f, s, _ in runs)


def draw_runs(c, x, y, runs):
    for text, font, size, rise in runs:
        t = c.beginText(x, y + rise)
        t.setFont(font, size)
        t.textOut(text)
        c.drawText(t)
        x += pdfmetrics.stringWidth(text, font, size)
    return x


# ---------------------------------------------------------------- display boxes
class Box:
    def __init__(self, w, up, down, draw):
        self.w, self.up, self.down, self.draw = w, up, down, draw


def T(text, font="It", size=BODY, rise=0.0):
    runs = []
    for ch in text:
        f = "Sym" if ch in GREEK_SYM else font
        if runs and runs[-1][1] == f:
            runs[-1] = (runs[-1][0] + ch, f, size, rise)
        else:
            runs.append((ch, f, size, rise))
    w = width(runs)
    return Box(w, size * .75 + max(rise, 0), size * .25 + max(-rise, 0),
               lambda c, x, y: draw_runs(c, x, y, runs))


def R(text):
    return T(text, "Rm")


def SUP(text, font="It"):
    return T(text, font, SMALL, 4.6)


def SUB(text, font="It"):
    return T(text, font, SMALL, -2.6)


def row(*boxes):
    w = sum(b.w for b in boxes)

    def draw(c, x, y):
        for b in boxes:
            b.draw(c, x, y)
            x += b.w
    return Box(w, max(b.up for b in boxes), max(b.down for b in boxes), draw)


def sp(w=3.0):
    return Box(w, 0, 0, lambda c, x, y: None)


def frac(num, den, size=BODY):
    w = max(num.w, den.w) + 4
    axis = 3.0

    def draw(c, x, y):
        num.draw(c, x + (w - num.w) / 2, y + axis + 2.5 + num.down)
        den.draw(c, x + (w - den.w) / 2, y + axis - 2.5 - den.up)
        c.rect(x + 1, y + axis - .2, w - 2, .4, stroke=0, fill=1)
    return Box(w, axis + 2.5 + num.down + num.up, -(axis - 2.5 - den.up) + den.down, draw)


def bigop(sym, lower=None, upper=None, size=17.0):
    s = T(sym, "Rm" if sym.isalpha() else "Sym", size, 0.0 if sym.isalpha() else -3.0)
    lw = lower.w if lower else 0
    uw = upper.w if upper else 0
    w = max(s.w, lw, uw) + 2

    def draw(c, x, y):
        s.draw(c, x + (w - s.w) / 2, y)
        if lower:
            lower.draw(c, x + (w - lower.w) / 2, y - 14)
        if upper:
            upper.draw(c, x + (w - upper.w) / 2, y + 13.5)
    return Box(w, 13.5 + 7 if upper else s.up, 14 + 2 if lower else s.down, draw)


def sqrt(inner):
    rad = T("√", "Sym", BODY)
    w = rad.w + inner.w + 1

    def draw(c, x, y):
        rad.draw(c, x, y)
        inner.draw(c, x + rad.w + .5, y)
        top = y + inner.up + 1.2
        c.rect(x + rad.w - .3, top, inner.w + 1.3, .45, stroke=0, fill=1)
    return Box(w, inner.up + 2, inner.down, draw)


def small(text, font="It"):
    return T(text, font, SMALL)


# ------------------------------------------------------------------ the chapter
EQS = {
    "3.1": row(T("f"), R("("), T("x"), R(")"), sp(), R("="), sp(),
               frac(R("1"), row(T("σ"), sqrt(row(R("2"), T("π"))))), sp(2), T("e"),
               SUP("−(x−μ)"), SUP("2", "Rm"), SUP("/(2σ"), SUP("2", "Rm"), SUP(")"), R(","),
               sp(14), R("−∞ < "), T("x"), R(" < ∞.")),
    "3.2": row(bigop("∫", small("−∞", "Rm"), small("∞", "Rm")), sp(2), T("e"), SUP("−z"), SUP("2", "Rm"),
               SUP("/2", "Rm"), sp(2), T("dz"), sp(), R("="), sp(), sqrt(row(R("2"), T("π"))), R(".")),
    "3.3": row(T("E"), R("["), T("X"), R("]"), sp(), R("="), sp(),
               bigop("∫", small("−∞", "Rm"), small("∞", "Rm")), sp(2), T("x f"), R("("), T("x"), R(")"),
               sp(2), T("dx"), sp(), R("="), sp(), T("μ"), R(".")),
    "3.4": row(T("E"), R("["), T("S"), SUB("n"), R("]"), sp(), R("="), sp(),
               bigop("∑", row(small("i"), small("=1", "Rm")), small("n")), sp(2), T("μ"), SUB("i"), R(","),
               sp(18), R("Var("), T("S"), SUB("n"), R(")"), sp(), R("="), sp(),
               bigop("∑", row(small("i"), small("=1", "Rm")), small("n")), sp(2), T("σ"), SUP("2", "Rm"),
               T("", "It"), SUB("i"), R(".")),
    "3.5": row(bigop("lim", row(small("n"), small("→∞", "Rm")), None, BODY), sp(3), T("P"), R("("),
               frac(row(T("S"), SUB("n"), R(" − "), T("nμ")), row(T("σ"), sqrt(T("n")))),
               sp(), R("≤"), sp(), T("z"), R(")"), sp(), R("="), sp(), R("Φ("), T("z"), R(").")),
}
# reader-visible tokens each display equation must keep (symbols, not layout)
EQ_TOKENS = {
    "3.1": ["σ", "π", "μ", "∞", "e"],
    "3.2": ["∫", "∞", "π", "dz"],
    "3.3": ["∫", "μ", "dx"],
    "3.4": ["∑", "μ", "σ", "Var"],
    "3.5": ["lim", "Φ", "σ", "≤"],
}

CHAPTER = [
    ("h1", "3   Continuous Random Variables"),
    ("h2", "3.1   The Normal Distribution"),
    ("p", "A random variable $X$ is said to be normally distributed with mean μ and variance σ^{2} if its "
          "probability density function is given by"),
    ("eq", "3.1"),
    ("p", "The constant in front of the exponential ensures that the total area under the curve equals one. "
          "To verify this, substitute $z$ = ($x$ − μ)/σ and note that $dx$ = σ $dz,$ which reduces the problem "
          "to evaluating the Gaussian integral[fn1]"),
    ("eq", "3.2"),
    ("p", "Squaring the integral and changing to polar coordinates, where $x$^{2} + $y$^{2} = $r$^{2} and "
          "$dx$ $dy$ = $r$ $dr$ $dθ,$ gives a quantity that can be integrated directly in closed form.[fn2]"),
    ("p", "The expected value of $X$ follows from (3.1) by direct integration, because the integrand "
          "$x$ $f$($x$) is symmetric about the mean:"),
    ("eq", "3.3"),
    ("p", "Similarly, the variance is Var($X$) = $E$[$X$^{2}] − ($E$[$X$])^{2} = σ^{2}, so the parameters μ and σ "
          "completely describe the distribution. When μ = 0 and σ = 1 we obtain the standard normal "
          "distribution, whose cumulative distribution function is usually denoted by Φ."),
    ("h2", "3.2   Sums of Independent Variables"),
    ("p", "Let $X$_{1}, $X$_{2}, …, $X$_{n} be independent random variables with means μ_{i} and variances "
          "σ_{i}^{2}. Then the sum $S$_{n} = $X$_{1} + · · · + $X$_{n} has mean and variance"),
    ("eq", "3.4"),
    ("p", "The central limit theorem states that, under mild conditions on the third moment $E$[|$X$|^{3}], "
          "the standardized sum converges in distribution to the standard normal law as $n$ → ∞:[fn3]"),
    ("eq", "3.5"),
    ("p", "In practice, the approximation in (3.5) is already accurate for $n$ ≥ 30 unless the summands are "
          "strongly skewed. For example, if each $X$_{i} is uniform on [0, 1], then μ = 1/2 and σ^{2} = 1/12, "
          "and twelve such variables give a sum whose variance is exactly 1."),
    ("p", "Example 3.1. A machine fills bags whose weights have mean 500 g and standard deviation 4 g. "
          "The probability that the total weight of 25 bags exceeds 12 520 g is approximately "
          "1 − Φ(1) ≈ 0.159, since the standard deviation of the total is 4√25 = 20 g."),
]
FOOTNOTES = {
    "1": "The result is often attributed to Laplace, although Abraham de Moivre used it earlier in his work "
         "on the binomial distribution.",
    "2": "The polar substitution works only because the integrand is radially symmetric; the same trick "
         "fails for $e$^{−x3}.",
    "3": "A finite third moment is sufficient but not necessary; the Lindeberg condition is the sharp "
         "requirement.",
}


def layout_para(text, maxw):
    """Greedy line breaking of marked-up words; returns list of run lists."""
    lines, cur, curw, italic = [], [], 0.0, False
    space = pdfmetrics.stringWidth(" ", "Rm", BODY)
    for word in text.split(" "):
        runs, italic = runs_of(word, italic)
        w = width(runs)
        if cur and curw + space + w > maxw:
            lines.append(cur)
            cur, curw = [], 0.0
        if cur:
            cur.append((" ", "Rm", BODY, 0.0))
            curw += space
        cur.extend(runs)
        curw += w
    if cur:
        lines.append(cur)
    return lines


def build(out: Path, variant: str):
    footnotes = variant == "a"
    pdf = out / f"math-{variant}.pdf"
    c = canvas.Canvas(str(pdf), pagesize=letter)
    c.setTitle("Lecture Notes in Probability - Chapter 3")
    c.setAuthor("Department of Statistics")
    c.setCreator("Microsoft® Word for Microsoft 365")
    c.setProducer("Microsoft® Word for Microsoft 365")
    textw = W - LM - RM
    state = {"y": H - TOP, "page": 1, "notes": []}

    def foot_height(notes):
        lines = sum(len(layout_para("^{0} " + FOOTNOTES[n], textw)) for n in notes)
        return lines * FN_LEAD + 12 if notes else 0

    def finish_page():
        if state["notes"]:
            y = BOTTOM + foot_height(state["notes"]) - 8
            c.rect(LM, y + 2, textw / 3, .4, stroke=0, fill=1)
            y -= FN_LEAD
            for n in state["notes"]:
                for k, line in enumerate(layout_para(FOOTNOTES[n], textw - 8)):
                    if k == 0:
                        draw_runs(c, LM, y, [(n, "Rm", 5.5, 3.2)])
                    draw_runs(c, LM + 6, y, [(t, f, FN_SIZE if s == BODY else 5.5, r * .7) for t, f, s, r in line])
                    y -= FN_LEAD
        c.setFont("Rm", 9)
        c.drawCentredString(W / 2, 40, str(state["page"]))
        c.showPage()
        state.update(y=H - TOP, page=state["page"] + 1, notes=[])

    def header():
        c.setFont("It", 9)
        c.drawString(LM, H - 45, "Lecture Notes in Probability")
        c.drawRightString(W - RM, H - 45, "3  Continuous Random Variables")

    def need(h, new_notes=()):
        floor = BOTTOM + foot_height(state["notes"] + list(new_notes))
        if state["y"] - h < floor:
            finish_page()
            header()

    for kind, value in CHAPTER:
        if kind == "h1":
            need(40)
            c.setFont("Bf", 20)
            c.drawString(LM, state["y"] - 20, value)
            state["y"] -= 46
        elif kind == "h2":
            need(36)
            state["y"] -= 8
            c.setFont("Bf", 13)
            c.drawString(LM, state["y"] - 13, value)
            state["y"] -= 26
        elif kind == "p":
            text = re.sub(r"\[fn(\d)\]", r"^{\1}" if footnotes else "", value)
            notes = re.findall(r"\[fn(\d)\]", value) if footnotes else []
            lines = layout_para(text, textw)
            for k, line in enumerate(lines):
                need(LEAD, notes if k == len(lines) - 1 else ())
                state["y"] -= LEAD
                draw_runs(c, LM + (18 if k == 0 else 0), state["y"], line)
            state["notes"] += notes
            state["y"] -= 5
        elif kind == "eq":
            box = EQS[value]
            need(box.up + box.down + 16)
            state["y"] -= box.up + 8
            box.draw(c, LM + (textw - box.w) / 2, state["y"])
            c.setFont("Rm", BODY)
            c.drawRightString(W - RM, state["y"], f"({value})")
            state["y"] -= box.down + 10
    finish_page()
    c.save()

    paras = [re.sub(r"\[fn(\d)\]", r"^{\1}" if footnotes else "", v) for k, v in CHAPTER if k == "p"]
    truth = {
        "headings": [re.sub(r"\s+", " ", v) for k, v in CHAPTER if k in ("h1", "h2")],
        "paragraphs": [" ".join(plain(w) for w in p.split(" ")) for p in paras],
        "paragraphs_unicode": [" ".join(unicode_math(w) for w in p.split(" ")) for p in paras],
        "equations": [{"number": f"({v})", "tokens": EQ_TOKENS[v]} for k, v in CHAPTER if k == "eq"],
        "footnotes": {n: " ".join(plain(w) for w in t.split(" ")) for n, t in FOOTNOTES.items()} if footnotes else {},
        "order": [(k, v) for k, v in CHAPTER if k in ("p", "eq")],
    }
    (out / f"truth-{variant}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")
    return pdf


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    for v in (sys.argv[2:] or ["a", "b"]):
        print(build(out, v))
