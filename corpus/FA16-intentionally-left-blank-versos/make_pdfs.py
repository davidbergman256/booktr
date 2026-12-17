"""Generate FA16 variants: a Word-style duplex report whose chapters start on
rectos, so every short chapter is followed by a near-blank verso carrying only
the running header, the folio and a "this page intentionally left blank"
notice. Part dividers are pages holding one centred word.

  a_mixed_notice.pdf   notice "This page intentionally left blank." (sentence case, period)
  b_caps_notice.pdf    notice "THIS PAGE INTENTIONALLY LEFT BLANK" (government/military style)
  c_bracket_notice.pdf notice "[This page is intentionally blank]" at the top of the body
                       area; chapters end with a sentence that continues after a
                       removed foldout ("... are shown in" / blank / "the tables of Appendix A").

Each variant writes <stem>.json truth: units (body paragraphs and headings in
reading order), headings, notice, furniture.
Run with: /home/user/harden/toolsvenv/bin/python make_pdfs.py
"""
import json
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/liberation/"
for name, file in [("Serif", "LiberationSerif-Regular.ttf"), ("SerifB", "LiberationSerif-Bold.ttf"),
                   ("SerifI", "LiberationSerif-Italic.ttf"), ("Sans", "LiberationSans-Regular.ttf"),
                   ("SansB", "LiberationSans-Bold.ttf")]:
    pdfmetrics.registerFont(TTFont(name, FONTS + file))

W, H = letter
LM, RM, TOP, BOTTOM = 90, 90, 78, 80
BODY_W = W - LM - RM
SIZE, LEAD = 11.5, 15.5
BOOK = "Harbor Basin Water Quality Study"
REPORT = "Final Report, March 2025"

EXEC = [
    "This report presents the results of a two-year monitoring program in the Harbor Basin, a shallow "
    "estuary that receives runoff from four municipal storm drains and two agricultural creeks. The study "
    "was commissioned by the regional council after repeated beach closures during the summer of 2022.",
    "Sampling crews collected more than nine hundred water samples at eighteen stations between April 2023 "
    "and March 2025. Each sample was analysed for bacteria, nutrients, dissolved oxygen and suspended "
    "sediment, and the results were compared with the state recreational water standards.",
    "The findings show that bacterial levels exceed the standard mainly after heavy rain, and that the "
    "northern shore is affected far more often than the open water near the harbor mouth. The report "
    "closes with seven recommendations for the council and the county health office.",
]
CH1 = [
    "The Harbor Basin covers roughly six square kilometres and is nowhere deeper than four metres at low "
    "tide. Its northern shore is lined with public beaches, a marina and a small fishing pier, while the "
    "southern shore is mostly salt marsh protected by the county as a bird sanctuary.",
    "Concerns about water quality are not new. Local anglers reported cloudy water and fish kills as early "
    "as the 1980s, and a volunteer group began measuring water clarity from the pier in 1996. Their records, "
    "kept in notebooks for almost thirty years, were an important starting point for this study.",
    "The council asked the monitoring office to answer three questions. Where does the contamination come "
    "from, how often does it reach levels that are unsafe for swimmers, and which measures would reduce it "
    "most quickly at a reasonable cost? The chapters that follow address these questions in turn.",
    "This report is written for council members, health officials and interested residents. Technical "
    "details of the laboratory methods and the full station tables are collected in the appendix, so that "
    "the main chapters can be read without a background in chemistry or statistics.",
    "We are grateful to the volunteers of the Pier Watch group, who shared their notebooks and joined many "
    "of the early morning sampling trips, and to the harbor master, who gave our boats a berth free of charge "
    "for the whole length of the program.",
]
CH2 = [
    "Eighteen sampling stations were chosen to represent the main sources of runoff and the main areas used "
    "for swimming. Six stations lie at the mouths of drains and creeks, eight along the beaches and four in "
    "open water between the marsh and the harbor mouth.",
    "Crews visited every station once a week in the dry season and twice a week from October to March. In "
    "addition, a rain event program sent crews out within six hours of any storm that brought more than "
    "twenty millimetres of rain in a single day.",
    "All samples were kept on ice and delivered to the county laboratory on the same day. Quality control "
    "included field blanks, duplicate samples at one station in ten, and an annual audit by an independent "
    "laboratory, which found no significant errors in the results.",
]
CH3 = [
    "Bacterial counts at the open water stations stayed well below the standard on almost every visit. At "
    "the beach stations the picture was very different: one sample in five exceeded the standard, and "
    "nearly all of those exceedances followed a storm by less than two days.",
    "The drain at Willow Street was the largest single source. Its outflow carried bacteria at levels up to "
    "forty times the standard after rain, and dye tests showed that the plume drifted along the northern "
    "shore toward the two most popular beaches within a few hours.",
    "Nutrient levels were highest near the agricultural creeks in late spring, when fields are fertilised. "
    "These nutrients feed algae blooms that lower dissolved oxygen at night, and two small fish kills in "
    "the summer of 2024 coincided with the lowest oxygen readings of the whole program.",
]
CH4 = [
    "The council should fund a diversion and treatment unit at the Willow Street drain before the summer of "
    "2026. Of all the measures we examined, this one would remove the largest share of bacteria for the "
    "money spent.",
    "Beach advisories should be issued automatically after any rain event of more than twenty millimetres "
    "and kept in place for forty-eight hours, without waiting for laboratory results. Our data show that "
    "this simple rule would have caught nine out of ten unsafe days.",
    "The county should work with farmers along the two creeks to plant buffer strips and to time "
    "fertiliser use away from the spring rains. The volunteer monitoring at the pier should continue, with "
    "modest support from the council for equipment and training.",
]
APPX = [
    "Bacteria were measured as enterococci using the membrane filtration method, with results reported as "
    "colony forming units per one hundred millilitres. Nutrients were measured by standard colorimetric "
    "methods on filtered samples within forty-eight hours of collection.",
    "Dissolved oxygen and temperature were measured in the field with a calibrated optical probe, at half a "
    "metre below the surface and at half a metre above the bottom. Readings were taken at least ten metres "
    "away from the boat to avoid disturbance of the water.",
]

# variant c: a chapter's last sentence continues after a removed foldout page
SPLIT_HEAD = ("Station locations, depths and the dates of every rain event sampled during the program are "
              "shown in")
SPLIT_TAIL = ("the tables of Appendix A, together with the laboratory detection limits and the codes used for "
              "samples that could not be analysed.")


class Doc:
    def __init__(self, path, notice, notice_style):
        self.c = canvas.Canvas(str(path), pagesize=letter)
        self.c.setTitle(BOOK)
        self.c.setAuthor("Office of Environmental Monitoring")
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.c.setProducer("Microsoft\u00ae Word for Microsoft 365")
        self.page = 0
        self.notice = notice
        self.notice_style = notice_style
        self.chapter = ""
        self.y = None

    def start_page(self, furniture=True):
        self.page += 1
        if furniture and self.page > 2:
            c = self.c
            c.setFont("Sans", 8.5)
            if self.page % 2 == 0:
                c.drawString(LM, H - 46, BOOK)
            else:
                c.drawRightString(W - RM, H - 46, self.chapter)
            c.setLineWidth(.4)
            c.line(LM, H - 51, W - RM, H - 51)
            c.setFont("Sans", 9)
            c.drawCentredString(W / 2, 40, str(self.page))
        self.y = H - TOP - 20

    def end_page(self):
        self.c.showPage()

    def heading(self, text, size=18):
        self.c.setFont("SansB", size)
        self.c.drawString(LM, self.y - size, text)
        self.y -= size + 26

    def para(self, text, first=True, last=True):
        lines = simpleSplit(text, "Serif", SIZE, BODY_W)
        self.c.setFont("Serif", SIZE)
        for i, line in enumerate(lines):
            if self.y < BOTTOM + LEAD:
                raise RuntimeError("page overflow: " + text[:40])
            self.c.drawString(LM, self.y - SIZE, line)
            self.y -= LEAD
        if last:
            self.y -= 8

    def blank_verso(self):
        assert self.page % 2 == 1, "blank page must be a verso"
        self.start_page(furniture=self.page >= 2)
        c = self.c
        style = self.notice_style
        if style == "top":
            c.setFont("SerifI", 11)
            c.drawCentredString(W / 2, H - TOP - 60, self.notice)
        elif style == "caps":
            c.setFont("SansB", 11)
            c.drawCentredString(W / 2, H / 2, self.notice)
        else:
            c.setFont("SerifI", 11)
            c.drawCentredString(W / 2, H / 2, self.notice)
        self.end_page()

    def divider(self, word, sub):
        self.page += 1
        c = self.c
        c.setFont("SansB", 30)
        c.drawCentredString(W / 2, H / 2 + 20, word)
        c.setFont("Sans", 16)
        c.drawCentredString(W / 2, H / 2 - 16, sub)
        self.end_page()


def build(stem, notice, style, split=False):
    path = HERE / f"{stem}.pdf"
    d = Doc(path, notice, style)
    units, headings = [], []

    def head(text):
        units.append(text)
        headings.append(text)
        d.heading(text)

    # 1 title page
    d.start_page(furniture=False)
    c = d.c
    c.setFont("SansB", 28)
    c.drawCentredString(W / 2, H - 260, BOOK)
    c.setFont("Sans", 16)
    c.drawCentredString(W / 2, H - 300, "Final Report")
    c.setFont("Serif", 13)
    c.drawCentredString(W / 2, H - 420, "Prepared by the Office of Environmental Monitoring")
    c.drawCentredString(W / 2, H - 440, "March 2025")
    d.end_page()
    title_units = [BOOK, "Final Report", "Prepared by the Office of Environmental Monitoring", "March 2025"]
    d.blank_verso()                                   # 2

    d.chapter = "Executive Summary"
    d.start_page(); head("Executive Summary")         # 3
    for p in EXEC:
        units.append(p); d.para(p)
    d.end_page()
    d.blank_verso()                                   # 4

    d.chapter = "Chapter 1: Introduction"
    d.start_page(); head("Chapter 1: Introduction")   # 5
    for p in CH1[:4]:
        units.append(p); d.para(p)
    d.end_page()
    d.start_page()                                    # 6 (verso, text)
    units.append(CH1[4]); d.para(CH1[4])
    d.end_page()

    d.chapter = "Chapter 2: Sampling Methods"
    d.start_page(); head("Chapter 2: Sampling Methods")  # 7
    for p in CH2:
        units.append(p); d.para(p)
    if split:
        d.para(SPLIT_HEAD)
    d.end_page()
    if split:
        d.blank_verso()                               # 8 (the foldout was removed)
        d.chapter = "Chapter 2: Sampling Methods"
        d.start_page()                                # 9
        d.para(SPLIT_TAIL)
        units.append(SPLIT_HEAD + " " + SPLIT_TAIL)
        d.end_page()
        d.blank_verso()                               # 10
    else:
        d.blank_verso()                               # 8

    d.divider("PART TWO", "Findings and Recommendations")
    units += ["PART TWO", "Findings and Recommendations"]
    headings.append("PART TWO")
    d.blank_verso()

    d.chapter = "Chapter 3: Results"
    d.start_page(); head("Chapter 3: Results")
    for p in CH3:
        units.append(p); d.para(p)
    d.end_page()
    d.blank_verso()

    d.chapter = "Chapter 4: Recommendations"
    d.start_page(); head("Chapter 4: Recommendations")
    for p in CH4:
        units.append(p); d.para(p)
    d.end_page()
    d.blank_verso()

    d.chapter = "Appendix A: Laboratory Methods"
    d.start_page(); head("Appendix A: Laboratory Methods")
    for p in APPX:
        units.append(p); d.para(p)
    d.end_page()
    d.blank_verso()
    d.c.save()
    truth = {"title_units": title_units, "units": units, "headings": headings, "notice": notice,
             "furniture": [BOOK], "pages": d.page}
    (HERE / f"{stem}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    print(path.name, d.page, "pages")


build("a_mixed_notice", "This page intentionally left blank.", "centre")
build("b_caps_notice", "THIS PAGE INTENTIONALLY LEFT BLANK", "caps")
build("c_bracket_notice", "[This page is intentionally blank]", "top", split=True)
