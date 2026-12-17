"""Generate the 36-dropcaps-letterspacing corpus PDFs (synthetic, deterministic).

A short novella exported from a word processor / DTP layout in classic
book typography:
  * letter-spaced (tracked) chapter labels "C H A P T E R  O N E" drawn with
    character spacing (Tc) and a plain word space -- no extra space glyphs;
  * the book title on the half-title page tracked the same way;
  * chapter subtitles and the opening words of each chapter in faux small
    caps (uppercase glyphs at 80 % size, text layer is uppercase);
  * a three-line DROP CAP opening each chapter: the first letter is a separate
    ~50 pt text object whose baseline sits on the third body line; lines 1-3
    are indented to clear it. For "The" the rest of the word follows without
    a space; for the article "A" the text layer has a real space glyph.

Variants:
  var_a.pdf  drop cap + small-caps lead-in + tracked chapter labels
  var_b.pdf  like var_a, but the drop cap is a two-line cap and the tracked
             label is also used as a running header on every page
  var_c.pdf  like var_a plus a tracked pull-quote paragraph mid chapter
             (letter-spaced body text, Tc=2.2), a drop cap on every
             section break (after a "* * *" ornament) and the tracked
             running header of var_b (the case file)

Usage: python make_pdf.py   (writes var_*.pdf and var_*.json next to itself)
"""
from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("TimesNewRomanPSMT", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("TimesNewRomanPS-BoldMT", FONTS + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("TimesNewRomanPS-ItalicMT", FONTS + "LiberationSerif-Italic.ttf"))
R, B, I = "TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT", "TimesNewRomanPS-ItalicMT"

W, H = letter
LEFT, RIGHT, TOP = 90, W - 90, 90
BODY, LEAD = 11.5, 15.5
TITLE = "The Keeper's Daughter"

CHAPTERS = [
    {
        "label": "CHAPTER ONE",
        "subtitle": "The Lamp Room",
        "lead": "The", "smallcaps": "lamp had",
        "paragraphs": [
            "The lamp had been lit at dusk for one hundred and twelve years, and in all that time nobody "
            "in the Hale family had ever let it go dark. My grandfather wound the clockwork every four "
            "hours, my father trimmed the wicks before breakfast, and by the winter I turned eleven the "
            "brass handle of the winding crank fitted my own hand as if it had been made for it.",
            "Mother did not like the tower. She said the stairs were too narrow for a woman carrying a "
            "basket and too steep for a child carrying a lantern, and she counted every step aloud on the "
            "nights she climbed up with our supper, as though the number might change if she stopped "
            "paying attention to it.",
            "There were one hundred and forty steps. I know because I counted them with her, and because "
            "on the night of the great storm I counted them again, alone, in the dark, with the glass "
            "of the lantern cracked and the rain coming sideways through the broken window.",
            "Nobody on the mainland believed afterwards that a girl had kept the light burning by herself. "
            "The newspaper in Port Ellery printed that my father had done it, although he was lying in the "
            "cottage below with a broken leg and a fever, and the inspector who came in the spring asked "
            "me three times whether I was sure I had not dreamed the whole night.",
        ],
    },
    {
        "label": "CHAPTER TWO",
        "subtitle": "Salt Letters",
        "lead": "A", "smallcaps": "gale blew",
        "paragraphs": [
            "A gale blew for nine days at the end of that October, and no boat could cross the sound. We "
            "lived on salted herring and the last of the potatoes, and every evening my mother wrote a "
            "letter to her sister in Bristol that she knew she could not post until the weather turned.",
            "She kept the letters in a biscuit tin on the dresser. When the supply boat finally came, the "
            "tin held eleven envelopes, each one dated, each one beginning with the same sentence about "
            "the wind, as if she wanted her sister to understand how long a single storm could last.",
            "Years later my aunt gave the letters back to me, tied with green ribbon. Reading them, I "
            "learned that my mother had been afraid of the sea every single day she lived beside it, and "
            "that she had never once said so to my father or to me.",
        ],
    },
    {
        "label": "CHAPTER THREE",
        "subtitle": "The Inspector",
        "lead": "On", "smallcaps": "the first",
        "paragraphs": [
            "On the first fine morning of April the inspector arrived with a leather case of instruments "
            "and a list of questions written in very small handwriting. He measured the lens, the oil, the "
            "height of the gallery rail, and finally me, as though I were another piece of equipment that "
            "had to be entered into his report.",
            "He stayed for two nights. On the second evening he climbed the tower with me and watched me "
            "wind the clockwork, and when I had finished he wrote something in his notebook, closed it, "
            "and said only that the light was the best kept on the whole of the western coast.",
        ],
    },
]


def width(text, font, size, tc=0.0):
    return pdfmetrics.stringWidth(text, font, size) + tc * len(text)


def wrap(words, font, size, first_width, other_width):
    lines, current = [], ""
    limit = first_width
    for word in words:
        trial = (current + " " + word) if current else word
        if width(trial, font, size) <= limit or not current:
            current = trial
        else:
            lines.append(current)
            current, limit = word, other_width
    if current:
        lines.append(current)
    return lines


class Book:
    def __init__(self, path: Path, variant: str):
        self.c = canvas.Canvas(str(path), pagesize=letter, pageCompression=1)
        self.c.setTitle(TITLE)
        self.c.setAuthor("Margaret Hale")
        self.c.setCreator("Microsoft\u00ae Word for Microsoft 365")
        self.c.setProducer("Microsoft\u00ae Word for Microsoft 365")
        self.variant = variant
        self.page = 0
        self.y = 0.0

    def text(self, x, y, s, font, size, tc=0.0):
        t = self.c.beginText(x, y)
        t.setFont(font, size)
        t.setCharSpace(tc)  # Tc is graphics state: reset it for untracked runs
        t.textOut(s)
        self.c.drawText(t)

    def tracked_centered(self, y, s, font, size, tc):
        # Tracking adds space after every glyph; centre on the visible ink.
        w = width(s, font, size, tc) - tc
        self.text((W - w) / 2, y, s, font, size, tc)

    def smallcaps(self, x, y, s, size, font=R):
        """Faux small caps: capitals at full size, lowercase as capitals at 80 %."""
        for ch in s:
            small = ch.islower()
            glyph = ch.upper()
            sz = size * .8 if small else size
            self.text(x, y, glyph, font, sz)
            x += width(glyph, font, sz)
        return x

    def new_page(self, header=True):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.y = H - TOP
        if header and self.page > 1:
            if self.variant in "bc":
                self.tracked_centered(H - 50, TITLE.upper(), R, 8, 2.4)
            else:
                self.text(LEFT, H - 50, TITLE, I, 9)
            self.text(W / 2 - 3, 40, str(self.page), R, 10)

    def need(self, height):
        if self.y - height < 70:
            self.new_page()

    def paragraph(self, text, indent=True, tc=0.0, size=BODY, font=R):
        words = text.split()
        first = (RIGHT - LEFT) - (18 if indent else 0)
        lines = wrap(words, font, size + 0.0, first - tc * 60, (RIGHT - LEFT) - tc * 60) if not tc else \
            wrap(words, font, size, first, RIGHT - LEFT)
        if tc:
            # re-wrap with tracking taken into account
            lines, current = [], ""
            for word in words:
                trial = (current + " " + word) if current else word
                if width(trial, font, size, tc) <= (RIGHT - LEFT - 60) or not current:
                    current = trial
                else:
                    lines.append(current)
                    current = word
            lines.append(current)
        for n, line in enumerate(lines):
            self.need(LEAD)
            x = LEFT + (18 if indent and n == 0 and not tc else 0) + (30 if tc else 0)
            self.text(x, self.y, line, font, size, tc)
            self.y -= LEAD
        self.y -= 2

    def dropcap_paragraph(self, lead, smallcaps, text, lines_spanned=3):
        """Drop cap: first letter of `lead` as a big separate glyph."""
        cap = lead[0]
        rest_of_lead = lead[1:]
        assert text.startswith(lead + " " + smallcaps)
        remainder = text[len(lead) + 1 + len(smallcaps):]
        cap_height = .662
        span = (lines_spanned - 1) * LEAD + cap_height * BODY
        cap_size = round(span / cap_height, 1)
        self.need(LEAD * (lines_spanned + 1))
        top_baseline = self.y
        cap_baseline = top_baseline - (lines_spanned - 1) * LEAD
        self.text(LEFT, cap_baseline, cap, R, cap_size)
        indent_x = LEFT + width(cap, R, cap_size) + 4
        # first line: rest of the lead word (if any) + small caps + text
        x = indent_x
        if not rest_of_lead:
            # "A" is a word of its own: the text layer carries the word space.
            self.text(x, top_baseline, " ", R, BODY)
            x += width(" ", R, BODY)
        lead_in = (rest_of_lead + " " if rest_of_lead else "") + smallcaps
        x = self.smallcaps(x, top_baseline, lead_in.lower(), BODY)
        words = remainder.split()
        # fill rest of the first line
        line, used = [], x
        while words and used + width(" " + words[0], R, BODY) <= RIGHT:
            used += width(" " + words[0], R, BODY)
            line.append(words.pop(0))
        if line:
            self.text(x, top_baseline, " " + " ".join(line), R, BODY)
        self.y -= LEAD
        # remaining indented lines next to the cap, then full width
        n = 1
        lines = []
        while words:
            limit = (RIGHT - indent_x) if n < lines_spanned else (RIGHT - LEFT)
            cur = words.pop(0)
            while words and width(cur + " " + words[0], R, BODY) <= limit:
                cur += " " + words.pop(0)
            lines.append((indent_x if n < lines_spanned else LEFT, cur))
            n += 1
        for xx, s in lines:
            self.need(LEAD)
            self.text(xx, self.y, s, R, BODY)
            self.y -= LEAD
        self.y -= 2

    def chapter(self, ch):
        self.new_page()
        self.y = H - 170
        self.tracked_centered(self.y, ch["label"], R, 13, 7.0)
        self.y -= 30
        sub = ch["subtitle"]
        w = sum(width(c.upper(), R, 16 * (.8 if c.islower() else 1)) for c in sub)
        self.smallcaps((W - w) / 2, self.y, sub, 16)
        self.y -= 26
        self.text(W / 2 - 12, self.y, "\u2022  \u2022  \u2022", R, 9)
        self.y -= 34
        paras = ch["paragraphs"]
        lines = 2 if self.variant == "b" else 3
        self.dropcap_paragraph(ch["lead"], ch["smallcaps"], paras[0], lines)
        for n, p in enumerate(paras[1:], start=1):
            if self.variant == "c" and n == 2:
                self.y -= 6
                quote = "Keep the light, whatever else is lost."
                self.paragraph(quote, indent=False, tc=2.2, size=10.5, font=I)
                self.y -= 6
                self.text(W / 2 - 15, self.y, "*   *   *", R, 11)
                self.y -= LEAD + 8
                first, rest = p.split(" ", 1)
                second, rest2 = rest.split(" ", 1)
                self.dropcap_paragraph(first, second, p, 3)
                continue
            self.paragraph(p)

    def title_page(self):
        self.new_page(header=False)
        self.tracked_centered(H - 260, TITLE.upper(), R, 22, 9.0)
        self.y = H - 300
        sub = "A Novella"
        w = sum(width(c.upper(), R, 13 * (.8 if c.islower() else 1)) for c in sub)
        self.smallcaps((W - w) / 2, self.y, sub, 13)
        self.tracked_centered(H - 420, "MARGARET HALE", R, 12, 4.0)

    def save(self):
        self.c.showPage()
        self.c.save()


def units(variant):
    out = [TITLE, "A Novella", "Margaret Hale"]
    for ch in CHAPTERS:
        out += [ch["label"].title(), ch["subtitle"]]
        for n, p in enumerate(ch["paragraphs"]):
            if variant == "c" and n == 2:
                out.append("Keep the light, whatever else is lost.")
            out.append(p)
    return out


def main():
    for variant in "abc":
        pdf = HERE / f"var_{variant}.pdf"
        book = Book(pdf, variant)
        book.title_page()
        for ch in CHAPTERS:
            book.chapter(ch)
        book.save()
        truth = {"title": TITLE, "units": units(variant),
                 "dropcap_paragraphs": [ch["paragraphs"][0] for ch in CHAPTERS]
                 + ([ch["paragraphs"][2] for ch in CHAPTERS if len(ch["paragraphs"]) > 2] if variant == "c" else []),
                 "tracked": [ch["label"].title() for ch in CHAPTERS] + [TITLE, "Margaret Hale"]
                 + (["Keep the light, whatever else is lost."] if variant == "c" else [])}
        (HERE / f"var_{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
        print(pdf, pdf.stat().st_size)


if __name__ == "__main__":
    main()
