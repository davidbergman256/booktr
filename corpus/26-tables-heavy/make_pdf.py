"""Generate the 26-tables-heavy corpus PDF (synthetic, Word/report style).

Usage: toolsvenv/bin/python make_pdf.py OUTDIR VARIANT   (VARIANT in a, b, c)

A chapter of a company annual report / statistical yearbook as exported by
Word "Save as PDF": Liberation Sans/Serif (Arial/Times metrics), prose
paragraphs between financial and statistical tables.

  a  ruled tables: full cell grid (0.5 pt), shaded header row, zebra-striped
     body rows; a long regional table runs over three pages with its header
     row repeated on every page; numbers right-aligned with thousands
     separators, negatives in parentheses.
  b  unruled tables (academic/booktabs style): only three horizontal rules,
     columns aligned purely by whitespace, decimal-aligned numbers, +/- and
     significance stars; long table continues with "(continued)" + header.
  c  a + b mixed: ruled income statement, unruled long statistical table.

Writes tables-<variant>.pdf and truth-<variant>.json with the prose
paragraphs, headings, captions and every table row (label + cell values).
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle)

FONTS = "/usr/share/fonts/truetype/liberation/"
for name, file in [("Sans", "LiberationSans-Regular.ttf"), ("Sans-Bold", "LiberationSans-Bold.ttf"),
                   ("Serif", "LiberationSerif-Regular.ttf"), ("Serif-Bold", "LiberationSerif-Bold.ttf"),
                   ("Serif-Italic", "LiberationSerif-Italic.ttf")]:
    pdfmetrics.registerFont(TTFont(name, FONTS + file))

BODY = ParagraphStyle("body", fontName="Serif", fontSize=11, leading=14.5, alignment=TA_JUSTIFY,
                      spaceAfter=8, firstLineIndent=0)
H1 = ParagraphStyle("h1", fontName="Sans-Bold", fontSize=20, leading=24, spaceAfter=6)
H2 = ParagraphStyle("h2", fontName="Sans-Bold", fontSize=14, leading=18, spaceBefore=6, spaceAfter=10)
CAPTION = ParagraphStyle("cap", fontName="Sans-Bold", fontSize=9.5, leading=12, spaceBefore=6, spaceAfter=4,
                         alignment=TA_LEFT)
NOTE = ParagraphStyle("note", fontName="Serif-Italic", fontSize=8.5, leading=10.5, spaceBefore=3, spaceAfter=10)

PROSE = [
    "This chapter reviews the financial performance of the Northwind Cooperative over the five fiscal years "
    "from 2019 to 2023. The figures are drawn from the audited consolidated statements and are reported in "
    "thousands of United States dollars unless a table states otherwise.",
    "Revenue grew in every year except 2020, when the closure of the coastal warehouses interrupted deliveries "
    "for most of the spring. Operating costs rose more slowly than sales, so the operating margin recovered "
    "to its earlier level by the end of the period.",
    "The income statement below summarises the main lines. Negative amounts are shown in parentheses, as is "
    "usual in accounting practice, and the totals may not add up exactly because of rounding.",
    "The regional table that follows is much longer. It lists every district served by the cooperative, "
    "with the number of member households, the volume delivered and the change against the previous year. "
    "Readers who only need the overall picture may skip to the closing remarks.",
    "Taken together, the tables show a cooperative that absorbed a severe shock without cutting its member "
    "services. The board expects growth to slow in the coming years as the remaining districts are connected "
    "to the network and the cost of new warehouses is spread over a larger membership.",
]
HEADINGS = ["Chapter 4", "Financial Performance, 2019\u20132023"]

INCOME_HEAD = ["Item", "2019", "2020", "2021", "2022", "2023"]
INCOME_ROWS = [
    ["Net sales", "41,207", "37,954", "44,820", "49,316", "53,088"],
    ["Cost of goods sold", "(28,415)", "(27,102)", "(30,377)", "(33,010)", "(35,264)"],
    ["Gross profit", "12,792", "10,852", "14,443", "16,306", "17,824"],
    ["Operating expenses", "(8,930)", "(9,618)", "(9,875)", "(10,442)", "(11,067)"],
    ["Operating income", "3,862", "1,234", "4,568", "5,864", "6,757"],
    ["Interest and other items", "(412)", "(1,087)", "(390)", "(275)", "(198)"],
    ["Income before taxes", "3,450", "147", "4,178", "5,589", "6,559"],
    ["Income taxes", "(862)", "(37)", "(1,045)", "(1,397)", "(1,640)"],
    ["Net income", "2,588", "110", "3,133", "4,192", "4,919"],
]
INCOME_CAPTION = "Table 4.1 Consolidated income statement (USD thousands)"

DISTRICTS = ["Ashford", "Bramley", "Carrow Vale", "Dunmore", "Eastleigh", "Fenwick", "Glenhaven", "Harrowgate",
             "Ivybridge", "Juniper Hill", "Kestrel Bay", "Larkspur", "Millbrook", "Northcote", "Oakhurst",
             "Pembury", "Queensferry", "Redmarsh", "Saltcombe", "Thornbury", "Upton Lea", "Westerham",
             "Yarrow Fields", "Ambleside North", "Ambleside South", "Bexley Moor", "Coldridge", "Dalwood",
             "Elmstead", "Foxley Green", "Grantley", "Hollins Cross", "Inverkip", "Kirkby Wharf", "Langholm",
             "Marden", "Netherby", "Ottery", "Penrose", "Ravensworth", "Stonehaven", "Tilbury Docks",
             "Ullswater", "Wickham Market", "Wolverly", "Yelverton", "Zennor", "Allerton Park",
             "Burnham Staithe", "Castleton", "Deepdale", "Ennerdale", "Fowey", "Gorran Haven",
             "Hartland", "Ilfracombe", "Kingsand", "Lostwithiel", "Mevagissey", "Newlyn"]
REGION_HEAD = ["District", "Households", "Tonnes delivered", "Change (%)", "Cost per tonne"]
REGION_CAPTION = "Table 4.2 Deliveries by district, fiscal year 2023"
REGION_NOTE = "Note: districts connected during 2023 show no change against the previous year (n/a)."


def region_rows(seed: int = 26):
    rng = random.Random(seed)
    rows = []
    for name in DISTRICTS:
        households = rng.randint(900, 48000)
        tonnes = households * rng.uniform(0.6, 1.4)
        change = rng.uniform(-12, 18)
        cost = rng.uniform(70, 260)
        rows.append([name, f"{households:,}", f"{tonnes:,.1f}",
                     ("n/a" if rng.random() < .08 else f"{change:+.1f}".replace("-", "\u2212")),
                     f"${cost:,.2f}"])
    return rows


def styled(table, ruled: bool, header_rows: int = 1):
    commands = [
        ("FONT", (0, 0), (-1, header_rows - 1), "Sans-Bold", 9),
        ("FONT", (0, header_rows), (-1, -1), "Sans", 9),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]
    if ruled:
        commands += [("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                     ("BACKGROUND", (0, 0), (-1, header_rows - 1), colors.HexColor("#D9E2F3")),
                     ("ROWBACKGROUNDS", (0, header_rows), (-1, -1), [colors.white, colors.HexColor("#F2F2F2")])]
    else:
        commands += [("LINEABOVE", (0, 0), (-1, 0), 1.0, colors.black),
                     ("LINEBELOW", (0, header_rows - 1), (-1, header_rows - 1), 0.5, colors.black),
                     ("LINEBELOW", (0, -1), (-1, -1), 1.0, colors.black)]
    table.setStyle(TableStyle(commands))
    return table


def build(outdir: Path, variant: str):
    ruled_income = variant in ("a", "c")
    ruled_region = variant == "a"
    region = region_rows()
    story = [Paragraph(HEADINGS[0], H2), Paragraph(HEADINGS[1], H1),
             Paragraph(PROSE[0], BODY), Paragraph(PROSE[1], BODY), Paragraph(PROSE[2], BODY),
             Paragraph(INCOME_CAPTION, CAPTION)]
    income = LongTable([INCOME_HEAD] + INCOME_ROWS, colWidths=[2.1 * inch] + [0.8 * inch] * 5)
    story += [styled(income, ruled_income), Spacer(1, 12), Paragraph(PROSE[3], BODY),
              Paragraph(REGION_CAPTION, CAPTION)]
    table = LongTable([REGION_HEAD] + region, colWidths=[1.9 * inch, 1.0 * inch, 1.25 * inch, 0.95 * inch,
                                                         1.1 * inch], repeatRows=1)
    story += [styled(table, ruled_region), Paragraph(REGION_NOTE, NOTE), Paragraph(PROSE[4], BODY)]

    def folio(canvas, doc):
        canvas.saveState()
        canvas.setFont("Sans", 8.5)
        canvas.drawString(inch, 0.55 * inch, "Northwind Cooperative \u2013 Annual Report 2023")
        canvas.drawRightString(LETTER[0] - inch, 0.55 * inch, str(doc.page + 40))
        canvas.restoreState()

    pdf = outdir / f"tables-{variant}.pdf"
    doc = SimpleDocTemplate(str(pdf), pagesize=LETTER, leftMargin=inch, rightMargin=inch, topMargin=inch,
                            bottomMargin=inch, title="Annual Report 2023 \u2013 Chapter 4",
                            author="Finance Office", creator="Microsoft\u00ae Word for Microsoft 365")
    doc.build(story, onFirstPage=folio, onLaterPages=folio)
    truth = {"variant": variant, "headings": HEADINGS, "paragraphs": PROSE,
             "captions": [INCOME_CAPTION, REGION_CAPTION], "notes": [REGION_NOTE],
             "tables": [{"caption": INCOME_CAPTION, "head": INCOME_HEAD, "rows": INCOME_ROWS},
                        {"caption": REGION_CAPTION, "head": REGION_HEAD, "rows": region}]}
    (outdir / f"truth-{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    return pdf


if __name__ == "__main__":
    print(build(Path(sys.argv[1]), sys.argv[2]))
