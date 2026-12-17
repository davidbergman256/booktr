"""Generate the 53-mock-http400 inputs (run with the tools venv python).

var_a.pdf: two-page digital academic article (Word-like "Save as PDF": two
           columns, abstract, captioned figure, mixed Latin/Greek/Hebrew/Arabic).
var_b.pdf: the same article re-printed through "Microsoft Print to PDF" as a
           tiled image-only scan (no text layer, 24 JPEG tiles per page),
           i.e. the issue #2 input class.
var_c.pdf: mixed: page 1 digital, page 2 tiled scan (both OCR and text paths).
The niche itself is the harness mock (--mock http400): every API call fails
with HTTP 400 {"error": {"code": "invalid_value"}} and x-request-id req_mock400.
"""
from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer,
                                FrameBreak, Image as RLImage, KeepTogether)
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/freefont/"
pdfmetrics.registerFont(TTFont("Serif", FONTS + "FreeSerif.ttf"))
pdfmetrics.registerFont(TTFont("Serif-Bold", FONTS + "FreeSerifBold.ttf"))
pdfmetrics.registerFont(TTFont("Serif-Italic", FONTS + "FreeSerifItalic.ttf"))
pdfmetrics.registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif-Italic")

TITLE = "Cartographic Memory and the Levantine Trade Routes, 1580–1640"
AUTHORS = "Eleanor M. Hartwell and Tomasz R. Kowalczyk"
AFFIL = "Department of History, University of Northbridge"
ABSTRACT = ("This article examines how merchant communities in the eastern Mediterranean recorded "
            "overland and maritime routes in the decades around 1600. Drawing on account books, "
            "consular letters and a hitherto unpublished portolan sketch, we argue that route "
            "knowledge circulated as a shared, multilingual memory rather than as fixed maps.")
BODY = [
    ("1. Introduction", [
        "Historians of early modern commerce have long relied on printed atlases to reconstruct the "
        "geography of trade. Yet the merchants who actually travelled between Aleppo, Tripoli and "
        "Venice rarely consulted such volumes; they trusted the notes of colleagues and the advice "
        "of caravan leaders whose names survive only in passing.",
        "The Greek term περίπλους (periplus) and the Hebrew דרך הים (the sea road) both appear in the "
        "margins of the ledgers we discuss, alongside the Arabic طريق القوافل (caravan road). These "
        "glosses show that a single clerk could move between three scripts on one page.",
        "Our aim is therefore modest: to show how route knowledge was written down, copied and "
        "corrected, and to ask what this practice tells us about the reliability of the evidence.",
    ]),
    ("2. Sources and Method", [
        "The core of the evidence consists of four account books kept by a Venetian firm between "
        "1582 and 1611, now held in a private archive. Each book records shipments, prices and the "
        "route chosen for every consignment, often with a short justification.",
        "We transcribed all route entries, normalised place names and compared them with consular "
        "correspondence. Where the books disagree with the letters, we followed the later hand, "
        "since corrections were usually made after a journey had been completed.",
        "Prices were converted to Venetian ducats using the exchange rates quoted in the same books. "
        "This avoids importing modern assumptions about currency values into a period when rates "
        "moved sharply with every season and every rumour of war.",
        "In total the sample contains 412 route entries, of which 57 carry a marginal gloss in a "
        "script other than Italian. These glossed entries form the basis of the second half of the "
        "argument presented below.",
    ]),
    ("3. A Portolan Sketch", [
        "The most striking document is a small pen sketch bound into the second account book. It "
        "shows the coast between Iskenderun and Famagusta with soundings, anchorages and a note on "
        "prevailing winds in late summer.",
        "Unlike printed charts, the sketch omits the interior entirely and marks only those harbours "
        "where the firm had agents. It is, in effect, a map of trust rather than of territory.",
    ]),
    ("4. Discussion", [
        "Read together, the ledgers and the sketch suggest that merchants valued redundancy. A route "
        "was considered safe when at least two independent informants described it in the same way, "
        "and the books record disagreements with remarkable candour.",
        "This habit of cross-checking also explains the multilingual glosses: a clerk who copied an "
        "Arabic or Greek place name preserved the informant's own wording as evidence of origin.",
        "Finally, the material warns against treating any single document as a complete picture of "
        "the trade. The surviving books are fragments of a much larger conversation.",
        "It is worth stressing how ordinary these practices were. Nothing in the books suggests that "
        "the clerks regarded their glosses as unusual; they wrote them quickly, in the same ink as the "
        "surrounding entries, and rarely returned to correct them.",
        "A comparison with Ottoman customs registers would test this reading further. Such registers "
        "record the same caravans from the other side of the transaction and may preserve the names "
        "of informants whom the Venetian clerks mention only by their trade.",
    ]),
    ("5. Conclusion", [
        "Route knowledge in the early modern Levant was collaborative, provisional and written in "
        "several scripts at once. Future work should read commercial ledgers as maps in their own "
        "right, and not merely as lists of prices.",
    ]),
]
REFS = [
    "Braudel, F. (1972). The Mediterranean and the Mediterranean World. London: Collins.",
    "Greene, M. (2010). Catholic Pirates and Greek Merchants. Princeton University Press.",
    "Trivellato, F. (2009). The Familiarity of Strangers. Yale University Press.",
]


def figure_png() -> bytes:
    im = Image.new("RGB", (900, 560), (246, 238, 220))
    d = ImageDraw.Draw(im)
    pts = [(40, 420), (160, 380), (260, 300), (400, 280), (520, 200), (640, 210), (780, 120), (860, 140)]
    d.line(pts, fill=(90, 60, 30), width=6)
    for x, y in [(120, 470), (300, 420), (520, 380), (700, 330)]:
        d.ellipse([x - 40, y - 18, x + 40, y + 18], outline=(40, 70, 120), width=4)
    for i in range(0, 900, 60):
        d.line([(i, 0), (i + 200, 560)], fill=(225, 210, 185), width=1)
    d.rectangle([5, 5, 894, 554], outline=(60, 40, 20), width=5)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def build_digital(path: Path) -> None:
    W, H = A4
    m = 56
    gap = 18
    colw = (W - 2 * m - gap) / 2
    st = dict(fontName="Serif", fontSize=10.5, leading=13.5, alignment=TA_JUSTIFY, spaceAfter=5)
    body = ParagraphStyle("b", **st)
    head = ParagraphStyle("h", fontName="Serif-Bold", fontSize=10.5, leading=14, spaceBefore=6, spaceAfter=4)
    title = ParagraphStyle("t", fontName="Serif-Bold", fontSize=15, leading=19, alignment=TA_CENTER, spaceAfter=6)
    meta = ParagraphStyle("m", fontName="Serif", fontSize=9.5, leading=12, alignment=TA_CENTER)
    abst = ParagraphStyle("a", fontName="Serif-Italic", fontSize=9, leading=12, alignment=TA_JUSTIFY,
                          leftIndent=24, rightIndent=24, spaceBefore=8)
    cap = ParagraphStyle("c", fontName="Serif-Italic", fontSize=8.5, leading=11, alignment=TA_JUSTIFY, spaceAfter=8)
    ref = ParagraphStyle("r", fontName="Serif", fontSize=8.5, leading=11, leftIndent=12, firstLineIndent=-12, spaceAfter=3)

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Serif", 8)
        canvas.drawCentredString(W / 2, 30, f"Journal of Mediterranean Economic History 14 (2024) · {doc.page}")
        canvas.restoreState()

    top = Frame(m, H - m - 170, W - 2 * m, 170, id="top", showBoundary=0)
    c1 = Frame(m, 50, colw, H - m - 170 - 56, id="c1")
    c2 = Frame(m + colw + gap, 50, colw, H - m - 170 - 56, id="c2")
    p1 = Frame(m, 50, colw, H - m - 50, id="p1")
    p2 = Frame(m + colw + gap, 50, colw, H - m - 50, id="p2")
    doc = BaseDocTemplate(str(path), pagesize=A4, title=TITLE, author=AUTHORS,
                          creator="Microsoft® Word for Microsoft 365", producer="Microsoft® Word for Microsoft 365")
    doc.addPageTemplates([PageTemplate("first", [top, c1, c2], onPage=footer, autoNextPageTemplate="rest"),
                          PageTemplate("rest", [p1, p2], onPage=footer)])
    story = [Paragraph(TITLE, title), Paragraph(AUTHORS, meta), Paragraph(AFFIL, meta),
             Paragraph("<b>Abstract.</b> " + ABSTRACT, abst), FrameBreak()]
    fig = RLImage(io.BytesIO(figure_png()), width=colw, height=colw * 560 / 900)
    for i, (h, paras) in enumerate(BODY):
        story.append(Paragraph(h, head))
        for p in paras:
            story.append(Paragraph(p, body))
        if i == 2:
            story.append(KeepTogether([fig, Paragraph(
                "Figure 1. Pen sketch of the coast between Iskenderun and Famagusta, c. 1595 "
                "(Account book II, fol. 41v).", cap)]))
    story.append(Paragraph("References", head))
    story += [Paragraph(r, ref) for r in REFS]
    doc.build(story)


def tiled_scan(src: Path, pages: list[int]) -> pymupdf.Document:
    """Re-print pages as image-only tiles, like Microsoft Print to PDF banding."""
    s = pymupdf.open(src)
    out = pymupdf.open()
    for pno in pages:
        page = s[pno]
        pix = page.get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
        im = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        np_ = out.new_page(width=page.rect.width, height=page.rect.height)
        rows, cols = 12, 2
        tw, th = im.width / cols, im.height / rows
        for r in range(rows):
            for c in range(cols):
                box = (round(c * tw), round(r * th), round((c + 1) * tw), round((r + 1) * th))
                tile = im.crop(box)
                buf = io.BytesIO()
                tile.save(buf, "JPEG", quality=70)
                sx = page.rect.width / im.width
                rect = pymupdf.Rect(box[0] * sx, box[1] * sx, box[2] * sx, box[3] * sx)
                np_.insert_image(rect, stream=buf.getvalue())
    out.set_metadata({"producer": "Microsoft: Print To PDF", "title": TITLE})
    return out


def main() -> None:
    a = HERE / "var_a.pdf"
    build_digital(a)
    tiled_scan(a, [0, 1]).save(HERE / "var_b.pdf", garbage=4, deflate=True)
    mixed = pymupdf.open()
    mixed.insert_pdf(pymupdf.open(a), from_page=0, to_page=0)
    mixed.insert_pdf(tiled_scan(a, [1]))
    mixed.save(HERE / "var_c.pdf", garbage=4, deflate=True)


if __name__ == "__main__":
    main()
