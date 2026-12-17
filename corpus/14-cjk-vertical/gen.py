"""Generate the 14-cjk-vertical corpus PDF (synthetic, reproducible).

English book about Basho with embedded Japanese: inline horizontal CJK,
full-width punctuation (incl. U+3000), horizontal ruby (furigana above),
and vertical (tategaki) blocks set with a CIDFontType2 / Identity-V font,
vertical presentation forms for punctuation (GSUB 'vert'), ruby to the right
of the column. Like InDesign/Word "Save as PDF" output for Japanese text.

usage: toolsvenv/bin/python gen.py OUT.pdf [--frame] -> also writes truth.json next to OUT
"""
import io
import json
import re
import sys
from pathlib import Path

import pikepdf
from fontTools import subset
from fontTools.ttLib import TTFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont as RLTTF
from reportlab.pdfgen import canvas

JA = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
pdfmetrics.registerFont(RLTTF("Serif", SERIF))
pdfmetrics.registerFont(RLTTF("SerifB", SERIF_B))
pdfmetrics.registerFont(RLTTF("IPAG", JA))
W, H = letter
FRAME = "--frame" in sys.argv

CJK = re.compile(r"[\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]")

truth = {"english": [], "cjk": []}  # cjk: units (line or whole vertical block) = list of columns = [[base, reading|None], ...]


def tokens(text):
    out = []
    for m in re.finditer(r"[\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]|[^\s\u2e80-\u9fff\u3000-\u303f\uff00-\uffef]+\s*", text):
        t = m.group(0)
        out.append((t, "IPAG" if CJK.match(t) else None))
    return out


def para(c, x, y, width, text, size=11, leading=14.5, indent=18, font="Serif", record=True):
    """Ragged-right paragraph with inline CJK. Returns next y."""
    if record:
        truth["english"].append(text)
    line, lw = [], indent
    lines = []
    for t, f in tokens(text):
        f = f or font
        w = pdfmetrics.stringWidth(t.rstrip(), f, size)
        ws = pdfmetrics.stringWidth(t, f, size)
        if line and lw + w > width:
            lines.append(line)
            line, lw = [], 0
        line.append((t, f))
        lw += ws
    if line:
        lines.append(line)
    for n, ln in enumerate(lines):
        cx = x + (indent if n == 0 else 0)
        for t, f in ln:
            c.setFont(f, size)
            c.drawString(cx, y, t)
            cx += pdfmetrics.stringWidth(t, f, size)
        y -= leading
    return y


def ruby_line(c, x, y, segs, size=13, rsize=6.5):
    """Horizontal Japanese line with furigana above. segs: [(base, reading|None)]"""
    truth["cjk"].append([[list(s) for s in segs]])
    cx = x
    for base, reading in segs:
        bw = pdfmetrics.stringWidth(base, "IPAG", size)
        c.setFont("IPAG", size)
        c.drawString(cx, y, base)
        if reading:
            rw = pdfmetrics.stringWidth(reading, "IPAG", rsize)
            c.setFont("IPAG", rsize)
            c.drawString(cx + (bw - rw) / 2, y + size * .95, reading)
        cx += bw


# ---------- vertical font (Identity-V) ----------
ft = TTFont(JA)
upem = ft["head"].unitsPerEm
cmap = ft.getBestCmap()
vert = {}
for lookup in ft["GSUB"].table.LookupList.Lookup:
    pass
for fr in ft["GSUB"].table.FeatureList.FeatureRecord:
    if fr.FeatureTag == "vert":
        for li in fr.Feature.LookupListIndex:
            lk = ft["GSUB"].table.LookupList.Lookup[li]
            for st in lk.SubTable:
                if hasattr(st, "mapping"):
                    vert.update(st.mapping)
used = {}  # gid -> unicode
vpages: dict[int, list] = {}


def vgids(text):
    out = []
    for ch in text:
        g = cmap[ord(ch)]
        g = vert.get(g, g)
        gid = ft.getGlyphID(g)
        used[gid] = ch
        out.append(gid)
    return out


def vcol(page, xc, ytop, text, size):
    vpages.setdefault(page, []).append((xc, ytop, size, vgids(text)))


def vblock(page, xright, ytop, columns, size=14, pitch=None, rsize=None):
    """columns: list of [(base, reading|None)], right to left; ruby right of the column."""
    pitch = pitch or size * 1.9
    rsize = rsize or size * .5
    truth["cjk"].append([[list(s) for s in segs] for segs in columns])
    for n, segs in enumerate(columns):
        xc = xright - n * pitch
        vcol(page, xc, ytop, "".join(b for b, _ in segs), size)
        y = ytop
        for base, reading in segs:
            if reading:
                span = len(base) * size
                rtop = y - (span - len(reading) * rsize) / 2
                vcol(page, xc + size * .5 + rsize * .55, rtop, reading, rsize)
            y -= len(base) * size


def folio(c, n, header=True):
    c.setFont("Serif", 9)
    c.drawCentredString(W / 2, 40, str(n))
    if header:
        c.drawCentredString(W / 2, H - 42, "NOTES ON THE NARROW ROAD" if n % 2 == 0 else "The Traveller of a Hundred Ages")


def build(out: Path):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("Notes on the Narrow Road")
    c.setAuthor("Margaret A. Ellery")
    c.setCreator("Microsoft Word for Microsoft 365")
    # ---- page 1: title ----
    c.setFont("SerifB", 26)
    c.drawCentredString(W / 2 - 30, 560, "Notes on the Narrow Road")
    truth["english"].append("Notes on the Narrow Road")
    c.setFont("Serif", 16)
    c.drawCentredString(W / 2 - 30, 525, "Reading Bashō in Translation")
    c.setFont("Serif", 13)
    c.drawCentredString(W / 2 - 30, 470, "Margaret A. Ellery")
    c.setFont("Serif", 11)
    c.drawCentredString(W / 2 - 30, 120, "Harrow Lane Press")
    vblock(0, 540, 700, [[("おくのほそ道", None)]], size=22)
    vblock(0, 500, 690, [[("松尾芭蕉", "まつおばしょう")]], size=12)
    c.showPage()
    # ---- page 2: inline CJK + horizontal ruby ----
    x, wd = 72, W - 144
    c.setFont("SerifB", 18)
    c.drawString(x, 690, "1. The Traveller of a Hundred Ages")
    truth["english"].append("The Traveller of a Hundred Ages")
    y = 650
    y = para(c, x, y, wd, "In the spring of 1689 the poet Matsuo Bashō left his hut on the Fukagawa riverbank and walked "
             "north into the interior of the main island. The journal he made of that journey, 奥の細道, is short "
             "enough to read in an afternoon and dense enough to occupy a lifetime.", indent=0) - 6
    y = para(c, x, y, wd, "Its first sentence is among the most quoted in the language. Japanese readers know it by heart, "
             "and most translators have struggled with its compression, which reads as follows in a modern school edition:") - 14
    ruby_line(c, x + 40, y, [("月日", "つきひ"), ("は", None), ("百代", "はくたい"), ("の", None), ("過客", "かかく"),
                             ("にして、行かふ年も又", None), ("旅人", "たびびと"), ("也。", None)])
    y -= 34
    y = para(c, x, y, wd, "A literal rendering would be something like this: the months and days are the travellers of a hundred "
             "ages, and the years that come and go are wanderers too. The small kana printed above the harder characters "
             "are a reading aid; they tell the reader that 百代 is to be pronounced hakutai here and not momoyo.", indent=0) - 6
    y = para(c, x, y, wd, "Notice the punctuation as well. The comma 、 and the full stop 。 take a whole square of type, "
             "exactly as wide as a character, and quotations are marked with corner brackets such as 「旅」 rather than "
             "with inverted commas.") - 6
    y = para(c, x, y, wd, "None of this survives in English, where the sentence becomes longer, flatter and more explicit. "
             "That loss is the subject of the chapters that follow.")
    folio(c, 1)
    c.showPage()
    # ---- page 3: English column left, vertical poem right ----
    c.setFont("SerifB", 14)
    c.drawString(72, 690, "The Cicada at Yamadera")
    truth["english"].append("The Cicada at Yamadera")
    y = 664
    wd3 = 300
    y = para(c, 72, y, wd3, "Late in the summer the travellers climbed the long stone stairway of the mountain temple at "
             "Yamadera. The heat was heavy and the cedars were full of cicadas, yet Bashō recorded the moment as one of "
             "perfect stillness.", indent=0) - 6
    y = para(c, 72, y, wd3, "The poem he wrote there is printed at the right of this page in the traditional way, in "
             "columns that are read from top to bottom, starting with the column on the far right. The small kana beside "
             "some characters give their readings.") - 6
    y = para(c, 72, y, wd3, "Translators disagree about the first word. It may describe the quiet of the place, or the "
             "quiet that the shrill sound itself creates in the listener, and an English version must choose one meaning "
             "where the original holds both.") - 6
    y = para(c, 72, y, wd3, "The verb in the second line means to soak or to seep. The voice of the insects is imagined "
             "sinking into the rock, which is why many readers find the poem silent rather than loud.") - 6
    y = para(c, 72, y, wd3, "Bashō revised the poem several times before the journal was finished, and the earlier drafts "
             "show him moving from a description of the scene towards this single image of sound entering stone.")
    if FRAME:
        c.setLineWidth(.6)
        c.rect(410, 380, 140, 300)
    vblock(2, 520, 660, [[("閑", "しずか"), ("さや", None)],
                          [("岩", "いわ"), ("にしみ入る", None)],
                          [("蝉", "せみ"), ("の", None), ("声", "こえ")]], size=16, pitch=34)
    vblock(2, 440, 520, [[("芭蕉", None)]], size=10)
    folio(c, 2)
    c.showPage()
    # ---- page 4: full-width vertical passage between English paragraphs ----
    y = 690
    y = para(c, 72, y, W - 144, "The whole of the opening passage is reproduced below as it appears in the 1702 woodblock "
             "edition, set vertically with its original punctuation. Read the columns from right to left.", indent=0) - 10
    passage = [
        [("月日", "つきひ"), ("は", None), ("百代", "はくたい"), ("の", None), ("過客", "かかく"), ("にして、", None)],
        [("行", "ゆき"), ("かふ年も又", None), ("旅人", "たびびと"), ("也。", None)],
        [("舟", "ふね"), ("の", None), ("上", "うえ"), ("に", None), ("生涯", "しょうがい"), ("をうかべ、", None)],
        [("馬", "うま"), ("の口とらえて", None)],
        [("老", "おい"), ("をむかふる物は、", None)],
        [("日々", "ひび"), ("旅", "たび"), ("にして", None)],
        [("旅", "たび"), ("を", None), ("栖", "すみか"), ("とす。", None)],
    ]
    vblock(3, 500, y - 8, passage, size=14, pitch=30)
    y -= 8 + 14 * 12 + 24
    y = para(c, 72, y, W - 144, "Two features of this passage deserve comment. First, the repetition of the word for journey "
             "in the last two columns turns a statement about time into a statement about a way of living. Second, the "
             "commas fall where a reader would breathe, not where English grammar would put them.", indent=0) - 6
    y = para(c, 72, y, W - 144, "The 1702 edition gives no readings at all; the kana beside the characters were added by a "
             "modern editor for students, and they are reproduced here in the same way.")
    folio(c, 3)
    c.showPage()
    # ---- page 5: horizontal haiku with ideographic spaces + ruby ----
    y = 690
    y = para(c, 72, y, W - 144, "At Hiraizumi, where an army had been destroyed five hundred years before, the travellers sat "
             "on the grass of the old battlefield and wept. The poem from that afternoon is usually printed on one line, "
             "with a wide space between its three parts:", indent=0) - 18
    ruby_line(c, 130, y, [("夏草", "なつくさ"), ("や\u3000", None), ("兵", "つわもの"), ("どもが\u3000", None),
                          ("夢", "ゆめ"), ("の", None), ("跡", "あと")], size=15, rsize=7)
    y -= 36
    y = para(c, 72, y, W - 144, "Summer grasses, all that remains of the dreams of warriors. Few poems in any language say so "
             "much in so few sounds, and few have been translated so often.", indent=0) - 6
    y = para(c, 72, y, W - 144, "The journey ended in the autumn at Ōgaki, and the book closes with the poet setting out again "
             "almost at once, as if arrival were only another departure.")
    folio(c, 4)
    c.showPage()
    c.save()

    # ---- add vertical text via pikepdf ----
    pdf = pikepdf.open(io.BytesIO(buf.getvalue()))
    keep = sorted(set(used) | {0})
    opts = subset.Options()
    opts.retain_gids = True
    opts.layout_features = []
    opts.notdef_outline = True
    opts.drop_tables += ["GSUB", "GPOS", "GDEF", "vhea", "vmtx", "name", "post"]
    sub = TTFont(JA)
    s = subset.Subsetter(opts)
    s.populate(gids=keep)
    s.subset(sub)
    fb = io.BytesIO()
    sub.save(fb)
    hmtx = ft["hmtx"]
    order = ft.getGlyphOrder()
    warr = []
    for gid in sorted(used):
        adv = round(hmtx[order[gid]][0] * 1000 / upem)
        if adv != 1000:
            warr += [gid, [adv]]
    tu = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
          "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
          "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
          "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
    items = sorted(used.items())
    for i in range(0, len(items), 100):
        chunk = items[i:i + 100]
        tu.append(f"{len(chunk)} beginbfchar")
        tu += [f"<{g:04X}> <{ord(ch):04X}>" for g, ch in chunk]
        tu.append("endbfchar")
    tu += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    desc = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name("/KQJVBA+IPAGothic"), Flags=4,
        FontBBox=[-1, -141, 1000, 880], ItalicAngle=0, Ascent=880, Descent=-120, CapHeight=880, StemV=80,
        FontFile2=pdf.make_stream(fb.getvalue())))
    cid = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.CIDFontType2, BaseFont=pikepdf.Name("/KQJVBA+IPAGothic"),
        CIDSystemInfo=pikepdf.Dictionary(Registry="Adobe", Ordering="Identity", Supplement=0),
        FontDescriptor=desc, DW=1000, W=pikepdf.Array(warr), DW2=[880, -1000],
        CIDToGIDMap=pikepdf.Name.Identity))
    font = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type0, BaseFont=pikepdf.Name("/KQJVBA+IPAGothic-Identity-V"),
        Encoding=pikepdf.Name("/Identity-V"), DescendantFonts=[cid],
        ToUnicode=pdf.make_stream("\n".join(tu).encode())))
    for pno, cols in vpages.items():
        page = pdf.pages[pno]
        page.obj.Resources.Font["/FV1"] = font
        ops = ["q", "0 0 0 rg"]
        for xc, ytop, size, gids in cols:
            hexs = "".join(f"{g:04X}" for g in gids)
            ops.append(f"BT /FV1 {size:g} Tf 1 0 0 1 {xc:.2f} {ytop:.2f} Tm <{hexs}> Tj ET")
        ops.append("Q")
        page.contents_add(pdf.make_stream("\n".join(ops).encode()), prepend=False)
    pdf.save(out)
    (out.parent / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
