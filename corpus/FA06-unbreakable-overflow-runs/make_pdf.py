"""Generate the FA06-unbreakable-overflow-runs PDFs (run with the tools venv).

var_a: "Reading Early Manuscripts" course reader, Word Save-as-PDF style, A4,
       Liberation Serif 11 pt.  Each lesson quotes a line of a manuscript in
       scriptio continua (no spaces): Greek uncial (Codex Sinaiticus, John 1:1),
       Old Church Slavonic Cyrillic, Armenian erkatagir, Georgian (mkhedruli transcription), and a Latin
       control line.  Every quotation fills ONE source line (DejaVu Serif 9 pt,
       ~430-440 pt wide) and is far wider than BookTr's A4/14 pt measure.
       The exercise sheet ends with full-measure underscore answer lines.
var_b: the same reader with only the Greek and Cyrillic lessons.
var_c: workbook page only: answer lines (82 underscores) and "Name:____" form
       rows -- runs with no letters, which publication.audit ignores, so an
       overflow there is clipped silently.
Ground truth (paragraph texts and the exact runs) is written to var_X.json.
"""
import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
pdfmetrics.registerFont(TTFont("TNR", "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("TNRB", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("DJV", "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"))

W, H = A4
LM, RM, TOP, BOT = 72, 72, 72, 72
MEASURE = W - LM - RM
SIZE, LEAD = 11, 14.2
QSIZE = 9  # manuscript transcriptions are set in smaller type

RUNS = {
    "greek": "ΕΝΑΡΧΗΗΝΟΛΟΓΟΣΚΑΙΟΛΟΓΟΣΗΝΠΡΟΣΤΟΝΘΝΚΑΙΘΣΗΝΟΛΟΓΟΣΟΥΤΟΣΗΝΕΝΑΡΧΗΠΡΟΣΤΟΝΘΝΠΑΝΤΑΔΙΑΥΤΟΥΕΓΕΝΕΤΟ",
    "slavonic": "ВЪНАЧАЛѢБѢСЛОВОИСЛОВОБѢОТЪБАИБЪБѢСЛОВОСЕБѢИСКОНИКЪБОУВЬСЯТѢМЬБЫШЯИБЕЗЬНЕГОНИЧЬТОЖЕБЫСТЬ",
    "armenian": "ԻՍԿԶԲԱՆԷՐԲԱՆԵՒԲԱՆՆԷՐԱՌԱԾՆԱՅԵՒԱՍՏՈՒԱԾԷՐԲԱՆՆԱՅՆԷՐԻՍԿԶԲԱՆԱՌԱԾՆԱՅԱՄԵՆԱՅՆԻՆՉՆՈՎԱԻԵՂԵՒ",
    "georgian": "პირველითგანიყოსიტყუაჲდასიტყუაჲიგიიყოღმრთისათანადაღმერთიიყოსიტყუაჲიგიესეიყოპირველითგანღმრთისათანა",
    "latin": "INPRINCIPIOERATVERBVMETVERBVMERATAPVDDEVMETDEVSERATVERBVMHOCERATINPRINCIPIOAPVDDEVM",
}

LESSONS = {
    "greek": ("Lesson 1: Greek Uncials",
              ["The oldest complete copies of the Greek New Testament were written in uncial letters, "
               "capitals of roughly equal height, with no spaces between the words and almost no punctuation. "
               "Scribes called this continuous writing, and modern scholars use the Latin phrase scriptio continua.",
               "Read the following line from the opening of the Gospel of John as it appears in Codex Sinaiticus. "
               "Notice the contracted sacred names, which the scribe marked with a line above the letters:"],
              ["Begin by finding the article, then the verb. Once you can see the words, the line reads "
               "\"In the beginning was the Word, and the Word was with God.\" Most students need several "
               "attempts before the divisions become obvious, so do not be discouraged."]),
    "slavonic": ("Lesson 2: Old Church Slavonic",
                 ["Early Slavonic manuscripts followed the Greek habit. The Cyrillic letters below come from a "
                  "Gospel lectionary, and they include the letter yat, which has no modern Russian equivalent.",
                  "Copy the line carefully before you try to divide it into words:"],
                 ["The abbreviation for God uses only two letters under a curved title mark. Look for it near "
                  "the middle of the line."]),
    "armenian": ("Lesson 3: Armenian Erkatagir",
                 ["Armenian scribes wrote the round, upright erkatagir script without word division until the "
                  "twelfth century. The same verse is shown here:"],
                 ["Compare the length of the Armenian line with the Greek one. Why might a translator choose a "
                  "longer phrase for the opening words?"]),
    "georgian": ("Lesson 4: Georgian",
                 ["Georgian ecclesiastical manuscripts used the nuskhuri hand. Our transcription gives the verse in "
                  "modern mkhedruli letters but keeps the scribe's continuous line:"],
                 ["Our transcription keeps the letters exactly as written. Do not add modern punctuation."]),
    "latin": ("Lesson 5: Latin Capitals",
              ["Roman inscriptions sometimes separated words with small dots, but book hands in late antiquity "
               "usually did not. Here is the opening of John in a Latin uncial copy:"],
              ["Latin is the easiest of the five to divide, because the endings of the words are familiar."]),
}


def wrap(text, font, size, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if pdfmetrics.stringWidth(t, font, size) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class Doc:
    def __init__(self, path, title):
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle(title)
        self.c.setAuthor("Dept. of Classics")
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.c.setProducer("Microsoft\u00ae Word for Microsoft 365")
        self.page = 1
        self.y = H - TOP
        self.paras = []

    def newpage(self):
        self.c.setFont("TNR", 10)
        self.c.drawCentredString(W / 2, 40, str(self.page))
        self.c.showPage()
        self.page += 1
        self.y = H - TOP

    def need(self, h):
        if self.y - h < BOT:
            self.newpage()

    def heading(self, text, size=15):
        self.need(3 * LEAD)
        self.y -= 10
        self.c.setFont("TNRB", size)
        self.c.drawString(LM, self.y, text)
        self.y -= size * 1.6
        self.paras.append({"kind": "heading", "text": text})

    def para(self, text, indent=18):
        out, rest = [], text.split()
        first = True
        cur = ""
        for w in rest:
            avail = MEASURE - (indent if first else 0)
            t = (cur + " " + w).strip()
            if pdfmetrics.stringWidth(t, "TNR", SIZE) <= avail:
                cur = t
            else:
                out.append((first, cur, avail))
                first, cur = False, w
        out.append((first, cur, None))
        for i, (isfirst, line, avail) in enumerate(out):
            self.need(LEAD)
            x = LM + (indent if isfirst else 0)
            self.c.setFont("TNR", SIZE)
            self.c.drawString(x, self.y, line)  # left-aligned, like Word's default
            self.y -= LEAD
        self.y -= 4
        self.paras.append({"kind": "para", "text": text})

    def run_line(self, run, font="DJV", indent=12, label=None, size=SIZE, trim=False):
        self.need(2 * LEAD)
        if trim:  # as much of the manuscript line as fits the measure
            while pdfmetrics.stringWidth(run, font, size) > MEASURE - indent:
                run = run[:-1]
        self.y -= 4
        x = LM + indent
        if label:
            self.c.setFont("TNR", SIZE)
            self.c.drawString(x, self.y, label)
            x += pdfmetrics.stringWidth(label + " ", "TNR", SIZE)
        self.c.setFont(font, size)
        self.c.drawString(x, self.y, run)
        width = pdfmetrics.stringWidth(run, font, size)
        assert x + width <= W - RM + 0.5, (run[:20], x + width)
        self.y -= LEAD + 8
        self.paras.append({"kind": "run", "text": (label + " " if label else "") + run, "run": run,
                           "width_pt": round(width, 1)})


def answer_lines(doc, n):
    run = "_" * 82
    for i in range(n):
        doc.run_line(run, font="TNR", indent=0)


def reader(path, lessons):
    d = Doc(path, "Reading Early Manuscripts")
    d.c.setFont("TNRB", 24)
    d.c.drawCentredString(W / 2, H - 260, "Reading Early Manuscripts")
    d.c.setFont("TNR", 14)
    d.c.drawCentredString(W / 2, H - 295, "A Course Reader in Scriptio Continua")
    d.c.drawCentredString(W / 2, H - 325, "Department of Classics, Spring Term")
    d.paras += [{"kind": "title", "text": "Reading Early Manuscripts"},
                {"kind": "para", "text": "A Course Reader in Scriptio Continua"},
                {"kind": "para", "text": "Department of Classics, Spring Term"}]
    d.newpage()
    d.heading("Introduction")
    d.para("Ancient readers did not expect a page to tell them where one word ended and the next began. "
           "They read aloud, slowly, and they learned to hear the divisions that the page did not show. "
           "This reader gives you a short line from five manuscript traditions so that you can practise the same skill.")
    d.para("Each quotation is printed exactly as the scribe wrote it, on a single line, without spaces. "
           "Please do not reformat the quotations when you copy them into your notebook, because the length "
           "of the line is part of the evidence.")
    for key in lessons:
        title, before, after = LESSONS[key]
        d.heading(title)
        for t in before:
            d.para(t)
        d.run_line(RUNS[key], size=QSIZE, trim=True)
        for t in after:
            d.para(t)
    d.heading("Exercise Sheet")
    d.para("Divide the Greek line from Lesson 1 into words and write your answer on the lines below. "
           "Use one line for each clause.")
    answer_lines(d, 3)
    d.para("Now write a literal English translation of the same line.")
    answer_lines(d, 2)
    d.newpage()
    d.c.save()
    return d.paras


def workbook(path):
    d = Doc(path, "Reading Early Manuscripts: Workbook")
    d.heading("Workbook: Week Three")
    d.para("Complete this sheet before the seminar. Write clearly, because the sheets are scanned and shared "
           "with your study group.")
    for label in ("Name:", "Student number:", "Seminar group:"):
        run = "_" * int((MEASURE - pdfmetrics.stringWidth(label + " ", "TNR", SIZE)) / pdfmetrics.stringWidth("_", "TNR", SIZE))
        d.run_line(run, font="TNR", indent=0, label=label)
    d.heading("Question 1", size=13)
    d.para("Which three habits of ancient scribes make a manuscript hard to read today? Give one example of each.")
    answer_lines(d, 4)
    d.heading("Question 2", size=13)
    d.para("Explain in your own words why scribes saved space on the page. Think about the cost of parchment "
           "and the time it took to prepare a single quire.")
    answer_lines(d, 4)
    d.heading("Question 3", size=13)
    d.para("Choose one of the five lines in the reader and describe how you found the first word.")
    answer_lines(d, 4)
    d.newpage()
    d.c.save()
    return d.paras


if __name__ == "__main__":
    variants = {
        "var_a": lambda p: reader(p, ["greek", "slavonic", "armenian", "georgian", "latin"]),
        "var_b": lambda p: reader(p, ["greek", "slavonic"]),
        "var_c": workbook,
    }
    for name, make in variants.items():
        paras = make(HERE / f"{name}.pdf")
        (HERE / f"{name}.json").write_text(json.dumps({"paragraphs": paras}, ensure_ascii=False, indent=1), "utf-8")
        print(name, [p.get("width_pt") for p in paras if p["kind"] == "run"])
