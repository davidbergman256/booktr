"""Generate the 49-justified-wordspacing variants (tools venv: pikepdf, fontTools).

A short English essay booklet ("The Quiet Harbour", 4 pages, A5) written the
way report/e-book engines such as iText, PDFlib, PDFsharp/MigraDoc and some
PostScript `awidthshow` print drivers write justified text: every body line
is ONE text object `Tc Tw ... (line) Tj` in an embedded TrueType subset with
WinAnsiEncoding (as Word writes Latin fonts), real space glyphs (code 32),
and the justification slack carried by the operators instead of positions:
  * Tw (word spacing, applies to every code-32 space) takes most of it;
  * Tc (character spacing) is used for letter-spaced justification (body
    lines carry a base tracking plus a share of the slack, so it varies line
    by line) and for heavily tracked headings / running header / small-caps
    style title lines.

  var_a  Tw + moderate Tc, glyphs written left to right (baseline of niche)
  var_b  as var_a, but every line's WORDS are written last-to-first: one
         `x y Td (word ) Tj` per word, rightmost word first (some drivers
         emit justified runs from the right margin back)
  var_c  as var_a, but every line is one TJ array whose GLYPHS are written
         right-to-left: the last letter first, then a positive kerning number
         steps back to the previous letter (an LTR line drawn backwards).
         Tc and Tw still apply to every glyph/space, so a viewer shows a
         perfectly normal justified line.
  var_d  as var_c, but the folio is set in 9 pt (body 10.5 pt), which keeps
         BookTr off its PDFium fast path: the glyph parser reads the lines
         correctly, but the running header key comes from PDFium's
         stream-order text ("ruobrah teiuq eht") and never matches.

Usage: python make_pdf.py  -> writes var_a..var_d .pdf/.json
The .json holds the truth: every visible unit (title lines, headings,
paragraphs) in reading order.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pikepdf
from fontTools import subset
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
FONTS = {"R": "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
         "B": "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"}
W, H = 419.53, 595.28  # A5
LEFT, RIGHT, TOP, BOTTOM = 56.0, 56.0, 70.0, 62.0
BODY, LEAD = 10.5, 14.2
BASE_TC = 0.9          # loose book tracking on body text (about 0.085 em)
TC_SHARE = 0.35        # share of the justification slack given to Tc

TITLE = ["THE QUIET HARBOUR", "Essays on a Small Coastal Town", "Eleanor Hartwell Brooke"]
SECTIONS = [
    ("1. Arrival", [
        "The bus from the county town stops at the top of the hill, and from there the road "
        "falls so steeply towards the water that most visitors walk the last mile with their "
        "luggage in their arms. Nobody in the harbour thinks this is unusual. It is simply the "
        "way the town has always been reached, and the walk down is considered part of the "
        "welcome.",
        "I arrived in the first week of October, when the summer lettings had emptied and the "
        "boats were being pulled up the slipway one by one. The woman who rented me her spare "
        "room met me at the bottom of the hill with a wheelbarrow, which she had brought for my "
        "suitcase, and she would not hear of me pushing it myself.",
        "Within an hour I had been introduced to the harbour master, the baker, two retired "
        "fishermen and a dog called Admiral, who apparently owned the bench outside the chapel "
        "and allowed people to sit on it only after careful inspection.",
    ]),
    ("2. The Tide Tables", [
        "Everything in the town is arranged around the tide. The school bell, the delivery van, "
        "the times of the church services and even the opening hours of the post office move "
        "a little every day, following a printed table that hangs in every kitchen and is "
        "consulted more often than any clock.",
        "At first I found this exhausting. I would set out to buy bread and discover that the "
        "bakery had closed because the boats were coming in, and that the baker was down on the "
        "quay with everybody else, helping to unload the catch and sort it into boxes of ice.",
        "By the second month I had stopped wearing a watch. I learned to read the water against "
        "the harbour steps, to listen for the gulls that follow the returning boats, and to "
        "plan my days by the height of the sea rather than the position of the hands.",
        "When I mentioned this to the harbour master he laughed and said that every newcomer "
        "went through the same conversion, and that the ones who never managed it were the ones "
        "who left before the winter storms arrived.",
    ]),
    ("3. Winter", [
        "The storms came in December. For three nights the wind threw spray over the harbour "
        "wall and the lamps along the quay swung so violently that their light seemed to "
        "travel up and down the street like a lantern carried by someone running.",
        "On the fourth morning the whole town turned out to repair the damage. Nobody was asked "
        "and nobody was thanked; people simply appeared with ropes, shovels and flasks of tea, "
        "and by nightfall the slipway was clear and the boats were safely tied again.",
        "I have lived in many places since then, most of them larger and all of them easier to "
        "reach, but I have never again seen a community repair itself so quietly, or felt so "
        "certain that I would be missed if I failed to turn up.",
    ]),
    ("4. Leaving", [
        "I left the harbour in the spring, on a morning so calm that the boats lay perfectly "
        "still on their reflections. The woman who had met me with a wheelbarrow walked with me "
        "to the top of the hill, and this time she let me carry my own suitcase.",
        "At the bus stop she gave me a folded tide table for the coming year. She said it would "
        "be useless anywhere else, which was true, and that I should keep it anyway, which I "
        "have. It hangs beside my desk as I write this, a little faded, still exact.",
        "Sometimes, late in the evening, I check it out of habit and picture the water rising "
        "against the harbour steps, the gulls gathering over the quay, and somebody, somewhere "
        "down the hill, setting out a wheelbarrow for a stranger who has not yet arrived.",
    ]),
]


def font_program(path: str, text: str) -> tuple[bytes, TTFont]:
    opts = subset.Options()
    opts.name_IDs = ["*"]
    opts.notdef_outline = True
    opts.recalc_bounds = True
    opts.drop_tables += ["GSUB", "GPOS", "kern"]
    font = TTFont(path)
    sub = subset.Subsetter(opts)
    sub.populate(text=text)
    sub.subset(font)
    buf = io.BytesIO()
    font.save(buf)
    return buf.getvalue(), TTFont(path)


class Face:
    def __init__(self, key: str, chars: str):
        self.key = key
        self.data, self.full = font_program(FONTS[key], chars)
        self.cmap = self.full.getBestCmap()
        self.upm = self.full["head"].unitsPerEm
        self.hmtx = self.full["hmtx"]

    def w(self, ch: str) -> float:  # width in 1/1000 em
        gname = self.cmap.get(ord(ch), ".notdef")
        return self.hmtx[gname][0] * 1000.0 / self.upm

    def text_w(self, s: str, size: float, tc: float = 0.0, tw: float = 0.0) -> float:
        """Visible extent of s: advances of all but the last glyph + last glyph width."""
        if not s:
            return 0.0
        total = sum(self.w(ch) * size / 1000 + tc + (tw if ch == " " else 0) for ch in s[:-1])
        return total + self.w(s[-1]) * size / 1000

    def pdf_font(self, pdf: pikepdf.Pdf) -> pikepdf.Dictionary:
        ff = pdf.make_stream(self.data, Length1=len(self.data))
        head, os2, post, hhea = (self.full[t] for t in ("head", "OS/2", "post", "hhea"))
        scale = 1000.0 / self.upm
        name = ("ABCDEF+" if self.key == "R" else "GHIJKL+") + (
            "LiberationSerif" if self.key == "R" else "LiberationSerif-Bold")
        desc = pikepdf.Dictionary(
            Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name("/" + name), Flags=34,
            FontBBox=[round(v * scale) for v in (head.xMin, head.yMin, head.xMax, head.yMax)],
            ItalicAngle=0, Ascent=round(hhea.ascent * scale), Descent=round(hhea.descent * scale),
            CapHeight=round(getattr(os2, "sCapHeight", 660) * scale), StemV=80, FontFile2=ff)
        widths = []
        for code in range(32, 256):
            try:
                ch = bytes([code]).decode("cp1252")
            except UnicodeDecodeError:
                widths.append(0)
                continue
            widths.append(round(self.w(ch)))
        return pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.TrueType, BaseFont=pikepdf.Name("/" + name),
            FirstChar=32, LastChar=255, Widths=widths, Encoding=pikepdf.Name.WinAnsiEncoding,
            FontDescriptor=pdf.make_indirect(desc))


def esc(s: str) -> str:
    raw = s.encode("cp1252")
    out = []
    for b in raw:
        c = chr(b)
        if c in "()\\":
            out.append("\\" + c)
        elif b < 32 or b > 126:
            out.append("\\%03o" % b)
        else:
            out.append(c)
    return "".join(out)


def wrap(face: Face, text: str, size: float, width: float, tc: float, indent: float) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for word in words:
        cand = (cur + " " + word) if cur else word
        avail = width - (indent if not lines else 0)
        if face.text_w(cand, size, tc) <= avail or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def show_line(face: Face, fname: str, line: str, x: float, y: float, size: float,
              tc: float, tw: float, mode: str) -> str:
    """Content for one line drawn at baseline (x, y) with the given Tc/Tw."""
    if mode == "a":
        return f"BT /{fname} {size:g} Tf {tc:.4f} Tc {tw:.4f} Tw 1 0 0 1 {x:.3f} {y:.3f} Tm ({esc(line)}) Tj ET\n"
    if mode == "b":
        # words last-to-first; each word carries its trailing space (Tw applies)
        words = line.split(" ")
        starts, cx = [], x
        for n, word in enumerate(words):
            starts.append(cx)
            seg = word + (" " if n < len(words) - 1 else "")
            cx += sum(face.w(ch) * size / 1000 + tc + (tw if ch == " " else 0) for ch in seg)
        parts = [f"BT /{fname} {size:g} Tf {tc:.4f} Tc {tw:.4f} Tw\n"]
        for n in reversed(range(len(words))):
            seg = words[n] + (" " if n < len(words) - 1 else "")
            parts.append(f"1 0 0 1 {starts[n]:.3f} {y:.3f} Tm ({esc(seg)}) Tj\n")
        parts.append("ET\n")
        return "".join(parts)
    # mode c: one TJ array, glyphs right-to-left with backward kerning
    pos, cx = [], x
    for ch in line:
        pos.append(cx)
        cx += face.w(ch) * size / 1000 + tc + (tw if ch == " " else 0)
    items, cur = [], pos[-1]
    first = True
    for n in reversed(range(len(line))):
        ch = line[n]
        if not first:
            # pen is at `cur`; move to pos[n]: TJ number k moves by -k/1000*size
            delta = pos[n] - cur
            items.append(f"{-delta * 1000 / size:.2f}")
        items.append(f"({esc(ch)})")
        cur = pos[n] + face.w(ch) * size / 1000 + tc + (tw if ch == " " else 0)
        first = False
    return (f"BT /{fname} {size:g} Tf {tc:.4f} Tc {tw:.4f} Tw 1 0 0 1 {pos[-1]:.3f} {y:.3f} Tm "
            f"[{' '.join(items)}] TJ ET\n")


def build(variant: str) -> tuple[bytes, dict]:
    mode = "c" if variant == "d" else variant
    alltext = " ".join(TITLE) + " ".join(h + " ".join(p) for h, p in SECTIONS) + "0123456789"
    alltext += alltext.upper()
    faces = {"R": Face("R", alltext + "\u2019\u201c\u201d\u2014"), "B": Face("B", alltext)}
    width = W - LEFT - RIGHT
    pages: list[str] = []
    units: list[str] = []
    cur = ""
    y = H - TOP

    def new_page():
        nonlocal cur, y
        if cur:
            pages.append(cur)
        cur, y = "", H - TOP

    # title page: tracked capitals, centred
    def centred(face_key, text, size, tc, yy):
        nonlocal cur
        f = faces[face_key]
        tw = 0.0
        x = (W - f.text_w(text, size, tc)) / 2
        cur += show_line(f, "F" + face_key, text, x, yy, size, tc, tw, mode if mode != "a" else "a")

    centred("B", TITLE[0], 20, 5.0, H - 190)
    centred("R", TITLE[1], 12, 1.6, H - 225)
    centred("R", TITLE[2], 11, 2.4, H - 300)
    units += TITLE
    new_page()

    page_no = 1
    for heading, paras in SECTIONS:
        if y < H - TOP - 1:
            y -= LEAD * 1.2
        if y < BOTTOM + 6 * LEAD:
            new_page()
        f = faces["B"]
        cur += show_line(f, "FB", heading.upper(), LEFT, y, 12, 2.2, 0.0, mode)
        units.append(heading.upper())
        y -= LEAD * 2
        for para in paras:
            fr = faces["R"]
            lines = wrap(fr, para, BODY, width, BASE_TC, 14)
            for n, line in enumerate(lines):
                if y < BOTTOM:
                    new_page()
                indent = 14 if n == 0 else 0
                last = n == len(lines) - 1
                tc, tw = BASE_TC, 0.0
                if not last:
                    slack = width - indent - fr.text_w(line, BODY, BASE_TC)
                    spaces = line.count(" ")
                    tc = BASE_TC + slack * TC_SHARE / max(len(line) - 1, 1)
                    rest = width - indent - fr.text_w(line, BODY, tc)
                    tw = rest / spaces if spaces else 0.0
                cur += show_line(fr, "FR", line, LEFT + indent, y, BODY, tc, tw, mode)
                y -= LEAD
            units.append(para)
    new_page()

    # running header (tracked caps) and folio on body pages
    out_pages = [pages[0]]
    for n, body in enumerate(pages[1:], start=2):
        fr = faces["R"]
        hdr = "THE QUIET HARBOUR"
        x = (W - fr.text_w(hdr, BODY, 2.0)) / 2
        body = show_line(fr, "FR", hdr, x, H - 40, BODY, 2.0, 0.0, mode) + body
        folio = str(n)
        fs = 9 if variant == "d" else BODY
        body += show_line(fr, "FR", folio, (W - fr.text_w(folio, fs)) / 2, 34, fs, 0.0, 0.0, mode)
        out_pages.append(body)

    pdf = pikepdf.new()
    pdf.docinfo["/Producer"] = "iText 2.1.7 by 1T3XT"
    pdf.docinfo["/Title"] = "The Quiet Harbour"
    fonts = pikepdf.Dictionary(FR=pdf.make_indirect(faces["R"].pdf_font(pdf)),
                               FB=pdf.make_indirect(faces["B"].pdf_font(pdf)))
    for content in out_pages:
        page = pdf.add_blank_page(page_size=(W, H))
        page.Resources = pikepdf.Dictionary(Font=fonts, ProcSet=[pikepdf.Name.PDF, pikepdf.Name.Text])
        page.Contents = pdf.make_stream(content.encode("latin-1"))
    buf = io.BytesIO()
    pdf.save(buf, compress_streams=True)
    return buf.getvalue(), {"units": units, "title": TITLE, "headings": [h.upper() for h, _ in SECTIONS]}


if __name__ == "__main__":
    for variant in "abcd":
        data, truth = build(variant)
        (HERE / f"var_{variant}.pdf").write_bytes(data)
        (HERE / f"var_{variant}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
        print(f"var_{variant}.pdf", len(data), "bytes")
