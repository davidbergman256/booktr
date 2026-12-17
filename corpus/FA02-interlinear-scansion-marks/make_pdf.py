"""Generate the FA02-interlinear-scansion-marks corpus PDFs (synthetic, deterministic).

"Reading Latin Verse -- A Short Guide to Scansion": a small Classics primer,
laid out the way Word documents with overstrike/ruby fields (EQ \\o, Phonetic
Guide) or older DTP Classics workbooks come out of "Save as PDF": every
diacritic, metrical mark and interlinear gloss is a SEPARATE, smaller glyph
drawn on its own raised baseline above the letters it belongs to.

  * English prose paragraphs (first-line indent, justified-ish wrapping);
  * Latin words in the prose with vowel-length macrons drawn as a separate
    7pt U+00AF glyph above the vowel (amō -> "amo" + raised "¯");
  * hexameter / elegiac verse quotations, each verse with a scansion tier
    above it: "–" long, "⏑" short (U+23D1 METRICAL BREVE) over every
    syllable nucleus, "|" foot divisions and "‖" caesura, in 8pt;
  * an interlinear reader passage: tiny English gloss words (ruby) centred
    above each Latin word;
  * a Homer line whose breathings/accents (᾿ ῾ ´ ` ῀ ¨) are separate raised
    glyphs over the Greek base letters;
  * folios at the page foot.

Variants (all A4, Liberation Serif 11pt body, marks in FreeSerif):
  var_a: "tight" tier -- marks sit just above the x-height (their boxes
         overlap the verse line's box), Word-overstrike style.
  var_b: "loose" tier -- marks on their own raised baseline 12pt above the
         verse baseline, gloss words on a separate tier.
  var_c: as var_a but verses and Latin glosses in italic (as most Classics
         books set Latin quotations).

Ground truth var_X.json: units (kind, text) in reading order.
Usage: toolsvenv/bin/python make_pdf.py
"""
from __future__ import annotations

import json
import unicodedata
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
LIB = Path("/usr/share/fonts/truetype/liberation")
FREE = Path("/usr/share/fonts/truetype/freefont")
for name, file in [("Serif", LIB / "LiberationSerif-Regular.ttf"), ("Serif-Bold", LIB / "LiberationSerif-Bold.ttf"),
                   ("Serif-Italic", LIB / "LiberationSerif-Italic.ttf"), ("Marks", FREE / "FreeSerif.ttf"),
                   ("Greek", FREE / "FreeSerif.ttf")]:
    pdfmetrics.registerFont(TTFont(name, str(file)))

W, H = A4
LM, RM, TOP, BOT = 72, 72, 80, 80
BODY, LEAD = 11, 15
MEASURE = W - LM - RM

# Separate spacing glyphs for combining marks (what an overstrike draws).
SPACING = {"\u0304": "\u00af", "\u0306": "\u02d8", "\u0301": "\u00b4", "\u0300": "`", "\u0342": "\u1fc0",
           "\u0313": "\u1fbf", "\u0314": "\u1ffe", "\u0308": "\u00a8"}
VOWELS = set("aeiouyAEIOUY")

CH1 = [
    "Latin poetry is not built on stress, as English verse is, but on quantity: the time it takes to "
    "pronounce a syllable. A syllable is long when it contains a long vowel or a diphthong, or when its "
    "vowel is followed by two consonants. Every other syllable is short. Before you can read a single "
    "line of Virgil aloud with confidence, you must learn to hear this difference.",
    "Dictionaries mark long vowels with a macron. The verb amō, \u201cI love\u201d, ends in a long vowel, "
    "while the noun rosa, \u201ca rose\u201d, has two short ones in the nominative but a long final vowel "
    "in the ablative rosā. In the same way the genitive rēgis differs from nothing in spelling but much in "
    "sound, and the old form cāsus was read with a long first syllable by every Roman schoolboy.",
    "Students often ask whether they really need to learn these marks by heart. The honest answer is yes: "
    "a reader who knows that mālum means \u201can apple\u201d while malum means \u201can evil\u201d will "
    "never confuse them in a line of verse, and the metre itself will help with the rest.",
]
CH2_INTRO = (
    "The dactylic hexameter is the metre of epic. Each line has six feet; the first four may be dactyls "
    "(one long and two short syllables) or spondees (two longs), the fifth is almost always a dactyl and "
    "the sixth has two syllables. In the scansion printed above each verse below, a dash marks a long "
    "syllable, a small curve marks a short one, a single bar divides the feet and a double bar shows the "
    "main pause, or caesura."
)
VERSES_2 = [
    ("Arma virumque canō, Trōiae quī prīmus ab ōrīs", "– ⏑ ⏑ | – ⏑ ⏑ | – ‖ – | – – | – ⏑ ⏑ | – –"),
    ("Ītaliam, fātō profugus, Lāvīniaque vēnit", "– ⏑ ⏑ | – – | – ‖ ⏑ ⏑ | – ⏑ ⏑ | – ⏑ ⏑ | – –"),
    ("lītora, multum ille et terrīs iactātus et altō", "– ⏑ ⏑ | – – | – ‖ – | – – | – ⏑ ⏑ | – –"),
    ("vī superum saevae memorem Iūnōnis ob īram;", "– ⏑ ⏑ | – – | – ‖ ⏑ ⏑ | – – | – ⏑ ⏑ | – –"),
]
CH2_MID = (
    "Notice how the first line begins with two quick dactyls, as if the poet were setting out at speed, and "
    "how the heavy spondees of the fourth line slow the reader down before the name of the angry goddess. "
    "Read the four lines aloud several times, tapping the long syllables on the table, until the rhythm "
    "feels natural."
)
CH2_END = (
    "A useful habit is to mark the certain syllables first: diphthongs, vowels before two consonants and "
    "the last two feet, which hardly ever change. The remaining syllables can then usually be worked out "
    "by counting, because each line must contain exactly six feet."
)
CH3_INTRO = (
    "Beginners sometimes find it easier to read a passage with a word-by-word gloss printed above the "
    "Latin. The small English words are not a translation; they only remind you of the meaning of each "
    "form, so that your attention can stay on the sound of the line."
)
GLOSSED = [
    [("Arma", "arms"), ("virumque", "and-the-man"), ("canō,", "I-sing"), ("Trōiae", "of-Troy"),
     ("quī", "who"), ("prīmus", "first"), ("ab", "from"), ("ōrīs", "shores")],
    [("Ītaliam,", "to-Italy"), ("fātō", "by-fate"), ("profugus,", "exiled"), ("Lāvīniaque", "and-Lavinian"),
     ("vēnit", "came")],
]
CH3_MID = (
    "The same method works for Greek. Here is the first line of the Iliad, with its breathings and accents; "
    "the opening word, which means \u201canger\u201d, announces the subject of the whole poem."
)
GREEK = "μῆνιν ἄειδε θεὰ Πηληϊάδεω Ἀχιλῆος"
CH3_END = (
    "Once you can read a glossed line without hesitation, cover the gloss with a strip of paper and try "
    "again. Within a week most students find that they no longer need it for the commonest words."
)
CH4_INTRO = (
    "The elegiac couplet joins a hexameter to a shorter line, the pentameter, which falls into two equal "
    "halves divided by a fixed pause. Ovid used this metre for his love poems and for the letters he wrote "
    "from exile on the shores of the Black Sea."
)
COUPLET = [
    ("Parve, nec invideō, sine mē, liber, ībis in urbem,", "– ⏑ ⏑ | – – | – ‖ ⏑ ⏑ | – ⏑ ⏑ | – ⏑ ⏑ | – –", 0),
    ("ei mihi, quod dominō nōn licet īre tuō!", "– ⏑ ⏑ | – ⏑ ⏑ | – ‖ – ⏑ ⏑ | – ⏑ ⏑ | –", 18),
]
CH4_END = (
    "In the pentameter the second half never admits a spondee, so once you have found the central pause "
    "the rest of the line scans itself. Practise on the couplet above and then on the exercises at the end "
    "of the book, checking each answer against the key before you move on."
)


def sw(text, font, size):
    return pdfmetrics.stringWidth(text, font, size)


class Doc:
    def __init__(self, path, variant):
        self.c = canvas.Canvas(str(path), pagesize=A4)
        self.c.setTitle("Reading Latin Verse")
        self.c.setAuthor("M. A. Thornton")
        self.c.setCreator("Microsoft® Word for Microsoft 365")
        self.v = variant
        self.y = H - TOP
        self.page = 1
        self.units: list[dict] = []
        self.tight = variant in ("a", "c")
        self.verse_font = "Serif-Italic" if variant == "c" else "Serif"

    # --- primitives -------------------------------------------------
    def decorated(self, x, y, text, font, size, mark_size=7.0, lift=None):
        """Draw text whose combining marks are separate, smaller, raised glyphs."""
        lift = 2.5 if lift is None else lift
        c = self.c
        for ch in text:
            parts = unicodedata.normalize("NFD", ch)
            base, marks = parts[0], parts[1:]
            mfont = "Greek" if unicodedata.name(base, "").startswith("GREEK") else font
            c.setFont(mfont, size)
            c.drawString(x, y, base)
            bw = sw(base, mfont, size)
            for m in marks:
                glyph = SPACING.get(m)
                if glyph is None:
                    continue
                gw = sw(glyph, "Marks", mark_size)
                c.setFont("Marks", mark_size)
                # capitals: breathing/accent sits before the letter (Ἀ)
                if base.isupper() and m in "\u0313\u0314\u0301\u0300":
                    c.drawString(x - gw * .9, y + size * .2, glyph)
                else:
                    c.drawString(x + (bw - gw) / 2, y + lift, glyph)
            x += bw
        return x

    def need(self, h):
        if self.y - h < BOT:
            self.new_page()

    def folio(self):
        self.c.setFont("Serif", 9)
        self.c.drawCentredString(W / 2, 48, str(self.page))

    def new_page(self):
        self.folio()
        self.c.showPage()
        self.page += 1
        self.y = H - TOP

    # --- blocks -----------------------------------------------------
    def heading(self, text):
        self.need(40)
        self.y -= 10
        self.c.setFont("Serif-Bold", 15)
        self.c.drawString(LM, self.y, text)
        self.y -= 26
        self.units.append({"kind": "heading", "text": text, "page": self.page})

    def para(self, text):
        words = text.split(" ")
        lines, cur = [], []
        indent = 18
        for wd in words:
            trial = " ".join(cur + [wd])
            if sw(trial, "Serif", BODY) > MEASURE - (indent if not lines else 0) and cur:
                lines.append(cur)
                cur = [wd]
            else:
                cur.append(wd)
        lines.append(cur)
        self.units.append({"kind": "prose", "text": text, "page": self.page})
        for n, ln in enumerate(lines):
            self.need(LEAD)
            x0 = LM + (indent if n == 0 else 0)
            last = n == len(lines) - 1
            natural = sum(sw(w, "Serif", BODY) for w in ln)
            space = sw(" ", "Serif", BODY)
            gap = space if last or len(ln) < 2 else (MEASURE - (x0 - LM) - natural) / (len(ln) - 1)
            x = x0
            for w in ln:
                self.decorated(x, self.y, w, "Serif", BODY)
                x += sw(w, "Serif", BODY) + gap
            self.y -= LEAD
        self.y -= 4

    def scanned_verse(self, verse, scheme, indent=0):
        """Verse line with a scansion tier: one mark over each syllable nucleus."""
        tier = 8.5 if self.tight else 12.5
        self.need(LEAD + tier + 6)
        self.y -= tier if not self.tight else 4
        x0 = LM + 36 + indent
        font = self.verse_font
        # positions of syllable nuclei: vowel groups (diphthongs ae, au, oe, ei count once)
        plain = unicodedata.normalize("NFC", verse)
        nuclei, i = [], 0
        base = "".join(unicodedata.normalize("NFD", ch)[0] for ch in plain)
        while i < len(base):
            if base[i] in VOWELS and not (base[i] in "iI" and i + 1 < len(base) and base[i + 1] in "aeiou"
                                           and (i == 0 or not base[i - 1].isalpha())):
                j = i + 1
                if base[i:i + 2].lower() in ("ae", "au", "oe", "ei") and not (base[i:i + 2] == "ei" and i == 0):
                    j = i + 2
                if base[i:i + 2].lower() == "ue" and i > 0 and base[i - 1] in "qQ":
                    i += 1
                    continue
                nuclei.append((i, j))
                i = j
            else:
                i += 1
        marks = [m for m in scheme.split(" ")]
        # draw verse
        xs = []
        x = x0
        for ch in plain:
            xs.append(x)
            x += sw(unicodedata.normalize("NFD", ch)[0], font, BODY)
        xs.append(x)
        self.decorated(x0, self.y, plain, font, BODY)
        # draw tier: walk marks; syllable marks consume nuclei, bars sit between
        msize = 8
        lift = 8.5 if self.tight else 12.5
        k = 0
        drawn = []
        last_x = x0
        for m in marks:
            if m in ("–", "⏑"):
                if k >= len(nuclei):
                    break
                a, b = nuclei[k]
                k += 1
                cx = (xs[a] + xs[b]) / 2
                gw = sw(m, "Marks", msize)
                self.c.setFont("Marks", msize)
                self.c.drawString(cx - gw / 2, self.y + lift, m)
                last_x = cx + gw / 2
                drawn.append(m)
            else:
                nxt = nuclei[k][0] if k < len(nuclei) else len(base)
                bx = (last_x + xs[nxt]) / 2 if k < len(nuclei) else last_x + 3
                gw = sw(m, "Marks", msize)
                self.c.setFont("Marks", msize)
                self.c.drawString(bx - gw / 2, self.y + lift, m)
                drawn.append(m)
        self.y -= LEAD + 3
        self.units.append({"kind": "verse", "text": plain, "page": self.page, "scansion": " ".join(drawn),
                           "nuclei": len(nuclei)})

    def glossed(self, pairs):
        tier = 7 if self.tight else 11
        self.need(LEAD + tier + 6)
        self.y -= tier if not self.tight else 4
        x = LM + 36
        font = self.verse_font
        gsize = 6.5
        for latin, gloss in pairs:
            wl = sw(latin, font, BODY)
            wg = sw(gloss, "Serif-Italic" if self.v != "c" else "Serif", gsize)
            cell = max(wl, wg) + 8
            lx = x + (cell - 8 - wl) / 2
            self.decorated(lx, self.y, latin, font, BODY)
            self.c.setFont("Serif-Italic" if self.v != "c" else "Serif", gsize)
            self.c.drawString(x + (cell - 8 - wg) / 2, self.y + (8 if self.tight else 11.5), gloss)
            x += cell
        self.y -= LEAD + 3
        self.units.append({"kind": "glossed", "text": " ".join(p[0] for p in pairs),
                           "gloss": " ".join(p[1] for p in pairs), "page": self.page})

    def greek(self, text):
        self.need(LEAD + 10)
        self.y -= 6
        self.decorated(LM + 36, self.y, text, "Greek", BODY, mark_size=8, lift=1.5)
        self.y -= LEAD + 4
        self.units.append({"kind": "greek", "text": text, "page": self.page})

    def gap(self, h=6):
        self.y -= h

    def title_page(self):
        c = self.c
        c.setFont("Serif-Bold", 26)
        c.drawCentredString(W / 2, H - 230, "Reading Latin Verse")
        c.setFont("Serif-Italic", 15)
        c.drawCentredString(W / 2, H - 262, "A Short Guide to Scansion for Beginners")
        c.setFont("Serif", 13)
        c.drawCentredString(W / 2, H - 330, "M. A. Thornton")
        c.setFont("Serif", 11)
        c.drawCentredString(W / 2, H - 600, "Second Edition")
        self.units += [{"kind": "title", "text": t, "page": 1} for t in
                       ("Reading Latin Verse", "A Short Guide to Scansion for Beginners", "M. A. Thornton",
                        "Second Edition")]
        c.showPage()
        self.page = 2
        self.y = H - TOP

    def save(self):
        self.folio()
        self.c.save()


def build(variant):
    path = HERE / f"var_{variant}.pdf"
    d = Doc(path, variant)
    d.title_page()
    d.heading("Chapter 1. Quantity")
    for p in CH1:
        d.para(p)
    d.heading("Chapter 2. The Dactylic Hexameter")
    d.para(CH2_INTRO)
    d.gap()
    for verse, scheme in VERSES_2:
        d.scanned_verse(verse, scheme)
    d.gap()
    d.para(CH2_MID)
    d.para(CH2_END)
    d.new_page()
    d.heading("Chapter 3. Reading with a Gloss")
    d.para(CH3_INTRO)
    d.gap()
    for pairs in GLOSSED:
        d.glossed(pairs)
    d.gap()
    d.para(CH3_MID)
    d.greek(GREEK)
    d.para(CH3_END)
    d.heading("Chapter 4. The Elegiac Couplet")
    d.para(CH4_INTRO)
    d.gap()
    for verse, scheme, indent in COUPLET:
        d.scanned_verse(verse, scheme, indent)
    d.gap()
    d.para(CH4_END)
    d.save()
    (HERE / f"var_{variant}.json").write_text(json.dumps({"variant": variant, "units": d.units},
                                                         ensure_ascii=False, indent=1), "utf-8")
    return path


if __name__ == "__main__":
    for v in "abc":
        print(build(v))
