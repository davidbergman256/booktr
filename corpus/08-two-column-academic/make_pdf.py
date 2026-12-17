"""Synthesize a two-column academic paper (journal style) for BookTr hardening.

Niche: Letter-size journal article, full-width title/abstract, two justified
columns on a shared baseline grid, alternating running headers with folios,
first-page footer (DOI/copyright), column footnotes with superscript markers,
a figure + caption spanning both columns, Greek/math symbols and diacritics,
a references list in small type.

Usage: make_pdf.py OUT.pdf [variant]   variant: a (default) | b | c
  a: classic LaTeX-like: both columns share the baseline grid (lines align)
  b: like a, but leading slightly differs between columns' content (no alignment)
  c: like a, plus a column-spanning table-like figure on page 3 and a second footnote
Also writes OUT.json with the ground-truth paragraphs/footnotes/captions.
"""
from __future__ import annotations

import io
import json
import random
import sys

from PIL import Image, ImageDraw
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, FrameBreak, Image as RLImage,
                                NextPageTemplate, PageTemplate, Paragraph, Spacer)

OUT = sys.argv[1]
VARIANT = sys.argv[2] if len(sys.argv) > 2 else "a"
SUP = "/System/Library/Fonts/Supplemental/"
pdfmetrics.registerFont(TTFont("TNR", SUP + "Times New Roman.ttf"))
pdfmetrics.registerFont(TTFont("TNR-B", SUP + "Times New Roman Bold.ttf"))
pdfmetrics.registerFont(TTFont("TNR-I", SUP + "Times New Roman Italic.ttf"))
pdfmetrics.registerFont(TTFont("TNR-BI", SUP + "Times New Roman Bold Italic.ttf"))
from reportlab.pdfbase.pdfmetrics import registerFontFamily
registerFontFamily("TNR", normal="TNR", bold="TNR-B", italic="TNR-I", boldItalic="TNR-BI")

W, H = letter
ML, MR, MT, MB = 54, 54, 66, 60
GAP = 18
CW = (W - ML - MR - GAP) / 2
BODY = 9.5
LEAD = 11.5

body = ParagraphStyle("body", fontName="TNR", fontSize=BODY, leading=LEAD, alignment=TA_JUSTIFY,
                      firstLineIndent=12, spaceBefore=0, spaceAfter=0)
body_noindent = ParagraphStyle("bodyni", parent=body, firstLineIndent=0)
body_b = ParagraphStyle("bodyb", parent=body, leading=LEAD + (0.35 if VARIANT == "b" else 0))
sect = ParagraphStyle("sect", fontName="TNR-B", fontSize=BODY, leading=LEAD, spaceBefore=LEAD,
                      spaceAfter=0, alignment=TA_LEFT)
title_s = ParagraphStyle("title", fontName="TNR", fontSize=17, leading=21, alignment=TA_CENTER,
                         spaceAfter=8)
auth_s = ParagraphStyle("auth", fontName="TNR", fontSize=10.5, leading=13, alignment=TA_CENTER)
aff_s = ParagraphStyle("aff", fontName="TNR-I", fontSize=8, leading=10, alignment=TA_CENTER,
                       spaceAfter=10)
abs_h = ParagraphStyle("absh", fontName="TNR-B", fontSize=9, leading=11, spaceAfter=3)
abs_s = ParagraphStyle("abs", fontName="TNR", fontSize=9, leading=11, alignment=TA_JUSTIFY)
kw_s = ParagraphStyle("kw", fontName="TNR-I", fontSize=8.5, leading=10.5, spaceBefore=4)
cap_s = ParagraphStyle("cap", fontName="TNR", fontSize=8, leading=9.6, alignment=TA_JUSTIFY)
ref_s = ParagraphStyle("ref", fontName="TNR", fontSize=7.5, leading=9, alignment=TA_JUSTIFY,
                       leftIndent=12, firstLineIndent=-12)

TITLE = "Sediment Pulses and Bar Migration in a Braided Alpine River: Evidence from Repeat Drone Surveys"
AUTHORS = "Ingrid Lindqvist<super>a,*</super>, Tomáš Dvořák<super>b</super>, Élodie Moreau<super>a</super>"
AFFIL = ("<super>a</super>Institute of Earth Surface Dynamics, University of Lausanne, Switzerland &nbsp; "
         "<super>b</super>Faculty of Science, Charles University, Prague, Czech Republic")
ABSTRACT = ("Braided rivers rework their beds during floods, yet the timing of bar migration relative to "
            "sediment pulses remains poorly constrained. We combine twelve repeat drone surveys of the "
            "upper Rhône braidplain with bedload samples collected between 2019 and 2022. Bar fronts "
            "advanced by 14–37 m per flood season, and migration rates scaled with excess Shields stress "
            "(θ − θ<sub>c</sub>) rather than with peak discharge alone. Pulses arriving from a tributary "
            "debris flow raised mean migration by a factor of 2.3 for two seasons. Our results suggest "
            "that sediment supply, not flow strength, sets the tempo of braidplain reorganisation.")
KEYWORDS = "Keywords: braided rivers; bedload; photogrammetry; Shields stress; sediment supply"
FN_STAR = "* Corresponding author. E-mail address: ingrid.lindqvist@unil.example (I. Lindqvist)."
FN1 = ("1 Surveys in 2020 were delayed by six weeks because of access restrictions; the missing spring "
       "flood was reconstructed from the gauging record at Porte du Scex.")
FN2 = ("2 We also tested the Meyer-Peter and Müller formula, which overpredicted transport by roughly "
       "40 per cent at low flows.")
FOOTER1 = "https://doi.org/10.5555/jfg.2023.04.112 · Received 3 March 2023; accepted 9 August 2023 · © 2023 The Authors."
HEAD_EVEN = "{n}   I. Lindqvist et al. / Journal of Fluvial Geomorphology 41 (2023) 112–131"
HEAD_ODD = "I. Lindqvist et al. / Journal of Fluvial Geomorphology 41 (2023) 112–131   {n}"
CAPTION = ("Fig. 1. Bar-front migration distance (m) against excess Shields stress (θ − θ<sub>c</sub>) "
           "for the twelve survey intervals. Filled symbols mark seasons following the 2020 debris flow; "
           "the dashed line is the least-squares fit (R² = 0.81).")
CAPTION2 = ("Fig. 2. Grain-size distributions (D<sub>16</sub>, D<sub>50</sub>, D<sub>84</sub>) of bedload "
            "samples at the three cross-sections, before and after the sediment pulse.")

rng = random.Random(8)
SITES = ["Aletsch reach", "Sion bend", "Riddes island", "Saxon bar", "Fully confluence", "Martigny riffle",
         "Evionnaz chute", "Lavey narrows", "Bex terrace", "Aigle braid", "Chessel plain", "Noville cut",
         "Vouvry spur", "Collombey channel", "Monthey fan", "Massongex gauge", "Granges pool", "Leuk bridge"]
CLAUSES = [
    "the active channel width varied between {a} and {b} m during the survey period",
    "bedload samplers recorded fluxes of {a} to {b} kg per metre per hour at bankfull stage",
    "the median grain size of the surface layer coarsened from {a} to {b} mm after the flood",
    "bar fronts migrated downstream at rates of {a} to {b} m per season",
    "the critical Shields parameter θc was estimated at 0.0{a} using the reference transport method",
    "the digital elevation models had a vertical uncertainty of ±{a} cm after ground control",
    "scour depths along the thalweg reached {a} m, roughly {b} times the median flow depth",
    "lateral erosion of the vegetated banks removed {a} m³ of sediment in a single event",
    "the braiding index, defined as the mean number of wetted channels, fell from {a} to {b}",
    "tracer pebbles fitted with RFID tags travelled a median distance of {a} m",
    "excess shear stress τ − τc correlated with migration distance (ρ = 0.{a})",
    "the sediment budget closed to within {a} per cent of the measured export",
    "photogrammetric point clouds contained between {a} and {b} million points per survey",
    "flow velocities measured with a Doppler profiler exceeded {a} m/s in the main anabranch",
]
OPENERS = ["At the {s},", "Downstream of the {s},", "Within the {s},", "Across the {s},",
           "Near the {s},", "Upstream of the {s},"]
TAILS = ["which is consistent with earlier flume experiments.", "a pattern we discuss in Section 5.",
         "although the record is too short to test for trends.", "as summarised in Table 2.",
         "in line with the morphodynamic model of Ashmore (1991).", "despite marked inter-annual variability."]


def para(k: int, n_sent: int) -> str:
    sents = []
    for i in range(n_sent):
        s = rng.choice(OPENERS).format(s=SITES[(k * 3 + i) % len(SITES)])
        c = rng.choice(CLAUSES).format(a=rng.randint(2, 40), b=rng.randint(41, 90))
        t = rng.choice(TAILS)
        sents.append(f"{s} {c}, {t}")
    return " ".join(sents)


SECTIONS = [
    ("1. Introduction", 3), ("2. Study area", 3), ("3. Methods", 4), ("3.1. Drone surveys", 2),
    ("3.2. Bedload sampling", 2), ("4. Results", 4), ("5. Discussion", 4), ("6. Conclusions", 2),
]
truth = {"title": TITLE, "abstract": ABSTRACT, "paragraphs": [], "headings": [], "footnotes": [FN_STAR, FN1],
         "captions": [CAPTION], "running": [HEAD_EVEN, HEAD_ODD, FOOTER1]}
story_cols = []
k = 0
for heading, count in SECTIONS:
    story_cols.append(Paragraph(heading, sect))
    truth["headings"].append(heading)
    for j in range(count):
        text = para(k, 4 if j % 2 else 5)
        if heading == "3.1. Drone surveys" and j == 0:
            text = text.replace(", ", "<super>1</super>, ", 1)
        if VARIANT == "c" and heading == "4. Results" and j == 1:
            text = text.replace(", ", "<super>2</super>, ", 1)
        style = body_noindent if j == 0 else (body_b if (VARIANT == "b" and k % 2) else body)
        story_cols.append(Paragraph(text, style))
        truth["paragraphs"].append(text)
        k += 1
if VARIANT == "c":
    truth["footnotes"].append(FN2)
    truth["captions"].append(CAPTION2)

REFS = [
    "[1] Ashmore, P.E., 1991. How do gravel-bed rivers braid? Can. J. Earth Sci. 28, 326–341.",
    "[2] Lane, S.N., Westaway, R.M., Hicks, D.M., 2003. Estimation of erosion and deposition volumes in a "
    "large, gravel-bed, braided river using synoptic remote sensing. Earth Surf. Process. Landf. 28, 249–271.",
    "[3] Meyer-Peter, E., Müller, R., 1948. Formulas for bed-load transport. Proc. 2nd IAHR Congress, Stockholm, 39–64.",
    "[4] Wheaton, J.M., Brasington, J., Darby, S.E., Sear, D.A., 2010. Accounting for uncertainty in DEMs "
    "from repeat topographic surveys. Earth Surf. Process. Landf. 35, 136–156.",
]
story_cols.append(Paragraph("References", sect))
for r in REFS:
    story_cols.append(Paragraph(r, ref_s))
truth["references"] = REFS


def chart_png(kind: int) -> bytes:
    img = Image.new("RGB", (1400, 520), "white")
    d = ImageDraw.Draw(img)
    d.line([(90, 460), (1360, 460)], fill="black", width=3)
    d.line([(90, 460), (90, 30)], fill="black", width=3)
    r = random.Random(kind)
    if kind == 1:
        for i in range(12):
            x = 120 + i * 100 + r.randint(-20, 20)
            y = 440 - i * 32 + r.randint(-25, 25)
            box = [x - 12, y - 12, x + 12, y + 12]
            d.ellipse(box, outline="black", width=3, fill="black" if i in (5, 6, 7) else "white")
        for x in range(100, 1340, 30):
            d.line([(x, 450 - (x - 100) * .33), (x + 15, 450 - (x + 15 - 100) * .33)], fill=(60, 60, 60), width=3)
    else:
        for c, col in enumerate([(200, 60, 60), (60, 120, 200), (60, 160, 80)]):
            pts = [(100 + i * 60, 450 - 400 / (1 + 2.7 ** (-(i - 6 - c * 3) / 2))) for i in range(21)]
            d.line(pts, fill=col, width=5)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def header_footer(canv, doc):
    n = doc.page + 111  # journal folio
    canv.saveState()
    canv.setFont("TNR", 8)
    if doc.page == 1:
        canv.drawString(ML, H - 40, "Journal of Fluvial Geomorphology 41 (2023) 112–131")
        canv.setLineWidth(.4)
        canv.line(ML, H - 46, W - MR, H - 46)
        canv.setFont("TNR", 7)
        canv.drawCentredString(W / 2, 30, FOOTER1)
    else:
        text = (HEAD_EVEN if doc.page % 2 == 0 else HEAD_ODD).format(n=n)
        if doc.page % 2 == 0:
            canv.drawString(ML, H - 40, text)
        else:
            canv.drawRightString(W - MR, H - 40, text)
    # column footnotes
    notes = []
    if doc.page == 1:
        notes = [(ML, FN_STAR)]
    elif doc.page == FN1_PAGE:
        notes = [(ML, FN1)]
    if VARIANT == "c" and doc.page == FN2_PAGE:
        notes.append((ML + CW + GAP, FN2))
    for x, txt in notes:
        canv.setLineWidth(.4)
        canv.line(x, MB + 34, x + 72, MB + 34)
        p = Paragraph(txt.replace("* ", "<super>*</super>", 1) if txt.startswith("*")
                      else f"<super>{txt.split(' ', 1)[0]}</super>{txt.split(' ', 1)[1]}",
                      ParagraphStyle("fn", fontName="TNR", fontSize=7.5, leading=8.8, alignment=TA_JUSTIFY))
        _, h = p.wrap(CW, 60)
        p.drawOn(canv, x, MB + 30 - h)
    canv.restoreState()


FN1_PAGE = int(sys.argv[3]) if len(sys.argv) > 3 else 2
FN2_PAGE = int(sys.argv[4]) if len(sys.argv) > 4 else 3
NOTE_H = 40

top1 = 238  # height of the title/abstract band on page 1
fig_h = 190
col_h = H - MT - MB
f_top1 = Frame(ML, H - MT - top1, W - ML - MR, top1, id="top", showBoundary=0, leftPadding=0, rightPadding=0,
               topPadding=0, bottomPadding=0)


def cols(height, note_left=False, note_right=False):
    lh = height - (NOTE_H if note_left else 0)
    rh = height - (NOTE_H if note_right else 0)
    return [Frame(ML, MB + height - lh, CW, lh, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
            Frame(ML + CW + GAP, MB + height - rh, CW, rh, leftPadding=0, rightPadding=0, topPadding=0,
                  bottomPadding=0)]


f_fig = Frame(ML, H - MT - fig_h, W - ML - MR, fig_h, leftPadding=0, rightPadding=0, topPadding=0,
              bottomPadding=0)
templates = [
    PageTemplate("first", [f_top1] + cols(col_h - top1 - 8, note_left=True), onPage=header_footer),
    PageTemplate("fig", [f_fig] + cols(col_h - fig_h - 10, note_left=(FN1_PAGE == 2)), onPage=header_footer),
    PageTemplate("plain", cols(col_h, note_left=False, note_right=(VARIANT == "c" and FN2_PAGE == 3)),
                 onPage=header_footer),
    PageTemplate("fig2", [f_fig] + cols(col_h - fig_h - 10), onPage=header_footer),
    PageTemplate("plain2", cols(col_h), onPage=header_footer),
]
doc = BaseDocTemplate(OUT, pagesize=letter, pageTemplates=templates, leftMargin=ML, rightMargin=MR,
                      topMargin=MT, bottomMargin=MB, title=TITLE, author="I. Lindqvist; T. Dvořák; É. Moreau",
                      creator="LaTeX with hyperref", producer="pdfTeX-1.40.25")

fig_w = W - ML - MR
story = [Paragraph(TITLE, title_s), Paragraph(AUTHORS, auth_s), Paragraph(AFFIL, aff_s),
         Paragraph("Abstract", abs_h), Paragraph(ABSTRACT, abs_s), Paragraph(KEYWORDS, kw_s),
         NextPageTemplate("fig"), FrameBreak()]


class Hook:
    pass


# Insert the spanning figure at the start of page 2's top frame: platypus flows
# column text first, so we place the figure flowable when page 2 begins.
from reportlab.platypus.flowables import Flowable


class TopFigure(Flowable):
    """Zero-size marker; the actual figure is drawn in its own frame by afterPage logic."""


fig1 = [RLImage(io.BytesIO(chart_png(1)), width=fig_w * .82, height=fig_w * .82 * 520 / 1400),
        Spacer(1, 4), Paragraph(CAPTION, cap_s)]
fig2 = [RLImage(io.BytesIO(chart_png(2)), width=fig_w * .82, height=fig_w * .82 * 520 / 1400),
        Spacer(1, 4), Paragraph(CAPTION2, cap_s)]

# Page 1 columns take the first slice of text; we split the column story by
# measuring how much fits, using platypus' own frame handling via a two-pass build.
from reportlab.platypus.doctemplate import ActionFlowable


class FigHere(ActionFlowable):
    def __init__(self, items):
        super().__init__()
        self.items = items

    def apply(self, doc):
        pass


# Simplest reliable approach: queue figure flowables so that when the 'fig'
# template's first frame (full width) becomes current, the figure is placed.
class FigDoc(BaseDocTemplate):
    pass


def build():
    flow = list(story)
    # Page 1: two columns of body text, then frame break into page 2 'fig' top frame.
    # We cannot know where page 1 text ends, so we fill page 1 columns by trial.
    for split in range(6, len(story_cols)):
        test = flow + []  # noqa
        break
    return flow


# Two-pass: find how many column paragraphs fit on page 1 by measuring heights.
def fits(items, w, h):
    used = 0
    out = 0
    for it in items:
        _, ih = it.wrap(w, h)
        sb = getattr(it.style, "spaceBefore", 0) if hasattr(it, "style") else 0
        if used + ih + sb > h:
            break
        used += ih + sb
        out += 1
    return out


# Build flows: page 1 columns, then page 2 fig frame + columns, page 3 plain, ...
p1h = (col_h - top1 - 8) * 2 - NOTE_H
flow = list(story[:-2])
flow += [NextPageTemplate("fig"), FrameBreak()]
# fill page 1 columns with text; platypus handles splitting of paragraphs across columns
# and to the next page. We set the next page template and, at page 2's first frame
# (the full-width fig frame), we need the figure first. Achieve by measuring:
remaining = list(story_cols)
from reportlab.platypus import KeepInFrame
from reportlab.platypus.doctemplate import LayoutError


class Marker(Flowable):
    def __init__(self):
        super().__init__()
        self.width = self.height = 0

    def draw(self):
        pass


# Use frame-level flow: page 1 col1, col2 consume a prefix of remaining (with splitting).
def consume(items, heights):
    """Split `items` filling frames of given heights (width CW). Returns (chunks, rest)."""
    chunks = []
    items = list(items)
    for fh in heights:
        frame_items = []
        avail = fh
        while items:
            it = items[0]
            w, h = it.wrap(CW, avail)
            if h <= avail:
                frame_items.append(items.pop(0))
                avail -= h + (it.style.spaceBefore if frame_items[1:] else 0)
                continue
            parts = it.split(CW, avail)
            if parts:
                frame_items.append(parts[0])
                items[0:1] = parts[1:]
            break
        chunks.append(frame_items)
    return chunks, items


full = []
full += story[:-2]
full += [FrameBreak()]
c, remaining = consume(remaining, [col_h - top1 - 8 - NOTE_H, col_h - top1 - 8])
full += c[0] + [FrameBreak()] + c[1] + [NextPageTemplate("fig"), FrameBreak()]
full += fig1 + [FrameBreak()]
c, remaining = consume(remaining, [col_h - fig_h - 10 - (NOTE_H if FN1_PAGE == 2 else 0), col_h - fig_h - 10])
nxt = "plain"
full += c[0] + [FrameBreak()] + c[1] + [NextPageTemplate(nxt), FrameBreak()]
c, remaining = consume(remaining, [col_h, col_h - (NOTE_H if VARIANT == "c" and FN2_PAGE == 3 else 0)])
full += c[0] + [FrameBreak()] + c[1]
if VARIANT == "c":
    full += [NextPageTemplate("fig2"), FrameBreak()] + fig2 + [FrameBreak()]
    c, remaining = consume(remaining, [col_h - fig_h - 10, col_h - fig_h - 10])
    full += c[0] + [FrameBreak()] + c[1] + [NextPageTemplate("plain2"), FrameBreak()]
else:
    full += [NextPageTemplate("plain2"), FrameBreak()]
c, remaining = consume(remaining, [col_h, col_h])
full += c[0] + [FrameBreak()] + c[1]
if remaining:
    full += [FrameBreak()] + remaining
doc.build(full)
with open(OUT.rsplit(".", 1)[0] + ".json", "w", encoding="utf-8") as fh:
    json.dump(truth, fh, ensure_ascii=False, indent=1)
print("ok", OUT)
