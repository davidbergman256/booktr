"""Generator for 37-already-czech (synthetic, deterministic).

var_a.pdf  A Czech short-story booklet as Word "Save as PDF" would make it:
           A4, Liberation Serif (Times New Roman metrics), embedded subset with
           ToUnicode, Czech typography (NBSP after one-letter prepositions,
           „…“ quotes, en-dash dialogue), a numbered footnote. Entirely Czech.
var_b.pdf  A bilingual (parallel) edition: each Czech page of the original is
           followed by a page with its English translation (Czech/English
           facing pages). Mixed Czech/English pages.
var_c.pdf  The same Czech stories as var_a, but preceded by an English
           publisher's preface and followed by an English afterword (a Czech
           book in an English-language series).

Each variant also writes var_X.json: {"units": [...], "czech": [...], "english": [...]}
listing the visible headings/paragraphs in reading order.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
pdfmetrics.registerFont(TTFont("TNR", str(FONTS / "LiberationSerif-Regular.ttf")))
pdfmetrics.registerFont(TTFont("TNR-B", str(FONTS / "LiberationSerif-Bold.ttf")))
pdfmetrics.registerFont(TTFont("TNR-I", str(FONTS / "LiberationSerif-Italic.ttf")))

NBSP = "\u00a0"

TITLE = "Zahrada za starým mlýnem"
SUBTITLE = "Povídky z Vysočiny"

CZ = [
    ("Kapitola první: Návrat", [
        "Když se Tomáš po dvaceti letech vrátil do rodné vesnice, nepoznal ani cestu k mlýnu. "
        "Tam, kde dřív stály staré lípy, se teď táhla nová silnice a u ní řada bílých domků. "
        "Zastavil se na mostě, opřel se o zábradlí a dlouho se díval do řeky. Voda byla stejně "
        "tmavá a studená jako tenkrát, když do ní jako kluk házel kamínky a počítal, kolikrát "
        "odskočí od hladiny.",
        "Na druhém břehu sekal trávu starý muž v klobouku. Tomáš ho poznal až podle hlasu, když "
        "na něj zavolal: „To jsi ty, Tomáši? No to se podívejme, kdo se nám to vrátil!“ Byl to "
        "pan Kratochvíl, soused, který mu kdysi spravoval kolo a učil ho chytat ryby. Teď mu bylo "
        "přes osmdesát, ale ruce měl pořád silné a oči jasné.",
        "„Myslel jsem, že by tu už nikdo nebyl,“ řekl Tomáš, když přešel most. „Celou cestu jsem "
        "přemýšlel, jestli má vůbec smysl sem jezdit.“ Starý muž se usmál, opřel kosu o plot a "
        "pozval ho dál. V kuchyni to vonělo kmínem a čerstvým chlebem, jako by se čas zastavil.",
    ]),
    ("Kapitola druhá: Mlýn", [
        "Mlýn stál na konci vesnice, schovaný za hradbou olší. Kolo se už dávno netočilo a "
        "střecha se na jedné straně propadla. Přesto do něj Tomáš vešel s podivným pocitem, že "
        "ho tu někdo čeká. Na trámech visely pavučiny, v rohu ležely rozbité pytle a podlaha "
        "vrzala pod každým krokem.",
        "Za mlýnem byla zahrada, o které mu vyprávěla babička. Říkala, že v ní roste jabloň, "
        "kterou zasadil jeho praděda v den, kdy skončila válka. Tomáš si to nepamatoval, ale "
        "když prošel brankou, uviděl ji hned: starý, pokroucený strom, obsypaný drobnými červenými "
        "jablky. Na kmeni byl vyrytý letopočet 1945 a pod ním dvě písmena.",
        "Sedl si do trávy pod jabloň a poprvé po letech necítil spěch. Slyšel jen šumění řeky a "
        "vzdálené hlasy dětí od návsi. Napadlo ho, že by mohl zůstat déle, než plánoval. Možná do "
        "podzimu, možná až do zimy. Nikdo na něj v Praze nečekal a práce mohla počkat.",
    ]),
    ("Kapitola třetí: Dopis", [
        "Večer mu pan Kratochvíl přinesl zažloutlou obálku. „Tohle tu nechala tvoje babička,“ "
        "řekl tiše. „Prosila mě, abych ti to dal, až se jednou vrátíš. Čekal jsem na to dvanáct "
        "let.“ Na obálce stálo jen Tomášovo jméno, napsané úhledným písmem, které znal z dopisů "
        "posílaných k narozeninám.",
        "Tomáš obálku dlouho držel v ruce, než ji otevřel. Uvnitř byl list papíru a malý klíč. "
        "Babička psala, že mlýn i zahrada patří jemu a že klíč odemyká truhlu na půdě. „Neprodávej "
        "to,“ stálo na konci dopisu, „dokud nezjistíš, co v té truhle je. Pak se rozhodni sám.“",
        "Té noci nemohl usnout. Ležel v podkroví u souseda, poslouchal, jak vítr hýbe okenicí, a "
        "přemýšlel o tom, co by v truhle mohlo být. Ráno se rozhodl, že na půdu půjde hned po "
        "snídani, i kdyby měl celý den uklízet staré harampádí a odklízet suť.",
    ]),
]

EN = [
    ("Chapter One: The Return", [
        "When Tomas came back to his native village after twenty years, he did not even recognize "
        "the road to the mill. Where the old lime trees had once stood there was now a new road and "
        "a row of white houses beside it. He stopped on the bridge, leaned on the railing and looked "
        "down into the river for a long time. The water was as dark and cold as it had been when he "
        "threw pebbles into it as a boy and counted how many times they skipped.",
        "On the other bank an old man in a hat was mowing the grass. Tomas only knew him by his "
        "voice when he called out: \u201cIs that you, Tomas? Well, look at that, who has come back "
        "to us!\u201d It was Mr Kratochvil, the neighbour who had once mended his bicycle and taught "
        "him how to catch fish. He was now over eighty, but his hands were still strong and his eyes "
        "were clear.",
        "\u201cI thought there would be nobody here any more,\u201d said Tomas when he had crossed "
        "the bridge. \u201cAll the way here I was wondering whether there was any point in coming.\u201d "
        "The old man smiled, leaned the scythe against the fence and invited him in. The kitchen "
        "smelled of caraway and fresh bread, as if time had stood still.",
    ]),
    ("Chapter Two: The Mill", [
        "The mill stood at the end of the village, hidden behind a wall of alders. The wheel had "
        "not turned for years and the roof had fallen in on one side. Even so, Tomas went in with the "
        "strange feeling that someone was waiting for him there. Cobwebs hung from the beams, torn "
        "sacks lay in the corner and the floor creaked under every step.",
        "Behind the mill was the garden his grandmother had told him about. She used to say that an "
        "apple tree grew there which his great-grandfather had planted on the day the war ended. "
        "Tomas did not remember it, but when he walked through the gate he saw it at once: an old, "
        "twisted tree covered with small red apples. The year 1945 was carved into the trunk, and "
        "below it two letters.",
        "He sat down in the grass under the apple tree and for the first time in years he felt no "
        "hurry. He could hear only the murmur of the river and the distant voices of children from "
        "the village green. It occurred to him that he could stay longer than he had planned. "
        "Perhaps until the autumn, perhaps until the winter. Nobody was waiting for him in Prague "
        "and the work could wait.",
    ]),
    ("Chapter Three: The Letter", [
        "In the evening Mr Kratochvil brought him a yellowed envelope. \u201cYour grandmother left "
        "this here,\u201d he said quietly. \u201cShe asked me to give it to you when you came back one "
        "day. I have been waiting for that for twelve years.\u201d On the envelope there was only "
        "Tomas\u2019s name, written in the neat hand he knew from the letters she used to send for his "
        "birthdays.",
        "Tomas held the envelope in his hand for a long time before he opened it. Inside there was a "
        "sheet of paper and a small key. His grandmother wrote that the mill and the garden belonged "
        "to him and that the key would open the chest in the attic. \u201cDo not sell it,\u201d the "
        "letter said at the end, \u201cuntil you find out what is in that chest. Then decide for "
        "yourself.\u201d",
        "That night he could not sleep. He lay in the attic room at the neighbour\u2019s house, "
        "listened to the wind moving the shutter, and wondered what could be in the chest. In the "
        "morning he decided that he would go up to the attic straight after breakfast, even if he "
        "had to spend the whole day clearing away old junk and rubble.",
    ]),
]

PREFACE = ("A Note from the Publisher", [
    "This volume belongs to our series of contemporary Central European fiction, in which we print "
    "the stories in the language in which they were written. The author grew up in the hills of the "
    "Bohemian-Moravian Highlands, and the three linked stories that follow draw on the life of the "
    "villages there in the years after the fall of communism. We have kept the original spelling "
    "and the author's own punctuation throughout.",
    "Readers who are learning the language will find that the stories are told in a plain and "
    "direct style, with short scenes and a great deal of dialogue. A full English translation is "
    "in preparation and will be published by us next year, together with a short glossary of "
    "the regional words that appear in the text.",
])
AFTERWORD = ("Afterword", [
    "The mill described in these stories is not an invention. It still stands at the edge of a "
    "small village near the town of Pelhrimov, although the wheel was taken away in the sixties and "
    "the building has been empty for most of the time since then. When the author visited it again "
    "while she was writing the book, she found that the apple tree in the garden was still bearing "
    "fruit, and she has told us that the letters carved into its trunk are real as well.",
    "We would like to thank the regional museum for the photographs which helped us with the cover, "
    "and the many readers who wrote to us after the first edition and asked when the stories would "
    "be available in English. We hope that this edition will bring them to a wider audience.",
])

FOOTNOTE_CZ = "Kmín se na Vysočině přidával do chleba i do polévek; o tom se zmiňuje už Jan Neruda."


def nbsp(text: str) -> str:
    """Word's Czech autocorrect: no one-letter preposition/conjunction at a line end."""
    import re
    return re.sub(r"(?<![\w])([vkszaiouVKSZAIOU]) ", lambda m: m.group(1) + NBSP, text)


def styles():
    body = ParagraphStyle("body", fontName="TNR", fontSize=12, leading=16.5, alignment=TA_JUSTIFY,
                          firstLineIndent=0.75 * cm, spaceAfter=7)
    head = ParagraphStyle("head", fontName="TNR-B", fontSize=16, leading=20, spaceBefore=6, spaceAfter=14)
    title = ParagraphStyle("title", fontName="TNR-B", fontSize=26, leading=32, alignment=TA_CENTER)
    sub = ParagraphStyle("sub", fontName="TNR-I", fontSize=15, leading=20, alignment=TA_CENTER)
    note = ParagraphStyle("note", fontName="TNR", fontSize=9.5, leading=12)
    return body, head, title, sub, note


def esc(t: str) -> str:
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def chapter_flow(story, flow, units, lang_list, footnote=False):
    body, head, *_ = styles()
    heading, paras = story
    flow.append(Paragraph(esc(heading), head))
    units.append(heading)
    lang_list.append(heading)
    for i, p in enumerate(paras):
        text = nbsp(p) if lang_list is not None and footnote is not None else p
        shown = esc(text)
        if footnote and i == 0:
            shown += '<super>1</super>'
        flow.append(Paragraph(shown, body))
        units.append(text)
        lang_list.append(text)


def footer(note_text):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFont("TNR", 10)
        canvas.drawCentredString(A4[0] / 2, 1.4 * cm, str(doc.page))
        if note_text and doc.page == note_text[0]:
            canvas.setLineWidth(0.5)
            canvas.line(2.5 * cm, 3.1 * cm, 7.5 * cm, 3.1 * cm)
            canvas.setFont("TNR", 9.5)
            canvas.drawString(2.5 * cm, 2.6 * cm, "1")
            canvas.drawString(2.8 * cm, 2.6 * cm, note_text[1])
        canvas.restoreState()
    return draw


def build(name: str, kind: str) -> None:
    body, head, title, sub, note = styles()
    units: list[str] = []
    czech: list[str] = []
    english: list[str] = []
    flow = [Spacer(1, 6 * cm), Paragraph(TITLE, title), Spacer(1, 0.6 * cm), Paragraph(SUBTITLE, sub)]
    units += [TITLE, SUBTITLE]
    czech += [TITLE, SUBTITLE]
    if kind == "bilingual":
        flow += [Spacer(1, 0.4 * cm), Paragraph("The Garden behind the Old Mill \u2013 Czech and English", sub)]
        units.append("The Garden behind the Old Mill \u2013 Czech and English")
        english.append(units[-1])
    flow.append(PageBreak())
    note_text = None
    if kind == "preface":
        chapter_flow(PREFACE, flow, units, english, footnote=None)
        flow.append(PageBreak())
    for i, story in enumerate(CZ):
        chapter_flow(story, flow, units, czech, footnote=(i == 0 and kind == "czech"))
        flow.append(PageBreak())
        if kind == "bilingual":
            chapter_flow(EN[i], flow, units, english, footnote=None)
            flow.append(PageBreak())
    if kind == "preface":
        chapter_flow(AFTERWORD, flow, units, english, footnote=None)
    if kind == "czech":
        note_text = (2, FOOTNOTE_CZ)
        units.append(FOOTNOTE_CZ)
        czech.append(FOOTNOTE_CZ)
    if isinstance(flow[-1], PageBreak):
        flow.pop()
    out = HERE / f"{name}.pdf"
    doc = SimpleDocTemplate(str(out), pagesize=A4, leftMargin=2.5 * cm, rightMargin=2.5 * cm,
                            topMargin=2.5 * cm, bottomMargin=3.5 * cm, title=TITLE, author="Marie Dvořáková",
                            creator="Microsoft® Word pro Microsoft 365", producer="Microsoft® Word pro Microsoft 365",
                            lang="cs-CZ")
    doc.build(flow, onFirstPage=footer(None), onLaterPages=footer(note_text))
    (HERE / f"{name}.json").write_text(json.dumps({"units": units, "czech": czech, "english": english},
                                                  ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    which = sys.argv[1:] or ["a", "b", "c"]
    for w in which:
        build(f"var_{w}", {"a": "czech", "b": "bilingual", "c": "preface"}[w])
