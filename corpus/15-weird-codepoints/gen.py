"""Generate the weird-codepoints corpus PDF (synthetic, deterministic).

A self-published family/parenting book "exported from Word": body in FreeSerif,
emoji from a monochrome emoji font, Word Symbol bullets in the text layer as
PUA U+F0B7, Wingdings checkmarks as U+F0FC, a paragraph whose font maps the
curly quotes to C1 controls U+0091-U+0094 (cp1252 bytes taken as Unicode),
BOMs/zero-width characters pasted from the web, emoji ZWJ sequences, math
alphanumerics (surrogate pairs in ToUnicode), U+FFFD mojibake, and C0 control
characters (NUL, VT, FF, ESC) in the text layer.

usage: gen.py OUT.pdf [v1|all|allpua]   (weird-codepoints.pdf = "all")
"""
import re
import sys

import pikepdf
import pymupdf

SERIF = "/usr/share/fonts/truetype/freefont/FreeSerif.ttf"
SERIFB = "/usr/share/fonts/truetype/freefont/FreeSerifBold.ttf"
SERIFI = "/usr/share/fonts/truetype/freefont/FreeSerifItalic.ttf"
EMOJI = "/usr/share/fonts/opentype/unifont/unifont_upper.otf"

W, H = 432, 648          # 6x9 in trade paperback
M = 54
SIZE = 11
LEAD = 15

FONTS = {"r": ("body", SERIF), "b": ("bold", SERIFB), "e": ("emoji", EMOJI),
         "x": ("wing", SERIF), "q": ("oldq", SERIF), "c": ("ctl", SERIF),
         "s": ("deco", SERIFI), "h": ("decob", SERIFB)}
# Carrier glyphs whose ToUnicode is rewritten after saving (font "x", "q", "c").
REMAP = {
    "wing": {0x2022: "\uf0b7", 0x2713: "\uf0fc"},                    # Word Symbol/Wingdings
    "oldq": {0x2018: "\x91", 0x2019: "\x92", 0x201c: "\x93", 0x201d: "\x94", 0x2013: "\x96"},
    # Typographic spaces (they print as blanks) whose text layer says NUL/VT/FF/ESC.
    "ctl":  {0x2002: "\x00", 0x2003: "\x0b", 0x2004: "\x0c", 0x2005: "\x1b"},
}

SYMBOLIC = set()

ZWJ_FAMILY = "\U0001F468\u200d\U0001F469\u200d\U0001F467"
HEART = "\u2764\ufe0f"


def runs(text, default="r"):
    """Split text into (string, font) runs: astral emoji go to the emoji font."""
    out = []
    for ch in text:
        key = default
        if ord(ch) >= 0x1F000:
            key = "e"
        elif ch == "\u2713":
            key = "x"
        if out and out[-1][1] == key:
            out[-1][0] += ch
        else:
            out.append([ch, key])
    return out


BASE = (list(range(0x20, 0x7f)) + list(range(0xa0, 0x180)) + list(range(0x2000, 0x2030))
        + [0x2022, 0x2026, 0x2265, 0x2713, 0x2764, 0xfe0f, 0x200b, 0x200d, 0xfeff, 0xfffd])
EXTRA = {"e": [0x1F415, 0x1F468, 0x1F469, 0x1F467, 0x1F644, 0x1F4DD],
         "r": [0x1D465, 0x1D466, 0x1D4D5, 0x1D4F8, 0x1D4FE, 0x1D4FB, 0x1D4E1, 0x1D4F5,
               0x1D4EE, 0x1D4FC]}


def subset(key, path):
    """Embed a small per-role subset; distinct buffers keep distinct PDF fonts."""
    import io
    from fontTools import subset as fts
    from fontTools.ttLib import TTFont
    font = TTFont(path)
    cmap = font.getBestCmap()
    wanted = [u for u in (EXTRA.get(key, []) + ([] if key == "e" else BASE)) if u in cmap]
    opts = fts.Options()
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    opts.retain_gids = key == "e"      # MuPDF drops renumbered CFF outlines
    sub = fts.Subsetter(opts)
    sub.populate(unicodes=wanted)
    sub.subset(font)
    font["name"].setName(f"BookTr{key}", 1, 3, 1, 0x409)
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue()


class Book:
    def __init__(self):
        self.doc = pymupdf.open()
        self.buffers = {k: subset(k, path) for k, (_, path) in FONTS.items()}
        self.fonts = {k: pymupdf.Font(fontbuffer=self.buffers[k]) for k in FONTS}
        self.page = None
        self.y = 0
        self.pageno = 0

    def new_page(self):
        if self.page is not None:
            self.footer()
        self.page = self.doc.new_page(width=W, height=H)
        self.pageno += 1
        self.y = M + 20
        self.tw = {}

    def footer(self):
        self.draw([(str(self.pageno), "r")], W / 2 - 3, H - 30, SIZE - 2)

    def draw(self, items, x, y, size):
        for text, key in items:
            name, _ = FONTS[key]
            if name not in self.tw:
                self.tw[name] = self.page.insert_font(fontname=name, fontbuffer=self.buffers[key])
            self.page.insert_text((x, y), text, fontname=name, fontsize=size)
            x += self.fonts[key].text_length(text, fontsize=size)
        return x

    def width(self, items, size):
        return sum(self.fonts[k].text_length(t, fontsize=size) for t, k in items)

    def heading(self, text, size=17, key="b"):
        self.y += 18
        self.draw([(text, key)], M, self.y, size)
        self.y += size + 14

    def paragraph(self, text, default="r", indent=0, first=""):
        """Left-aligned wrap on spaces; a `first` prefix (bullet + tab) hangs."""
        words = text.split(" ")
        lines, cur = [], []
        limit = W - 2 * M - indent
        for word in words:
            trial = cur + [word]
            if cur and self.width(runs(" ".join(trial), default), SIZE) > limit:
                lines.append(" ".join(cur))
                cur = [word]
            else:
                cur = trial
        lines.append(" ".join(cur))
        for i, line in enumerate(lines):
            if self.y > H - M - 20:
                self.new_page()
            if i == 0 and first:
                self.draw([(first, "x")], M + indent - 12, self.y, SIZE)
            self.draw(runs(line, default), M + indent, self.y, SIZE)
            self.y += LEAD
        self.y += 7

    def save(self, path):
        self.footer()
        self.doc.set_metadata({"title": "Screen Time, Family Time", "author": "Marie Holloway",
                               "creator": "Microsoft® Word for Microsoft 365",
                               "producer": "Microsoft® Word for Microsoft 365"})
        self.doc.save(path, garbage=3, deflate=True)


def _parse_cmap(text):
    """CID -> Unicode string from bfchar/bfrange (MuPDF writes astral as 5 hex digits)."""
    def uni(hexstr):
        if len(hexstr) in (5, 6):                      # MuPDF: raw code point
            return chr(int(hexstr, 16))
        return bytes.fromhex(hexstr).decode("utf-16-be", "surrogatepass")
    table = {}
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for lo, hi, dst in re.findall(r"<(\w+)>\s*<(\w+)>\s*<(\w+)>", block):
            base = ord(uni(dst))
            for i, cid in enumerate(range(int(lo, 16), int(hi, 16) + 1)):
                table[cid] = chr(base + i)
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for cid, dst in re.findall(r"<(\w+)>\s*<(\w+)>", block):
            table[int(cid, 16)] = uni(dst)
    return table


def _write_cmap(table):
    """bfchar-only CMap with UTF-16BE destinations (surrogate pairs), like Word."""
    rows = [f"<{cid:04X}> <{dst.encode('utf-16-be', 'surrogatepass').hex().upper()}>"
            for cid, dst in sorted(table.items())]
    body = []
    for i in range(0, len(rows), 100):
        chunk = rows[i:i + 100]
        body.append(f"{len(chunk)} beginbfchar\n" + "\n".join(chunk) + "\nendbfchar")
    return ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo <</Registry(Adobe)/Ordering(UCS)/Supplement 0>> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
            + "\n".join(body) +
            "\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n").encode()


def remap(path):
    """Rewrite every ToUnicode: proper surrogate pairs, carrier glyphs remapped."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        done = set()
        for page in pdf.pages:
            for name, font in page.Resources.Font.items():
                if font.objgen in done or "/ToUnicode" not in font:
                    continue
                done.add(font.objgen)
                table = _parse_cmap(font.ToUnicode.read_bytes().decode("latin-1"))
                extra = REMAP.get(str(name).lstrip("/"), {})
                if str(name).lstrip("/") in SYMBOLIC:
                    # Symbol-flagged TrueType (cmap 3,0): codes live at U+F020-U+F0FF
                    # and ToUnicode echoes them, as Word does for such fonts.
                    extra = {u: chr(0xF000 + u) for u in range(0x20, 0x100)}
                table = {cid: extra.get(ord(dst), dst) if len(dst) == 1 else dst
                         for cid, dst in table.items()}
                font.ToUnicode.write(_write_cmap(table))
        pdf.save(path)


TEXT = None  # filled by variant builders


def build(out, variant="all"):
    """v1: weird codepoints inside normal fonts. all: plus symbol-flagged fonts
    (chapter headings and a whole handwritten-style letter page) whose text
    layer is PUA U+F020-U+F0FF."""
    if variant != "v1":
        SYMBOLIC.update({"deco", "decob"})
    if variant == "allpua":          # the whole book set in a symbol-flagged font
        SYMBOLIC.update({"body", "bold", "oldq", "ctl"})
    hk = "b" if variant == "v1" else "h"
    b = Book()
    b.new_page()
    b.y = 200
    b.draw([("Screen Time, Family Time", "b")], M, b.y, 24)
    b.y += 40
    b.paragraph("How our family of four learned to put the phones down " + HEART)
    b.y += 30
    b.paragraph("Marie Holloway")

    b.new_page()
    b.heading("Chapter 1. The Night the Wi-Fi Died", key=hk)
    b.paragraph("It was a Tuesday in February when the router finally gave up. My husband Tom "
                "swore, the kids groaned, and for the first time in years the four of us "
                "\u2014 " + ZWJ_FAMILY + " plus the dog \U0001F415 \u2014 sat in the same room "
                "without a single glowing rectangle between us.")
    b.paragraph("\ufeffI had copied our family rules from a parenting forum into a text file "
                "months earlier and never printed them. That night I found the file again at "
                "www.\u200bslow\u200bfamily\u200bliving.\u200borg/\u200brules and read it out loud "
                "while Emma rolled her eyes " + "\U0001F644" + " and Jakub pretended to be asleep.")
    b.paragraph("The rule everyone remembers is the simplest one: no phones at the dinner "
                "table, ever. We wrote it on a sticky note \U0001F4DD and stuck it on the fridge "
                "next to a drawing of a heart " + HEART + " that Emma made when she was six.")
    b.paragraph("We called the list \U0001D4D5\U0001D4F8\U0001D4FE\U0001D4FB "
                "\U0001D4E1\U0001D4FE\U0001D4F5\U0001D4EE\U0001D4FC because Emma insisted on the fancy "
                "letters she uses on her social media profile. Tom, an engineer, added his own note: "
                "if \U0001D465 is the hours of screen time and \U0001D466 the hours outside, then "
                "\U0001D466 \u2265 \U0001D465 on every weekend day.")

    b.heading("Our Four Rules")
    for item in ["No phones at the dinner table, for anyone, including the parents.",
                 "Screens go to the charging basket in the hall at nine o\u2019clock.",
                 "Saturday mornings are for the park, the library, or the kitchen.",
                 "Anyone may ask for an exception, but must ask in person."]:
        b.paragraph(item, indent=18, first="\u2022")

    b.new_page()
    b.heading("Chapter 2. What the Children Said", key=hk)
    b.paragraph("When I asked the kids what they missed the most, the answers surprised me. "
                "\u201cI miss knowing what everyone else is doing,\u201d Emma said. \u2018Not the "
                "games,\u2019 Jakub added \u2013 \u2018just the music.\u2019 It was the honest "
                "answer of a twelve-year-old who did not want to lose face.", default="q")
    b.paragraph("Some of the messages we exchanged that month were pure mojibake by the time "
                "they reached Grandma\ufffds old phone: \ufffd\ufffdsee you Sunday\ufffd\ufffd "
                "arrived as a row of diamonds, and she called to ask if we were all right.")
    b.paragraph("Our rules\u2002sheet came back from the library printer looking perfectly "
                "normal. Only when\u2003I tried to copy a line of it into an email\u2004did the "
                "strange characters appear, and\u2005my laptop beeped at me as if it were "
                "offended by the whole idea.", default="c")
    b.paragraph("By the end of the month the basket in the hall was full every evening at nine. "
                "Nobody checked it, nobody counted the minutes, and nobody missed the noise. "
                "\u2713 Rule one held. \u2713 Rule two held. The other two are still a work in "
                "progress, as all good rules should be.")
    if variant != "v1":
        b.new_page()
        b.heading("Chapter 3. A Letter to My Children", key=hk)
        for text in [
                "Dear Emma and Jakub,",
                "I am writing this by hand because some things should not travel through a "
                "screen. When you are older you will have phones of your own, and nobody will "
                "take them away from you at nine o'clock. I hope you will remember the basket "
                "in the hall anyway.",
                "The evenings we spent playing cards, burning pancakes and reading aloud were "
                "not a punishment. They were the best part of the year for your father and me, "
                "and we would trade a thousand photographs for one more of them.",
                "Whatever you do, look up from time to time. The people you love are usually "
                "sitting right next to you, waiting for you to notice them.",
                "With all my love, Mum"]:
            b.paragraph(text, default="s")
    b.save(out)
    remap(out)


if __name__ == "__main__":
    build(sys.argv[1], *(sys.argv[2:] or []))
