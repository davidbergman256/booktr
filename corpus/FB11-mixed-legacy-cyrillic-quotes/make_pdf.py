"""Generate an English essay whose Russian/Greek quotations are set in legacy
8-bit fonts ("Times New Roman Cyr"/"... Greek"): Cyrillic/Greek glyphs sit at
cp1251/cp1253 code points of a WinAnsi-style font, so every extractor reads
those spans as Latin-1 mojibake while the page prints correctly.

usage: make_pdf.py OUT.pdf [variant]
  variant "mixed" (default): body in a Unicode serif; quotes in separate legacy
  fonts on pages 1, 2, 4; page 3 is set entirely in the Cyr face (English ASCII
  plus Russian quotes in one font, as a Russian author's Word 97 manuscript).
"""
import io, sys
from fontTools.ttLib import TTFont as FTFont
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.pagesizes import A5

LIB = "/usr/share/fonts/truetype/liberation/"


def legacy_font(src, codepage, family, style):
    """Copy a Unicode TTF and map Latin-1 code points to the codepage's glyphs."""
    f = FTFont(LIB + src)
    for table in f["cmap"].tables:
        if not table.isUnicode():
            continue
        cmap = table.cmap
        orig = dict(cmap)
        for code in range(0xA0, 0x100):
            try:
                ch = bytes([code]).decode(codepage)
            except UnicodeDecodeError:
                continue
            if ord(ch) in orig:
                cmap[code] = orig[ord(ch)]
    name = f"{family}{'-' + style if style else ''}"
    for rec in f["name"].names:
        if rec.nameID in (1, 4):
            rec.string = f"{family} {style}".strip()
        elif rec.nameID == 6:
            rec.string = name.replace(" ", "")
    buf = io.BytesIO(); f.save(buf); buf.seek(0)
    pdfmetrics.registerFont(TTFont(name.replace(" ", ""), buf))
    return name.replace(" ", "")


def legacy(text, codepage):
    """What the legacy font's text layer holds for this Unicode string."""
    if isinstance(codepage, dict):
        return "".join(codepage[ch] for ch in text)
    return text.encode(codepage).decode("latin-1")


pdfmetrics.registerFont(TTFont("BookSerif", LIB + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("BookSerif-Bold", LIB + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("BookSerif-Italic", LIB + "LiberationSerif-Italic.ttf"))
CYR = legacy_font("LiberationSerif-Regular.ttf", "cp1251", "TimesNewRomanCyr", "")
CYR_I = legacy_font("LiberationSerif-Italic.ttf", "cp1251", "TimesNewRomanCyr", "Italic")
GRK_I = legacy_font("LiberationSerif-Italic.ttf", "cp1253", "TimesNewRomanGreek", "Italic")
# Word's "Insert Symbol" Greek: the embedded Symbol font is a symbolic
# TrueType whose codes are U+F020-U+F0FF (Adobe Symbol encoding + 0xF000).
_SYMBOL_LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_SYMBOL_GREEK = "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖαβχδεφγηιϕκλμνοπθρστυϖωξψζ"
SYM_PUA = {g: chr(0xF000 + ord(l)) for l, g in zip(_SYMBOL_LATIN, _SYMBOL_GREEK)}
SYM_PUA[" "] = "\uf020"


def symbol_font():
    f = FTFont(LIB + "LiberationSerif-Regular.ttf")
    for table in f["cmap"].tables:
        if table.isUnicode():
            orig = dict(table.cmap)
            for greek, pua in SYM_PUA.items():
                table.cmap[ord(pua)] = orig[ord(greek)]
    for rec in f["name"].names:
        if rec.nameID in (1, 4, 6):
            rec.string = "Symbol"
    buf = io.BytesIO(); f.save(buf); buf.seek(0)
    pdfmetrics.registerFont(TTFont("WordSymbol", buf))
    return "WordSymbol"


SYM = symbol_font()
CP = {CYR: "cp1251", CYR_I: "cp1251", GRK_I: "cp1253", SYM: SYM_PUA}

W, H = A5
ML, MR, TOP = 50, 50, 70
SIZE, LEAD = 10.5, 14.5


def runs_to_words(runs):
    words = []
    for font, text in runs:
        for i, part in enumerate(text.split(" ")):
            if i > 0:
                words.append(None)  # space
            if part:
                words.append((font, part))
    return words


def paragraph(c, y, runs, indent=14, left=ML, right=W - MR):
    words = runs_to_words(runs)
    lines, cur, width = [], [], indent
    space = pdfmetrics.stringWidth(" ", "BookSerif", SIZE)
    pending_space = False
    for w in words:
        if w is None:
            pending_space = True
            continue
        font, part = w
        ww = pdfmetrics.stringWidth(legacy(part, CP[font]) if font in CP else part, font, SIZE)
        add = (space if pending_space and cur else 0) + ww
        if cur and pending_space and width + add > right - left:
            lines.append(cur); cur, width = [], 0
            add = ww
        cur.append((pending_space and bool(cur), font, part))
        width += add
        pending_space = False
    if cur:
        lines.append(cur)
    for n, line in enumerate(lines):
        # One text object per line with real spaces, as Word/Distiller write it.
        t = c.beginText(left + (indent if n == 0 else 0), y)
        segs = []  # (font, text) merged per font change
        for sp, font, part in line:
            text = legacy(part, CP[font]) if font in CP else part
            if sp:
                segs[-1][1] += SYM_PUA[" "] if segs[-1][0] == SYM else " "
            if segs and segs[-1][0] == font:
                segs[-1][1] += text
            else:
                segs.append([font, text])
        for font, text in segs:
            t.setFont(font, SIZE); t.textOut(text)
        c.drawText(t)
        y -= LEAD
    return y


def folio(c, n):
    c.setFont("BookSerif", 9)
    c.drawCentredString(W / 2, 32, str(n))


B, I = "BookSerif", "BookSerif-Italic"

PAGES = [
    ("Chapter One: Borrowed Voices", [
        [(B, "Every translator of Russian prose eventually meets the line that opens the most famous novel of the nineteenth century: "),
         (CYR_I, "«Все счастливые семьи похожи друг на друга»"), (B, ". The sentence looks simple, but its rhythm is impossible to carry across intact.")],
        [(B, "Pushkin is harder still. When Tatyana's world collapses in the eighth chapter, the poet compresses an entire city into a cry, "),
         (CYR_I, "«Москва! Как много в этом звуке»"), (B, ", and every English version I know loses either the sound or the sense.")],
        [(B, "Tyutchev gave the skeptics their motto in four words, "), (CYR_I, "«Умом Россию не понять»"),
         (B, ", and his readers have been quoting it ever since, usually without the second half of the quatrain.")],
        [(B, "My grandmother kept a notebook of such lines. On its first page she had copied "),
         (CYR_I, "«Я помню чудное мгновенье»"), (B, " in a careful school hand, and beneath it the date of her wedding.")],
    ]),
    (None, [
        [(B, "The Greeks were no easier. Above the temple at Delphi stood the command "), (GRK_I, "«Γνώθι σεαυτόν»"),
         (B, ", which my teacher translated as a warning rather than an invitation.")],
        [(B, "Beside it was carved "), (GRK_I, "«Μηδέν άγαν»"),
         (B, ", nothing in excess, a maxim that sits uneasily with the excesses of Russian literature.")],
        [(B, "Heraclitus, as his later readers summarised him, said that "), (GRK_I, "«τα πάντα ρει»"),
         (B, ", everything flows, and Socrates claimed only that "), (GRK_I, "«εν οίδα ότι ουδέν οίδα»"),
         (B, ". Both sayings survive mainly as quotations inside other people's books.")],
        [(B, "The Gospel of John opens with «"), (SYM, "Εν αρχη ην ο λογος"),
         (B, "», and every seminarian in my grandfather's year could recite the verse that follows.")],
        [(B, "Bulgakov answered all of them with three words of his own, "), (CYR_I, "«Рукописи не горят»"),
         (B, ", spoken by the devil to a writer who had burned his manuscript.")],
    ]),
    (None, [  # whole page in the Cyr face: English ASCII and Russian in one font
        [(CYR, "In the winter of 1993 I worked in a small office on Arbat Street, where the typewriters had Latin keys glued over the Cyrillic ones. The sign on the door said "),
         (CYR, "«Бюро переводов»"), (CYR, ", and the stove in the corner never worked.")],
        [(CYR, "My colleague Natasha corrected my Russian with a red pencil. Whenever I wrote something clumsy she would underline it and add "),
         (CYR, "«так не говорят»"), (CYR, " in the margin, which means simply that nobody says it that way.")],
        [(CYR, "On my last day she gave me a postcard of the Kremlin with the words "),
         (CYR, "«Счастливого пути»"), (CYR, " on the back. I still use it as a bookmark in my dictionary.")],
        [(CYR, "The dictionary itself was a gift from her husband, inscribed "),
         (CYR, "«Другу и коллеге»"), (CYR, ", and it has outlived three computers and two marriages.")],
        [(CYR, "When I asked whether I could keep the red pencil too, she laughed and said "),
         (CYR_I, "«Нет»"), (CYR, ", which needs no translation at all.")],
    ]),
    (None, [
        [(B, "Lermontov's lonely sail is the poem every Russian child learns by heart, and it is the first one I tried to translate:")],
        [(CYR_I, "«Белеет парус одинокой")],
        [(CYR_I, "В тумане моря голубом!»")],
        [(B, "My version rhymed, but it lost the colour blue, and Natasha's red pencil found it immediately. She wrote "),
         (CYR_I, "«А где же голубое?»"), (B, " beside the second line, and she was right.")],
        [(B, "Translation, she told me, is the art of deciding what to lose. I have been losing things gracefully ever since.")],
    ]),
]


def build(out):
    c = canvas.Canvas(out, pagesize=A5)
    c.setTitle("Borrowed Voices"); c.setAuthor("M. Harlow"); c.setCreator("Microsoft Word 97")
    for n, (heading, paras) in enumerate(PAGES, 1):
        y = H - TOP
        if heading:
            c.setFont("BookSerif-Bold", 15); c.drawString(ML, y, heading); y -= 34
        for k, runs in enumerate(paras):
            verse = n == 4 and k in (1, 2)
            y = paragraph(c, y, runs, indent=0 if verse else 14, left=ML + (30 if verse else 0))
            y -= 6 if not verse else 0
        folio(c, n)
        c.showPage()
    c.save()


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "borrowed_voices.pdf")
