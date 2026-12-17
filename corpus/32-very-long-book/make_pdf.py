"""Generate a very long native-text novel (trade paperback, 5.5x8.5in) for case 32.

Realistic e-book/print-ready layout as produced by Word/InDesign exports:
  - title page, copyright page, dedication, multi-page Contents with dot leaders
  - four PART divider pages, many chapters, each opening on a new page with a
    "CHAPTER N" label + title, first paragraph unindented
  - running heads: verso = folio left + author name centred,
                   recto = current chapter title centred + folio right
    (no running head on chapter openers; there the folio is centred at the foot)
  - justified body text that flows across pages (paragraphs split at page ends),
    dialogue with curly quotes, em dashes, italic ship names, scene breaks "* * *"

Usage: make_pdf.py OUT.pdf TRUTH.json.gz [--chapters 64] [--words 5200] [--seed 32] [--recto-book-title]
  the_salt_road.pdf  = default (recto heads = chapter title; the committed case)
  runs/var_b.pdf     = --recto-book-title (control: every running head constant)
The truth file lists, per chapter, the heading and every body paragraph in order.
"""
from __future__ import annotations

import argparse
import gzip
import json
import random

from reportlab.lib.pagesizes import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT_DIR = "/usr/share/fonts/truetype/liberation/"
for name, file in (("Serif", "LiberationSerif-Regular.ttf"), ("Serif-It", "LiberationSerif-Italic.ttf"),
                   ("Serif-Bd", "LiberationSerif-Bold.ttf")):
    pdfmetrics.registerFont(TTFont(name, FONT_DIR + file))

W, H = 5.5 * inch, 8.5 * inch
INNER, OUTER, TOP, BOTTOM = 0.8 * inch, 0.65 * inch, 0.8 * inch, 0.75 * inch
SIZE, LEAD = 10.5, 13.6
TITLE = "The Salt Road"
RECTO_BOOK_TITLE = False  # variant b: constant book title in recto heads
AUTHOR = "Margaret Ashby"

NAMES = ["Mara", "Tobias", "Captain Osei", "Elin", "Old Harrow", "Jonah", "Mrs. Calloway", "Ruth", "Ansel",
         "the ferryman", "Dr. Whitcombe", "Ilse", "the harbourmaster", "Peregrine", "Nell"]
SHIPS = ["Marguerite", "Black Gannet", "Saint Brendan", "Halcyon", "Lady of Kells"]
PLACES = ["the salt flats", "Greyhaven", "the lower quay", "the chapel on the cliff", "the customs house",
          "the old ropewalk", "Fenwick Marsh", "the lighthouse at Corran Head", "the market square",
          "the drowned orchard", "the north road", "the tide mill"]
VERBS = ["watched", "remembered", "carried", "followed", "studied", "folded", "mended", "counted", "buried",
         "searched", "opened", "ignored", "measured", "answered", "lifted", "unwrapped", "considered", "traced"]
OBJECTS = ["the lantern", "a bundle of letters", "the broken compass", "her father's ledger", "the brass key",
           "a coil of tarred rope", "the harbour charts", "a loaf of black bread", "the parish register",
           "his sodden coat", "the map of the estuary", "a cracked teacup", "the oilskin packet",
           "the last of the candles", "a pair of mended nets", "the silver locket"]
ADVERBS = ["slowly", "without a word", "as the tide turned", "in the grey light before dawn",
           "while the wind rose", "with exaggerated care", "for the third time that evening",
           "before anyone could stop her", "as if it might shatter", "long after the bells had stopped",
           "under the dripping eaves", "until the fire burned low"]
CLAUSES = ["the gulls wheeled above the mudflats", "nobody in the village spoke of the wreck",
           "the smell of brine hung over every street", "the rain had not let up for nine days",
           "the old men at the tavern pretended not to notice", "the river ran brown with the spring floods",
           "the lamps along the quay guttered one by one", "the church clock struck the half hour",
           "a dog barked somewhere beyond the dunes", "the fog rolled in from the estuary",
           "the fishing boats lay idle on the shingle", "the ledger's figures refused to balance"]
SAYINGS = ["I told you the road would flood", "We can't stay here another night",
           "Whose idea was it to come back", "You never said she had a brother",
           "The tide waits for nobody, least of all you", "Give me the key and go home",
           "There's a light on the water again", "I've seen that ship before",
           "Nobody leaves Greyhaven without paying", "Then we'll go at first light",
           "Do you think he knew all along", "Keep your voice down"]
TITLES = ["The Salt Road", "A Letter from Corran Head", "The Ferryman's Debt", "Low Water", "The Ropewalk",
          "What the Gulls Saw", "The Customs House", "Candles in the Chapel", "Fenwick Marsh", "The Black Gannet",
          "Nine Days of Rain", "The Locket", "A Map of the Estuary", "The Harbourmaster's Wife", "Spring Tide",
          "The Drowned Orchard", "Lanterns", "The North Road", "An Accounting", "The Tide Mill", "Shingle",
          "Mrs. Calloway Remembers", "The Brass Key", "Fog", "A Wedding at Greyhaven", "The Parish Register",
          "Oilskin", "Dr. Whitcombe's Visit", "The Night Crossing", "Wreckage", "The Second Letter",
          "Ilse Alone", "Bells", "The Ledger", "High Water", "The Market Square", "Peregrine",
          "A Cracked Teacup", "The Light on the Water", "Kells", "The Mended Nets", "Corran Head Again",
          "The Inquest", "Black Bread", "Tarred Rope", "The Chapel on the Cliff", "Ebb", "A Small Fire",
          "The Compass", "Nell's Story", "The Last Candle", "The Storm", "Salt and Iron", "Homecoming",
          "The Estuary", "After the Flood", "The Silver Locket", "Turning Tide", "The Long Night",
          "Morning at the Quay", "The Ledger Balanced", "Departures", "The Road Out", "Coda"]
NUMBER_WORDS = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven",
                "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]
PARTS = [("Part One", "Low Water"), ("Part Two", "The Narrows"), ("Part Three", "Spring Tide"),
         ("Part Four", "The Salt Road")]


def number_word(n: int) -> str:
    if n < 20:
        return NUMBER_WORDS[n - 1]
    return TENS[n // 10] + ("-" + NUMBER_WORDS[n % 10 - 1].lower() if n % 10 else "")


def sentence(rng: random.Random) -> str:
    kind = rng.random()
    if kind < .35:
        s = f"{rng.choice(NAMES)} {rng.choice(VERBS)} {rng.choice(OBJECTS)} {rng.choice(ADVERBS)}"
    elif kind < .55:
        s = f"Outside, {rng.choice(CLAUSES)}, and {rng.choice(NAMES)} {rng.choice(VERBS)} {rng.choice(OBJECTS)}"
    elif kind < .7:
        s = (f"By the time {rng.choice(NAMES)} reached {rng.choice(PLACES)}, {rng.choice(CLAUSES)}"
             f" \u2014 or so it seemed")
    elif kind < .82:
        s = f"It was the {rng.choice(SHIPS)}\x01 that {rng.choice(NAMES)} remembered {rng.choice(ADVERBS)}"
    elif kind < .9:
        s = f"Somewhere near {rng.choice(PLACES)}, {rng.choice(CLAUSES)}"
    else:
        s = f"{rng.choice(NAMES)} thought about {rng.choice(PLACES)} and about {rng.choice(OBJECTS)}"
    s = s[0].upper() + s[1:]
    return s + rng.choice([".", ".", ".", ".", "!", "?" if s.startswith("By") else "."])


def paragraph(rng: random.Random) -> str:
    if rng.random() < .28:
        speaker = rng.choice(NAMES)
        said = rng.choice(SAYINGS)
        tail = "" if rng.random() < .5 else " " + sentence(rng)
        return f"\u201c{said},\u201d {speaker} said.{tail}"
    return " ".join(sentence(rng) for _ in range(rng.randint(2, 9)))


def build_text(chapters: int, words: int, seed: int) -> dict:
    rng = random.Random(seed)
    book = {"title": TITLE, "author": AUTHOR, "chapters": []}
    for n in range(1, chapters + 1):
        paras, count = [], 0
        target = int(words * rng.uniform(.7, 1.3))
        while count < target:
            if paras and rng.random() < .04:
                paras.append("* * *")
                continue
            p = paragraph(rng)
            paras.append(p)
            count += len(p.split())
        book["chapters"].append({"number": n, "label": f"Chapter {number_word(n)}",
                                 "title": TITLES[(n - 1) % len(TITLES)], "paragraphs": paras})
    return book


class Book:
    def __init__(self, path: str):
        self.c = canvas.Canvas(path, pagesize=(W, H), pageCompression=1)
        self.c.setTitle(TITLE)
        self.c.setAuthor(AUTHOR)
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.c.setProducer("Microsoft\u00ae Word for Microsoft 365")
        self.page = 1  # printed folio of the page being drawn
        self.y = None
        self.running = None  # chapter title for recto heads, None = no head on this page
        self.opener = False
        self.page_starts: list[int] = []

    # --- page furniture -------------------------------------------------
    def left_x(self):
        return INNER if self.page % 2 else OUTER

    def text_width(self):
        return W - INNER - OUTER

    def finish_page(self, folio=True):
        c = self.c
        if folio:
            c.setFont("Serif", 8.5)
            if self.opener or self.running is None:
                c.drawCentredString(W / 2, BOTTOM - 26, str(self.page))
            elif self.page % 2 == 0:  # verso: folio left, author centred
                c.drawString(OUTER, H - TOP + 26, str(self.page))
                c.drawCentredString(W / 2, H - TOP + 26, AUTHOR.upper())
            else:  # recto: chapter title (or constant book title) centred, folio right
                c.drawCentredString(W / 2, H - TOP + 26, TITLE.upper() if RECTO_BOOK_TITLE else self.running)
                c.drawRightString(W - OUTER, H - TOP + 26, str(self.page))
        c.showPage()
        self.page += 1
        self.opener = False
        self.y = H - TOP

    def new_page_if_needed(self, lines=1):
        if self.y - lines * LEAD < BOTTOM:
            self.finish_page()

    # --- text -------------------------------------------------------------
    def tokens(self, text: str, italic=False):
        out = []
        for word in text.split(" "):
            ital = italic
            if "\x01" in word:  # ship name marker: italicise the preceding ship words
                word = word.replace("\x01", "")
                ital = True
            out.append([word, "Serif-It" if ital else "Serif"])
        # italicise whole ship names
        joined = text
        for ship in SHIPS:
            if ship + "\x01" in joined:
                parts = ship.split()
                for i in range(len(out) - len(parts) + 1):
                    if [t[0].rstrip("\x01") for t in out[i:i + len(parts)]] == parts and out[i + len(parts) - 1][1] == "Serif-It":
                        for t in out[i:i + len(parts)]:
                            t[1] = "Serif-It"
        return out

    def lines_of(self, tokens, width, indent):
        lines, cur, cur_w = [], [], indent
        space = pdfmetrics.stringWidth(" ", "Serif", SIZE)
        for word, font in tokens:
            w = pdfmetrics.stringWidth(word, font, SIZE)
            if cur and cur_w + space + w > width:
                lines.append((cur, cur_w))
                cur, cur_w = [], 0
            cur_w += (space if cur else 0) + w
            cur.append((word, font))
        if cur:
            lines.append((cur, cur_w))
        return lines

    def body(self, text: str, indent=True, italic=False, centred=False):
        width = self.text_width()
        ind = 1.4 * SIZE if indent else 0
        lines = self.lines_of(self.tokens(text, italic), width, ind)
        space = pdfmetrics.stringWidth(" ", "Serif", SIZE)
        for n, (words, natural) in enumerate(lines):
            self.new_page_if_needed()
            self.y -= LEAD
            t = self.c.beginText()
            last = n == len(lines) - 1
            x = self.left_x() + (ind if n == 0 else 0)
            if centred:
                x = self.left_x() + (width - natural) / 2
            t.setTextOrigin(x, self.y)
            gaps = len(words) - 1
            avail = width - (ind if n == 0 else 0)
            ws = 0 if (last or centred or gaps == 0) else (avail - natural + (ind if n == 0 else 0)) / gaps
            t.setWordSpace(ws)
            for i, (word, font) in enumerate(words):
                t.setFont(font, SIZE)
                t.textOut(word + (" " if i < len(words) - 1 else ""))
            self.c.drawText(t)

    def chapter(self, ch: dict):
        if self.y != H - TOP:
            self.finish_page()
        self.page_starts.append(self.page)
        self.opener = True
        self.running = ch["title"]
        c = self.c
        c.setFont("Serif", 10)
        label = ch["label"].upper()
        track = 2.2  # letter-spaced label (character spacing, Tc)
        lw = pdfmetrics.stringWidth(label, "Serif", 10) + track * (len(label) - 1)
        t = c.beginText(W / 2 - lw / 2, H - TOP - 90)
        t.setFont("Serif", 10)
        t.setCharSpace(track)
        t.textOut(label)
        t.setCharSpace(0)  # Tc persists in the graphics state: reset it
        c.drawText(t)
        c.setFont("Serif-Bd", 17)
        c.drawCentredString(W / 2, H - TOP - 118, ch["title"])
        self.y = H - TOP - 150
        first = True
        for p in ch["paragraphs"]:
            if p == "* * *":
                self.new_page_if_needed(3)
                self.y -= LEAD * .5
                self.body("*   *   *", indent=False, centred=True)
                self.y -= LEAD * .5
                first = True
                continue
            self.body(p, indent=not first)
            first = False

    def blank_or_simple(self, lines: list[tuple[str, str, float, float]], folio=False):
        for text, font, size, y in lines:
            self.c.setFont(font, size)
            self.c.drawCentredString(W / 2, y, text)
        self.running = None
        self.finish_page(folio=folio)


def make(out: str, truth: str, chapters: int, words: int, seed: int) -> None:
    text = build_text(chapters, words, seed)
    # Pass 1 lays out without contents to learn chapter page numbers.
    starts = None
    for _ in range(2):
        b = Book(out)
        b.y = H - TOP
        b.blank_or_simple([(TITLE.upper(), "Serif-Bd", 26, H * .62), (AUTHOR, "Serif", 14, H * .62 - 40)])
        b.blank_or_simple([("Copyright \u00a9 2019 by Margaret Ashby. All rights reserved.", "Serif", 8, H * .3),
                           ("No part of this book may be reproduced without written permission.", "Serif", 8, H * .3 - 12),
                           ("This is a work of fiction. Any resemblance to persons living or dead is coincidental.",
                            "Serif", 8, H * .3 - 24),
                           ("First edition. Printed in Great Britain.", "Serif", 8, H * .3 - 36)])
        b.blank_or_simple([("For my mother, who taught me to read the tides.", "Serif-It", 11, H * .65)])
        # Contents (several pages, dot leaders, folios)
        b.running = None
        b.c.setFont("Serif-Bd", 14)
        b.c.drawCentredString(W / 2, H - TOP - 20, "Contents")
        b.y = H - TOP - 50
        part_at = {1 + i * chapters // 4: PARTS[i] for i in range(4)}
        for i, ch in enumerate(text["chapters"]):
            if i + 1 in part_at:
                b.new_page_if_needed(2)
                b.y -= LEAD * 1.4
                b.c.setFont("Serif-Bd", 9.5)
                b.c.drawString(b.left_x(), b.y, f"{part_at[i + 1][0].upper()}: {part_at[i + 1][1].upper()}")
            b.new_page_if_needed()
            b.y -= LEAD
            folio = str(starts[i]) if starts else "000"
            b.c.setFont("Serif", 9.5)
            left = f"{i + 1}.  {ch['title']}"
            b.c.drawString(b.left_x() + 8, b.y, left)
            b.c.drawRightString(b.left_x() + b.text_width(), b.y, folio)
            lw = pdfmetrics.stringWidth(left, "Serif", 9.5)
            fw = pdfmetrics.stringWidth(folio, "Serif", 9.5)
            dots = int((b.text_width() - 8 - lw - fw - 12) / pdfmetrics.stringWidth(". ", "Serif", 9.5))
            b.c.drawRightString(b.left_x() + b.text_width() - fw - 6, b.y, ". " * max(dots, 0))
        b.finish_page(folio=False)
        if b.page % 2 == 0:
            b.blank_or_simple([])
        for i, ch in enumerate(text["chapters"]):
            if i + 1 in part_at:
                if b.y != H - TOP:
                    b.finish_page()
                if b.page % 2 == 0:
                    b.blank_or_simple([])
                label, name = part_at[i + 1]
                b.blank_or_simple([(label.upper(), "Serif", 12, H * .6), (name, "Serif-Bd", 20, H * .6 - 30)])
                b.blank_or_simple([])
            b.chapter(ch)
        b.finish_page()
        b.blank_or_simple([("THE END", "Serif-Bd", 12, H * .55)])
        b.blank_or_simple([("About the Author", "Serif-Bd", 12, H - TOP - 20),
                           ("Margaret Ashby grew up on the Norfolk coast and now lives in Edinburgh.", "Serif", 9.5,
                            H - TOP - 50),
                           ("The Salt Road is her third novel.", "Serif", 9.5, H - TOP - 63)])
        starts = b.page_starts
    b.c.save()
    with gzip.open(truth, "wt", encoding="utf-8") as fh:
        for ch in text["chapters"]:
            ch["paragraphs"] = [p.replace("\x01", "") for p in ch["paragraphs"]]
        json.dump({**text, "parts": PARTS, "chapter_pages": starts, "pages": b.page - 1}, fh, ensure_ascii=False)
    print(f"{out}: {b.page - 1} pages, {sum(len(c['paragraphs']) for c in text['chapters'])} paragraphs, "
          f"{sum(len(p.split()) for c in text['chapters'] for p in c['paragraphs'])} words")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("truth")
    ap.add_argument("--chapters", type=int, default=64)
    ap.add_argument("--words", type=int, default=5200)
    ap.add_argument("--seed", type=int, default=32)
    ap.add_argument("--recto-book-title", action="store_true",
                    help="variant b: recto heads print the book title instead of the chapter title")
    a = ap.parse_args()
    RECTO_BOOK_TITLE = a.recto_book_title
    make(a.out, a.truth, a.chapters, a.words, a.seed)
