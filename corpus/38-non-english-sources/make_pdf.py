"""Generate non-English source books for 38-non-english-sources (synthetic text).

Variants (A5, 2-4 pages each):
  ru.pdf  Russian novel excerpt set in a legacy "Times Cyr" style font: Cyrillic
          glyphs sit in the cp1251 code positions of a WinAnsi (cp1252) font, so the
          page renders as perfect Russian while every extractor returns cp1252
          mojibake ("Ãëàâà ïåðâàÿ").  This is how many 1990s/2000s Russian PDFs
          (Ventura/PageMaker/Word + "Cyr" fonts, library e-books) look.
  fr.pdf  French journal article typeset LaTeX-OT1 style: accented letters are a
          base letter plus a separately positioned SPACING accent glyph
          (´ ` ˆ ¨ ¸), so extractors return "e´tude", "pre´sente".
  de.pdf  German novella in a Fraktur face (Mathematical-Fraktur glyph shapes mapped
          to ASCII), long s (ſ) inside words and the Fraktur double hyphen ⸗ at
          line-end word breaks.
Writes <variant>.pdf and <variant>.json (truth: title + paragraphs in reading order).
Run with the tools venv: python make_pdf.py [ru fr de]
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

from fontTools.ttLib import TTFont as FTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent))
from content import DE, FR, RU  # noqa: E402

HERE = Path(__file__).resolve().parent
LIB = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
LIB_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
FREE = "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"
TMP = Path(tempfile.mkdtemp(prefix="mk38-"))

W, H = 419.53, 595.28          # A5
ML, MR, MT, MB = 52, 52, 60, 62
SIZE, LEAD = 11, 14.6


def remap_font(src: str, dst: Path, mapping: dict[int, int], family: str) -> None:
    """Copy a font, pointing codepoints at glyphs of other codepoints."""
    font = FTFont(src)
    best = font.getBestCmap()
    for table in font["cmap"].tables:
        if not table.isUnicode():
            continue
        for new_cp, glyph_cp in mapping.items():
            if glyph_cp in best and (table.format != 4 or new_cp <= 0xFFFF):
                table.cmap[new_cp] = best[glyph_cp]
    for rec in font["name"].names:
        if rec.nameID in (1, 3, 4, 6, 16):
            rec.string = family if rec.nameID != 6 else family.replace(" ", "")
    font.save(dst)


def cyr_font() -> str:
    mapping = {}
    for b in range(0x80, 0x100):
        try:
            latin = bytes([b]).decode("cp1252")
            cyr = bytes([b]).decode("cp1251")
        except UnicodeDecodeError:
            continue
        mapping[ord(latin)] = ord(cyr)
    for name, src in (("TimesCyr", LIB), ("TimesCyr-Bold", LIB_B)):
        path = TMP / f"{name}.ttf"
        remap_font(src, path, mapping, name)
        pdfmetrics.registerFont(TTFont(name, str(path)))
    return "TimesCyr"


def fraktur_font() -> str:
    special = {"C": 0x212D, "H": 0x210C, "I": 0x2111, "R": 0x211C, "Z": 0x2128}
    mapping = {}
    for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        mapping[ord(ch)] = special.get(ch, 0x1D504 + i)
    for i, ch in enumerate("abcdefghijklmnopqrstuvwxyz"):
        mapping[ord(ch)] = 0x1D51E + i
    path = TMP / "Fraktur.ttf"
    remap_font(FREE, path, mapping, "Fraktur Walbaum")
    pdfmetrics.registerFont(TTFont("Fraktur", str(path)))
    return "Fraktur"


def plain_fonts() -> str:
    pdfmetrics.registerFont(TTFont("LiberationSerif", LIB))
    pdfmetrics.registerFont(TTFont("LiberationSerif-Bold", LIB_B))
    return "LiberationSerif"


def mojibake(text: str) -> str:
    return text.encode("cp1251").decode("cp1252")


def long_s(text: str) -> str:
    # Fraktur rule of thumb: round s only at the end of a word (or syllable before
    # a few consonants); long s everywhere else.
    return re.sub(r"s(?=[a-zäöüß])", "ſ", text)


def split_word(word: str, avail: float, width) -> tuple[str, str] | None:
    vowels = set("aeiouäöüyаеёиоуыэюяéèêëàâîïôûœ")
    for cut in range(len(word) - 3, 2, -1):
        head, tail = word[:cut], word[cut:]
        if not head[-1].isalpha() or not tail[0].isalpha():
            continue
        if head[-1].lower() in vowels and tail[0].lower() not in vowels and width(head + "-") <= avail:
            return head, tail
    return None


def wrap(text: str, width, avail: float, indent: float, hyphen: str) -> list[str]:
    words = text.split(" ")
    lines, cur = [], ""
    first = True
    i = 0
    while i < len(words):
        word = words[i]
        limit = avail - (indent if first else 0)
        trial = f"{cur} {word}" if cur else word
        if width(trial) <= limit:
            cur = trial
            i += 1
            continue
        piece = split_word(word, limit - width(cur + " ") if cur else limit, width)
        if piece:
            lines.append(f"{cur} {piece[0]}{hyphen}" if cur else piece[0] + hyphen)
            words[i] = piece[1]
        else:
            lines.append(cur)
        cur = ""
        first = False
    if cur:
        lines.append(cur)
    return lines


class Book:
    def __init__(self, path: Path, font: str, bold: str, header: str, encode=lambda s: s,
                 hyphen="-", draw=None):
        self.c = canvas.Canvas(str(path), pagesize=(W, H))
        self.font, self.bold, self.header, self.encode, self.hyphen = font, bold, header, encode, hyphen
        self.draw = draw or (lambda c, x, y, s, font, size: c.drawString(x, y, s))
        self.page = 0
        self.y = None

    def width(self, s, font=None, size=SIZE):
        return pdfmetrics.stringWidth(s, font or self.font, size)

    def new_page(self):
        if self.page:
            self.c.showPage()
        self.page += 1
        self.c.setAuthor("")
        if self.page > 1:
            self.c.setFont(self.font, 8.5)
            hdr = self.encode(self.header)
            self.draw(self.c, (W - self.width(hdr, size=8.5)) / 2, H - 38, hdr, self.font, 8.5)
        self.c.setFont(self.font, 9)
        folio = str(self.page)
        self.c.drawString((W - self.width(folio, size=9)) / 2, 34, folio)
        self.y = H - MT

    def heading(self, text, size=15, new_page=True):
        if new_page or self.y is None:
            self.new_page()
            self.y -= 40
        enc = self.encode(text)
        self.c.setFont(self.bold, size)
        self.draw(self.c, (W - pdfmetrics.stringWidth(enc, self.bold, size)) / 2, self.y, enc, self.bold, size)
        self.y -= size * 2.2

    def paragraph(self, text):
        enc = self.encode(text)
        lines = wrap(enc, self.width, W - ML - MR, 14, self.hyphen)
        for n, line in enumerate(lines):
            if self.y < MB + LEAD:
                self.new_page()
            self.c.setFont(self.font, SIZE)
            self.draw(self.c, ML + (14 if n == 0 else 0), self.y, line, self.font, SIZE)
            self.y -= LEAD
        self.y -= 3

    def save(self):
        self.c.showPage()
        self.c.save()


ACCENTS = {"\u0301": "\u00b4", "\u0300": "`", "\u0302": "\u02c6", "\u0308": "\u00a8", "\u0327": "\u00b8"}


def draw_ot1(c, x, y, s, font, size):
    """Draw base letters, then every accent as its own spacing glyph (TeX \\accent)."""
    bases, marks = [], []
    for ch in s:
        d = unicodedata.normalize("NFD", ch)
        if len(d) == 2 and d[1] in ACCENTS:
            letter = "\u0131" if d[0] == "i" else d[0]   # TeX accents a dotless i
            marks.append((len(bases), letter, ACCENTS[d[1]]))
            bases.append(letter)
        else:
            bases.append(ch)
    base = "".join(bases)
    c.setFont(font, size)
    c.drawString(x, y, base)
    for idx, letter, acc in marks:
        bx = x + pdfmetrics.stringWidth(base[:idx], font, size)
        bw = pdfmetrics.stringWidth(letter, font, size)
        aw = pdfmetrics.stringWidth(acc, font, size)
        raise_ = 0.21 * size if letter.isupper() and acc != "\u00b8" else 0
        c.drawString(bx + (bw - aw) / 2, y + raise_, acc)


def truth(book_content, transform=lambda s: s):
    units = [book_content["title"]]
    for ch in book_content["chapters"]:
        units.append(ch["heading"])
        units.extend(ch["paras"])
    return {"title": book_content["title"], "units": units,
            "paragraphs": [p for ch in book_content["chapters"] for p in ch["paras"]]}


def make_ru():
    font = cyr_font()
    b = Book(HERE / "ru.pdf", font, "TimesCyr-Bold", RU["header"], encode=mojibake)
    b.new_page()
    b.y -= 120
    b.heading(RU["title"], size=20, new_page=False)
    b.c.setFont(font, 12)
    sub = mojibake("Повесть")
    b.c.drawString((W - b.width(sub, size=12)) / 2, b.y, sub)
    for ch in RU["chapters"]:
        b.heading(ch["heading"])
        for p in ch["paras"]:
            b.paragraph(p)
    b.save()
    (HERE / "ru.json").write_text(json.dumps(truth(RU), ensure_ascii=False, indent=1), "utf-8")


def make_fr():
    plain_fonts()
    b = Book(HERE / "fr.pdf", "LiberationSerif", "LiberationSerif-Bold", FR["header"], draw=draw_ot1)
    b.new_page()
    b.y -= 10
    b.heading(FR["title"], size=14, new_page=False)
    for n, ch in enumerate(FR["chapters"]):
        b.y -= 6
        b.heading(ch["heading"], size=12, new_page=False)
        for p in ch["paras"]:
            b.paragraph(p)
    b.save()
    (HERE / "fr.json").write_text(json.dumps(truth(FR), ensure_ascii=False, indent=1), "utf-8")


def make_de():
    font = fraktur_font()
    b = Book(HERE / "de.pdf", font, font, DE["header"], encode=long_s, hyphen="\u2e17")
    b.new_page()
    b.y -= 120
    b.heading(DE["title"], size=22, new_page=False)
    for ch in DE["chapters"]:
        b.heading(ch["heading"])
        for p in ch["paras"]:
            b.paragraph(p)
    b.save()
    (HERE / "de.json").write_text(json.dumps(truth(DE), ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    for name in sys.argv[1:] or ["ru", "fr", "de"]:
        globals()[f"make_{name}"]()
        print("wrote", name)
