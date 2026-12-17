"""Generate FA15 roman-folio front-matter book variants (synthetic, deterministic).

A 5.5 x 8.5 in trade paperback reprint ("The Salt Roads", essays): title leaf,
copyright, dedication, blank, contents, epigraph, then PREFACE (vii-x) and
INTRODUCTION (xi-xiv) paged in lowercase roman numerals, then five chapters
paged 1..N in arabic. Paragraphs run on across page turns (mid-sentence).

Variants (python make_pdf.py a|b|c):
  a  front matter running heads put the roman folio in the outer corner and the
     section name centred on the same baseline ("viii   PREFACE   ");
     section openers carry a drop folio bottom centre. Main matter running heads
     "12  THE SALT ROADS" / "THE HARBOUR WALL  13".
  b  front matter: folio alone in the top outer corner (no head text), close
     above the text block (Word-style header 0.5 in, text at 0.85 in).
  c  like a, but the roman folio is set in small caps letterspaced ("x i i"),
     as old typesetting/InDesign tracking does, and preface signature in caps.

Writes var_<v>.pdf and var_<v>.json (units in reading order, folios).
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("Serif", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Serif-Bold", FONTS + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Serif-Italic", FONTS + "LiberationSerif-Italic.ttf"))

W, H = 396.0, 612.0
INNER, OUTER = 54.0, 45.0
BODY, LEAD = 11.0, 14.0
TOP_BASE = 66.0          # first body baseline from the top
BOTTOM_BASE = H - 58.0   # last body baseline allowed (from top)

SENTENCES = """The harbour wall at Mousehole was built of granite blocks that the sea had rounded like loaves.
Every morning the women carried baskets of pilchards down the slipway before the light had properly come.
My grandfather kept a ledger of every boat that left the cove, and he wrote the weather in the margin.
In winter the gales came out of the south-west and lifted the spray clean over the chapel roof.
Nobody in the village could remember a year when the fish had failed entirely, though some years came close.
The coastguard cottages stood in a white row above the beach, each with a flagstaff and a brass telescope.
Children learned to read the tide before they learned to read the hymn numbers on the chapel board.
The old road to Penzance followed the cliff until a landslip in eighteen ninety carried half of it away.
A man who owned a share in a seine net was counted wealthy, even if he owned nothing else at all.
The huers stood on the headland with a white cloth and shouted when the shoals turned the water dark.
Salt was brought in by the cartload from the merchants at Newlyn and stored in the cellars under the lofts.
Strangers who came to paint the harbour were tolerated, but they were never told where the best fish lay.
The lifeboat was launched eleven times in the winter of my seventh year, and twice it did not come back whole.
In the summer evenings the men mended nets on the quay and argued about the price of tin.
My mother said that the sea took one son from every family, and she said it as plainly as a fact of arithmetic.
The chapel was full on Sunday mornings, but the public house was fuller on Saturday nights.
When the railway reached Penzance the fish could be in London by breakfast, and everything changed.
There were still men alive who remembered the wreckers, though none of them would admit to being one.
The cliffs between Lamorna and Porthcurno are cut by narrow valleys where the streams run down to the sea.
Smugglers used those valleys for two centuries, and the customs men knew most of the paths by name.
I have walked the coast path in every season, and I have never walked it twice in the same weather.
The granite here is older than anything else in England, and it shows its age in a hundred grey faces.
A fishing family measured its fortunes by the season, never by the year, and never by the decade.
The pier at Newlyn was lengthened twice in my lifetime, and both times the sea pulled part of it back.
Old Mrs Trewin kept the post office and knew the contents of every letter before it was opened.
The boats were painted in the colours of their owners, so that a man could be known from a mile away.
On calm nights the lights of the luggers lay along the bay like a second village floating on the water.
Some of the essays that follow were first written as letters to a friend who had never seen the sea.
I have corrected a number of small errors of fact that readers were kind enough to point out to me.
The reader who wants a guidebook will be disappointed, for this is a book about people rather than places.
Much of what I describe has already vanished, and the rest is vanishing faster than I can write it down.
The pilchard trade collapsed within a single generation, and with it went the huers, the cellars and the seines.
Visitors now arrive by motor car in such numbers that the narrow streets are blocked every August afternoon.
I owe a great debt to the men of the cove who answered my questions with patience and some amusement.
The tin mines inland emptied their workers onto the boats whenever the price of ore fell.
A good skipper could smell a change in the weather an hour before the glass began to drop.
The women of the village did as much work as the men, and they did it without the consolation of the public house.
Every cottage had a Bible, a barometer and a photograph of someone lost at sea.
The language of the coast was full of words that would puzzle a man from Exeter, let alone one from London.
Some of those words survive only in the names of rocks and coves, and soon they will survive nowhere else.
When I was a boy the harbour was so full of boats that a man could cross it without wetting his feet.
The bells of Lyonesse are said to ring beneath the waves on still nights, though I have never heard them.
The fishermen did not believe the story, but none of them would go out on the night it was supposed to happen.
Many of the cellars have been turned into studios, and the smell of fish has given way to the smell of paint.
I make no claim to be a historian, and the dates in these pages should be checked against better authorities.
The headland above the cove was once covered in gorse that burned yellow from February until June.
Each chapter of this book may be read on its own, though they were written to follow one another.
The sea wall was finally raised after the great storm, but by then most of the old boats were gone.
A Cornish fisherman would sooner lend you his wife than his knife, or so the saying went in my youth.
It is a strange thing to write about a place while it is still changing under one's hand.
The ships that passed the Lizard on their way up the Channel were counted by the boys from the cliff top.
Our school master taught us geography from the masts and flags of those ships rather than from any book.
The weather glass in the harbour master's window was consulted more often than the clock on the church tower.""".split("\n")

TITLE = "THE SALT ROADS"
CHAPTERS = ["The Harbour Wall", "Seines and Huers", "The Lifeboat", "Wreckers and Customs Men", "The Last Season"]
ROMAN = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii", "xiii", "xiv", "xv", "xvi",
         "xvii", "xviii", "xix", "xx", "xxi", "xxii", "xxiii", "xxiv"]


def paragraphs(rng, count, lo=4, hi=7):
    return [" ".join(rng.sample(SENTENCES, rng.randint(lo, hi))) for _ in range(count)]


class Book:
    def __init__(self, path, variant):
        self.c = canvas.Canvas(str(path), pagesize=(W, H))
        self.c.setTitle("")  # many reprints carry no /Title
        self.c.setAuthor("")
        self.variant = variant
        self.page = 0       # physical page count
        self.units: list[str] = []
        self.folios: list[str] = []
        self.y = None
        self.section = None  # (roman?, start_number, head text)
        self.folio = None
        self.opener = False

    # -- geometry
    def recto(self):
        return self.page % 2 == 1  # physical page 1 is a recto

    def left(self):
        return INNER if self.recto() else OUTER

    def right(self):
        return W - (OUTER if self.recto() else INNER)

    def text(self, x, ytop, s, font="Serif", size=BODY, align="left", tracking=0.0):
        c = self.c
        width = pdfmetrics.stringWidth(s, font, size) + tracking * max(len(s) - 1, 0)
        if align == "center":
            x = x - width / 2
        elif align == "right":
            x = x - width
        t = c.beginText(x, H - ytop)
        t.setFont(font, size)
        t.setCharSpace(tracking)  # Tc persists across BT/ET: always set it
        t.textOut(s)
        c.drawText(t)

    # -- pages
    def new_page(self, head=True):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.y = TOP_BASE
        if self.folio is not None:
            self.folio += 1
        self.opener = not head
        if head and self.section:
            self.draw_head()

    def folio_text(self):
        roman, _ = self.section[0], None
        return ROMAN[self.folio - 1] if roman else str(self.folio)

    def draw_head(self):
        roman, head = self.section
        f = self.folio_text()
        self.folios.append(f)
        v = self.variant
        if roman and v == "b":
            # Word-style header: page number alone in the outer corner.
            x, al = (self.right(), "right") if self.recto() else (self.left(), "left")
            self.text(x, 40, f, size=10, align=al)
            return
        track = 1.2 if (roman and v == "c") else 0.0
        if self.recto():
            self.text(self.right(), 38, f, size=9.5, align="right", tracking=track)
        else:
            self.text(self.left(), 38, f, size=9.5, align="left", tracking=track)
        mid = (self.left() + self.right()) / 2
        self.text(mid, 38, head.upper(), size=8.5, align="center", tracking=0.7)

    def drop_folio(self):
        f = self.folio_text()
        self.folios.append(f)
        self.text(W / 2, H - 34, f, size=9.5, align="center")

    def finish_page(self):
        if self.opener and self.section:
            self.drop_folio()

    def flow(self, paras, indent_first=False):
        for i, para in enumerate(paras):
            self.units.append(para)
            words = para.split()
            first = True
            while words:
                indent = 14.0 if (first and (i or indent_first)) else 0.0
                width = self.right() - self.left() - indent
                line = []
                while words and pdfmetrics.stringWidth(" ".join(line + [words[0]]), "Serif", BODY) <= width:
                    line.append(words.pop(0))
                if self.y > BOTTOM_BASE:
                    self.finish_page()
                    self.new_page()
                self.text(self.left() + indent, self.y, " ".join(line))
                self.y += LEAD
                first = False

    def heading(self, s, size=15, font="Serif-Bold", gap=28):
        self.units.append(s)
        self.text((self.left() + self.right()) / 2, self.y, s, font=font, size=size, align="center")
        self.y += gap

    def save(self):
        self.finish_page()
        self.c.showPage()
        self.c.save()


def build(variant: str):
    rng = random.Random(1534 + ord(variant))
    pdf = HERE / f"var_{variant}.pdf"
    b = Book(pdf, variant)
    # i: title leaf
    b.new_page(head=False)
    b.text(W / 2, 190, TITLE, font="Serif-Bold", size=24, align="center")
    b.text(W / 2, 222, "Essays on the Cornish Coast", font="Serif-Italic", size=14, align="center")
    b.text(W / 2, 330, "ROBERT HALLORAN", size=12, align="center", tracking=1.5)
    b.text(W / 2, 520, "Pendower Press", size=10, align="center")
    b.units += [TITLE, "Essays on the Cornish Coast", "ROBERT HALLORAN"]
    # ii: copyright
    b.new_page(head=False)
    copy = ["First published 1934", "Second impression 1936", "Reprinted with corrections 1951",
            "Printed in Great Britain by the Pendower Press, Truro"]
    for n, s in enumerate(copy):
        b.text(b.left(), 470 + n * 12, s, size=8.5)
    # iii: dedication
    b.new_page(head=False)
    b.text(W / 2, 200, "For Margaret,", font="Serif-Italic", size=11, align="center")
    b.text(W / 2, 214, "who kept the lamp lit", font="Serif-Italic", size=11, align="center")
    # iv: blank
    b.new_page(head=False)
    # v: contents
    b.section, b.folio = (True, "Contents"), 4
    b.new_page(head=False)
    b.y = 110
    b.heading("CONTENTS", size=13, font="Serif", gap=36)
    entries = [("Preface", "vii"), ("Introduction", "xi")]
    page_guess = [1, 7, 13, 19, 25]
    entries += [(f"{r}.  {t}", str(p)) for r, t, p in zip(["I", "II", "III", "IV", "V"], CHAPTERS, page_guess)]
    for name, num in entries:
        b.text(b.left() + 10, b.y, name, size=10.5)
        b.text(b.right() - 10, b.y, num, size=10.5, align="right")
        b.y += 20
    b.finish_page()
    # vi: epigraph (no folio)
    b.section = None
    b.new_page(head=False)
    b.folio = 6
    b.text(W / 2, 200, "\u201cThe sea has never been friendly to man.", font="Serif-Italic", size=10.5, align="center")
    b.text(W / 2, 214, "At most it has been the accomplice", font="Serif-Italic", size=10.5, align="center")
    b.text(W / 2, 228, "of human restlessness.\u201d", font="Serif-Italic", size=10.5, align="center")
    b.text(W / 2 + 60, 250, "\u2014 Joseph Conrad", size=10, align="center")
    # vii-x: preface; xi-xiv: introduction
    for name, count, sig in [("Preface", 11, True), ("Introduction", 13, False)]:
        b.section = (True, name)
        b.new_page(head=False)
        b.y = 150
        b.heading(name.upper(), size=13, font="Serif", gap=34)
        b.flow(paragraphs(rng, count))
        if sig:
            b.y += 8
            s1 = "R. H." if variant != "c" else "ROBERT HALLORAN"
            b.text(b.right(), b.y, s1, size=BODY, align="right")
            b.text(b.left(), b.y + 16, "Mousehole, Cornwall", font="Serif-Italic", size=10)
            b.text(b.left(), b.y + 30, "March 1934", font="Serif-Italic", size=10)
            b.units += [s1, "Mousehole, Cornwall", "March 1934"]
        b.finish_page()
        b.opener = False
        # next section starts on a recto
        if b.page % 2 == 1:
            b.section = None
            b.new_page(head=False)
    # main matter
    b.folio = 0
    for n, (roman, title) in enumerate(zip(["I", "II", "III", "IV", "V"], CHAPTERS)):
        b.section = (False, title)
        b.new_page(head=False)
        b.folio = b.folio or 1
        b.y = 140
        b.heading(f"CHAPTER {roman}", size=11, font="Serif", gap=22)
        b.heading(title, size=16)
        b.flow(paragraphs(rng, 12))
        b.finish_page()
        b.opener = False
    b.save()
    Path(HERE / f"var_{variant}.json").write_text(json.dumps({"units": b.units, "folios": b.folios},
                                                             ensure_ascii=False, indent=1), "utf-8")
    print(pdf, b.page, "pages")


if __name__ == "__main__":
    for v in sys.argv[1:] or ["a", "b", "c"]:
        build(v)
