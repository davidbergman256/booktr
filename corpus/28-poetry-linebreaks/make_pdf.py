"""Generate the 28-poetry-linebreaks corpus PDFs (synthetic, deterministic).

A small poetry collection, "The Salt Road" by a fictional poet, typeset the
way real collections are:
  * centered title page and a centered two-line italic dedication;
  * centered poem titles (bold, or all caps in the trade layout);
  * stanzas separated by one blank line, every verse line its own printed
    line (short lines, lines without end punctuation, lowercase lines);
  * significant indentation: a staircase poem (indent levels 0/1/2) and a
    ballad whose even lines are indented;
  * a sequence with centered lowercase roman section numbers (i, ii, iii);
  * a one-line ALL-CAPS stanza and a one-word line ("Wait.");
  * a sonnet whose single stanza runs across a page break mid-sentence;
  * folios at the page foot.

var_a: Word "Save as PDF" look -- Letter, 1in margins, 12pt Liberation Serif
       (Times New Roman metrics), poems flush with the left margin,
       indentation by 0.5in tabs, 14pt bold centered titles.
var_b: trade paperback (6x9in) look -- 11pt body, every poem block
       optically centered on the page (its own left edge), titles in 11pt
       bold capitals, italic running header with the book title.

Each variant also writes var_X.json with the ground truth (every printed unit
with its kind, poem, stanza and indent level).

Usage: toolsvenv/bin/python make_pdf.py
"""
from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
for name, file in [("Serif", "LiberationSerif-Regular.ttf"), ("Serif-Bold", "LiberationSerif-Bold.ttf"),
                   ("Serif-Italic", "LiberationSerif-Italic.ttf")]:
    pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))

# Poems: (title, epigraph-or-None, sections). A section is (marker-or-None, stanzas);
# a stanza is a list of (indent_level, text).
POEMS = [
    ("Low Tide at Saltmarsh", None, [(None, [
        [(0, "The water leaves the way a guest does,"), (0, "slowly, then all at once,"),
         (0, "and the mud lies open like a ledger"), (0, "no one wanted to read.")],
        [(0, "Gulls write their small accounts"), (0, "in the margins of the channel."),
         (0, "My father taught me every name"), (0, "for what the tide forgets.")],
        [(0, "Now I say them to the wind:"), (0, "sandwort, glasswort, sea lavender,"),
         (0, "the samphire green as a rumour,"), (0, "the crab that will not stay.")],
    ])]),
    ("Inventory", None, [(None, [
        [(0, "one kettle"), (1, "chipped at the spout"), (2, "still singing"),
         (0, "two coats on the hook"), (1, "his and the one"), (2, "I wear to feel him")],
        [(0, "a drawer of keys"), (1, "to doors"), (2, "that are someone else's now")],
        [(0, "NOTHING ELSE TO DECLARE")],
    ])]),
    ("What the Heron Said", None, [(None, [
        [(0, "I asked the heron by the weir"), (1, "why she should stand so still."),
         (0, "She said, the river brings me all"), (1, "I need, and always will.")],
        [(0, "I asked the heron at the ford"), (1, "why she should never sing."),
         (0, "She said, the silence is a song"), (1, "for those who wait for spring.")],
        [(0, "I asked the heron in the reeds"), (1, "why she should live alone."),
         (0, "She lifted once, and took the light,"), (1, "and left me with a stone.")],
    ])]),
    ("Three Small Weathers", None, [
        ("i", [[(0, "Fog on the harbour:"), (0, "the boats are rumours"), (0, "of boats.")]]),
        ("ii", [[(0, "Rain all night."), (0, "The gutter rehearses"), (0, "its one word.")]]),
        ("iii", [[(0, "After the storm"), (0, "a single gull"), (0, "standing on its shadow.")]]),
    ]),
    ("Sonnet for a Drowned Bell", None, [(None, [
        [(0, "They say a bell went down off Carrow Head"),
         (0, "the winter that the chapel roof gave way,"),
         (0, "and on still nights it rings beneath the bay"),
         (0, "for every sailor that the sea has wed."),
         (0, "I never heard it, though I lay in bed"),
         (0, "and listened till the windows turned to grey;"),
         (0, "I heard the shingle and the drag of spray,"),
         (0, "the clock, my mother breathing, nothing said."),
         (0, "But once, at forty, rowing out alone,"),
         (0, "beyond the point where the last buoy swings,"),
         (0, "I felt a hum come up through wood and bone,"),
         (0, "the kind of sound a body knows, not hears,"),
         (0, "and rowed back in, and did not count the years,"),
         (0, "and have not been afraid of quiet things.")],
    ])]),
    ("Instructions for the Lamp", None, [(None, [
        [(0, "Trim the wick."), (0, "Wipe the glass."), (0, "Wait.")],
        [(0, "When the dark comes,"), (0, "and it will,"), (0, "do not argue with it.")],
        [(0, "Light the lamp."), (0, "Tell no one."), (0, "That is all.")],
    ])]),
]

FRONT = ["The Salt Road", "Poems", "Margaret Ellery Vance"]
DEDICATION = ["for my mother,", "who kept the lamp lit"]


def build(variant: str) -> None:
    if variant == "a":
        size = letter
        body, lead, title_size, tab = 12, 14, 14, 36
        margin_l, margin_t, margin_b = 72, 72, 72
        caps_titles, header = False, False
    else:
        size = (432, 648)
        body, lead, title_size, tab = 11, 13.5, 11, 22
        margin_l, margin_t, margin_b = 54, 66, 60
        caps_titles, header = True, True
    width, height = size
    pdf_path = HERE / f"var_{variant}.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=size)
    c.setTitle("The Salt Road")
    c.setAuthor("Margaret Ellery Vance")
    c.setCreator("Microsoft Word" if variant == "a" else "Adobe InDesign 18.0")
    units: list[dict] = []
    page_no = [0]

    def finish_page(folio=True):
        page_no[0] += 1
        if folio:
            c.setFont("Serif", body - 1)
            c.drawCentredString(width / 2, margin_b - 30, str(page_no[0]))
        if header and folio:
            c.setFont("Serif-Italic", body - 2)
            c.drawCentredString(width / 2, height - margin_t + 30, "The Salt Road")
        c.showPage()

    # Title page
    c.setFont("Serif-Bold", 28)
    c.drawCentredString(width / 2, height * .62, FRONT[0])
    c.setFont("Serif-Italic", 16)
    c.drawCentredString(width / 2, height * .62 - 40, FRONT[1])
    c.setFont("Serif", 14)
    c.drawCentredString(width / 2, height * .62 - 110, FRONT[2])
    units += [{"kind": "front", "text": t} for t in FRONT]
    finish_page(folio=False)
    # Dedication page
    c.setFont("Serif-Italic", body)
    y = height * .66
    for t in DEDICATION:
        c.drawCentredString(width / 2, y, t)
        units.append({"kind": "dedication", "text": t})
        y -= lead
    finish_page(folio=False)

    y = height - margin_t
    for p_index, (title, _epigraph, sections) in enumerate(POEMS):
        lines_needed = 3 + sum(len(st) + 1 for _, sts in sections for st in sts) + 2 * len(sections)
        # Start each poem on the page if the title and first stanza fit; the
        # sonnet is deliberately allowed to break across the page.
        first = len(sections[0][1][0])
        if y - (3 + min(first, 9)) * lead < margin_b:
            finish_page()
            y = height - margin_t
        disp_title = title.upper() if caps_titles else title
        c.setFont("Serif-Bold", title_size)
        c.drawCentredString(width / 2, y, disp_title)
        units.append({"kind": "title", "text": title, "poem": p_index})
        y -= lead * 2.4
        all_lines = [t for _, sts in sections for st in sts for t in st]
        widest = max(pdfmetrics.stringWidth(t, "Serif", body) + lvl * tab for lvl, t in all_lines)
        left = (width - widest) / 2 if variant == "b" else margin_l
        for s_index, (marker, stanzas) in enumerate(sections):
            if marker:
                c.setFont("Serif", body)
                c.drawCentredString(width / 2, y, marker)
                units.append({"kind": "section", "text": marker, "poem": p_index})
                y -= lead * 1.6
            for st_index, stanza in enumerate(stanzas):
                for l_index, (lvl, text) in enumerate(stanza):
                    if y < margin_b:
                        finish_page()
                        y = height - margin_t
                    c.setFont("Serif", body)
                    c.drawString(left + lvl * tab, y, text)
                    units.append({"kind": "line", "text": text, "poem": p_index, "section": s_index,
                                  "stanza": st_index, "line": l_index, "indent": lvl})
                    y -= lead
                y -= lead  # blank line between stanzas
            y -= lead * .4
        y -= lead * 1.5
    finish_page()
    c.save()
    (HERE / f"var_{variant}.json").write_text(json.dumps({"units": units}, indent=1, ensure_ascii=False) + "\n",
                                              "utf-8")


if __name__ == "__main__":
    for v in ("a", "b"):
        build(v)
