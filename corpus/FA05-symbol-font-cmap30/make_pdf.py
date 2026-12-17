"""Generate symbol-cmap (3,0) TrueType book excerpts (synthetic, original text).

The body font is Liberation Serif rebuilt as a "symbol" TrueType: its only
Windows cmap is (3,0) mapping U+F020-U+F0FF (code + 0xF000) (no Unicode
or Mac table), OS/2 code page bit 31 (symbol) and FontDescriptor /Flags 4
(Symbolic) -- what decorative/handwriting faces and many "SymEnc" fonts built
with old font editors look like. Pages render as normal English prose.
Running header and folio are Helvetica (standard 14, readable).

Variants (all A5, 3 pages, same text):
  vA  Type0 / Identity-H CIDFontType2, codes = glyph ids (GIDs retained), with
      an "identity" /ToUnicode (code -> same code), as written by some print
      drivers. Text extracts as GID numbers read as Unicode: "7KH\x03VDOW" ...
  vB  simple TrueType, Symbolic, no /Encoding, codes = Windows-1252 bytes,
      no /ToUnicode (the Word "symbol font" case: PDFium yields U+F0xx).
  vC  Type0 / Identity-H CIDFontType2, codes = GIDs, no /ToUnicode.
  vD  like vC but XeTeX/xdvipdfmx style: no space glyphs (word gaps are TJ
      offsets) and a /ToUnicode that reverse-maps the (3,0) cmap: GID -> U+F0xx.
  vE  like vD but the /ToUnicode is an identity map (GID -> same number):
      text extracts as Caesar-shifted ASCII "7KH WLGH KDG JRQH" with C0
      controls only for punctuation and digits.
Writes vA..vE.pdf and truth.json (paragraphs per page).
"""
import io
import json
import sys
from pathlib import Path

import pikepdf
from fontTools import subset
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._c_m_a_p import cmap_format_4

HERE = Path(__file__).resolve().parent
SRC_FONT = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
FONT_NAME = "QXRKBF+ParchmentSerifSym"

PAGES = [
    {"heading": "Chapter Three: The Salt Marsh",
     "paras": [
         "The tide had gone out before dawn, leaving the marsh a maze of silver channels and "
         "black mud that steamed faintly in the cold. Thomas Reade walked the sea wall with his "
         "collar turned up, counting the herons that stood in the shallows like grey sentries.",
         "His grandfather had kept a ledger of every bird he saw on this stretch of coast, and "
         "the old book still lay on the kitchen table at the cottage, its pages swollen with "
         "damp and its margins crowded with notes about weather, wind and the price of coal.",
         "\u201cYou will never finish it,\u201d his sister had told him on the telephone. "
         "\u201cNobody finishes a ledger like that \u2014 you simply hand it on.\u201d",
     ]},
    {"heading": None,
     "paras": [
         "By noon the wind had shifted to the north and a thin rain began to fall across the "
         "reed beds. Thomas sheltered in the ruined pump house, where swallows nested every "
         "summer, and ate the bread and cheese he had wrapped in yesterday\u2019s newspaper.",
         "Through the broken window he could see the whole curve of the estuary: the church "
         "tower at Marston, the long jetty at the boatyard and, far beyond them, the pale line "
         "of the shingle bank where the terns would return in April.",
         "He opened the ledger at random and read an entry from the winter of 1963, when the "
         "creeks froze solid and his grandfather walked across the ice to feed the stranded "
         "geese with sacks of grain borrowed from the farm at Holly End.",
         "The handwriting was small and careful, and every line ended with a tiny drawing of "
         "the weather: a sun, a cloud, a few slanting strokes for rain or a star for frost.",
     ]},
    {"heading": None,
     "paras": [
         "When the rain eased he walked back along the dyke towards the village, stopping now "
         "and then to note a curlew or a pair of teal rising from the water. His fingers were "
         "numb, but he wrote each sighting in pencil, exactly as his grandfather would have done.",
         "At the caf\u00e9 by the harbour the owner had already lit the stove. She poured him a "
         "mug of tea without asking and nodded at the ledger under his arm, as if she had been "
         "expecting it for years and was only surprised that it had taken him so long.",
         "That evening he added a new line to the book, in ink this time, and drew a small "
         "crescent moon beside it. Then he closed the cover, set the ledger back on the table "
         "and listened to the wind moving through the reeds until it was time to sleep.",
     ]},
]

W, H = 419.53, 595.28
LEFT, RIGHT, TOP = 52.0, 52.0, 70.0
SIZE, LEAD = 11.0, 15.2
HEAD_SIZE = 16.0
HEADER = "THE LEDGER OF REED MARSH"


def build_font():
    """Subset Liberation Serif with retained GIDs and give it a (3,0) symbol cmap."""
    chars = {ch for page in PAGES for p in page["paras"] + [page["heading"] or ""] for ch in p} | {" "}
    base = TTFont(SRC_FONT)
    best = base.getBestCmap()
    glyph_of = {ch: best[ord(ch)] for ch in chars}
    upm = base["head"].unitsPerEm
    metrics = {ch: (base.getGlyphID(g), round(base["hmtx"][g][0] * 1000 / upm)) for ch, g in glyph_of.items()}
    opts = subset.Options()
    opts.retain_gids = True
    opts.notdef_outline = True
    opts.name_IDs = ["*"]
    opts.drop_tables += ["GSUB", "GPOS", "GDEF", "kern", "DSIG"]
    sub = subset.Subsetter(opts)
    sub.populate(glyphs=sorted(set(glyph_of.values())))
    sub.subset(base)
    font = base
    # The only cmap: (3,0) symbol at code + 0xF000.
    bytemap = {}
    for ch, glyph in glyph_of.items():
        bytemap[ch.encode("cp1252")[0]] = glyph
    t30 = cmap_format_4(4)
    t30.platformID, t30.platEncID, t30.language = 3, 0, 0
    t30.cmap = {0xF000 + b: g for b, g in bytemap.items()}
    cmap = newTable("cmap")
    cmap.tableVersion = 0
    cmap.tables = [t30]
    font["cmap"] = cmap
    font["OS/2"].ulCodePageRange1 = 1 << 31
    font["OS/2"].ulCodePageRange2 = 0
    font["OS/2"].usFirstCharIndex = 0xF020
    font["OS/2"].usLastCharIndex = 0xF0FF
    for rec in font["name"].names:
        if rec.nameID in (1, 4, 16):
            rec.string = "Parchment Serif Sym"
        elif rec.nameID == 6:
            rec.string = "ParchmentSerifSym"
    buf = io.BytesIO()
    font.save(buf)
    font = TTFont(io.BytesIO(buf.getvalue()))
    return buf.getvalue(), font, metrics


def wrap(text, width, size, adv):
    words, lines, cur = text.split(" "), [], ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if adv(trial) * size / 1000 <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def helv(text):
    return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def make(variant, data, font, metrics):
    upm = font["head"].unitsPerEm
    gid = {ch: m[0] for ch, m in metrics.items()}
    w1000 = {ch: m[1] for ch, m in metrics.items()}

    def adv(text):
        return sum(w1000[ch] for ch in text)

    cid = variant in ("A", "C", "D", "E")
    tj = variant in ("D", "E")  # XeTeX-style: no space glyphs, word gaps are TJ offsets

    def show(text):
        if not tj:
            return enc(text) + " Tj"
        parts = [enc(word) for word in text.split(" ")]
        return "[" + f" {-w1000[' ']} ".join(parts) + "] TJ"

    def enc(text):
        if cid:
            return "<" + "".join(f"{gid[ch]:04X}" for ch in text) + ">"
        return "<" + text.encode("cp1252").hex().upper() + ">"

    pdf = pikepdf.new()
    ff = pdf.make_stream(data)
    ff["/Length1"] = len(data)
    head = font["head"]
    scale = 1000 / upm
    desc = pikepdf.Dictionary(
        Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name("/" + FONT_NAME), Flags=4,
        FontBBox=[round(head.xMin * scale), round(head.yMin * scale), round(head.xMax * scale), round(head.yMax * scale)],
        ItalicAngle=0, Ascent=891, Descent=-216, CapHeight=662, StemV=80, FontFile2=ff)
    if cid:
        warr = []
        for ch in sorted(gid, key=lambda c: gid[c]):
            warr += [gid[ch], [w1000[ch]]]
        cidfont = pikepdf.Dictionary(
            Type=pikepdf.Name.Font, Subtype=pikepdf.Name.CIDFontType2, BaseFont=pikepdf.Name("/" + FONT_NAME),
            CIDSystemInfo=pikepdf.Dictionary(Registry=pikepdf.String("Adobe"), Ordering=pikepdf.String("Identity"), Supplement=0),
            FontDescriptor=pdf.make_indirect(desc), DW=1000, W=warr, CIDToGIDMap=pikepdf.Name.Identity)
        body = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type0,
                                  BaseFont=pikepdf.Name("/" + FONT_NAME), Encoding=pikepdf.Name("/Identity-H"),
                                  DescendantFonts=[pdf.make_indirect(cidfont)])
        if variant == "A":
            # "Identity" ToUnicode: every code maps to the same number as Unicode.
            ranges = [f"<{hi:02X}00> <{hi:02X}FF> <{hi:02X}00>" for hi in range(0, 0x0A)]
            cm = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
                  "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
                  "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
                  "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
                  f"{len(ranges)} beginbfrange\n" + "\n".join(ranges) + "\nendbfrange\n"
                  "endcmap\nCMapName currentdict /CMapType 2 def\nend\nend\n")
            body["/ToUnicode"] = pdf.make_stream(cm.encode())
        if variant in ("D", "E"):
            if variant == "D":
                # xdvipdfmx-style reverse map of the (3,0) cmap: GID -> U+F0xx.
                pairs = [f"<{gid[ch]:04X}> <{0xF000 + ch.encode('cp1252')[0]:04X}>"
                         for ch in sorted(gid, key=lambda c: gid[c])]
            else:
                # Identity map listed glyph by glyph: GID -> same number.
                pairs = [f"<{gid[ch]:04X}> <{gid[ch]:04X}>" for ch in sorted(gid, key=lambda c: gid[c])]
            chunks = [pairs[i:i + 100] for i in range(0, len(pairs), 100)]
            cm = ("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
                  "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
                  "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
                  "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
                  + "".join(f"{len(c)} beginbfchar\n" + "\n".join(c) + "\nendbfchar\n" for c in chunks)
                  + "endcmap\nCMapName currentdict /CMapType 2 def\nend\nend\n")
            body["/ToUnicode"] = pdf.make_stream(cm.encode())
    else:
        widths = [w1000.get(bytes([c]).decode("cp1252", "replace"), 0) if c >= 32 else 0 for c in range(32, 256)]
        body = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.TrueType,
                                  BaseFont=pikepdf.Name("/" + FONT_NAME), FirstChar=32, LastChar=255,
                                  Widths=widths, FontDescriptor=pdf.make_indirect(desc))
    body = pdf.make_indirect(body)
    helvf = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                                 BaseFont=pikepdf.Name.Helvetica,
                                                 Encoding=pikepdf.Name.WinAnsiEncoding))
    truth = []
    width = W - LEFT - RIGHT
    for n, page in enumerate(PAGES):
        ops = []
        ops.append(f"BT /F2 8 Tf {W / 2 - 60:.2f} {H - 40:.2f} Td {helv(HEADER)} Tj ET")
        y = H - TOP
        if page["heading"]:
            y -= 30
            ops.append(f"BT /F1 {HEAD_SIZE} Tf {LEFT:.2f} {y:.2f} Td {show(page['heading'])} ET")
            y -= 34
        for p in page["paras"]:
            for i, line in enumerate(wrap(p, width - 14, SIZE, adv)):
                x = LEFT + (14 if i == 0 else 0)
                ops.append(f"BT /F1 {SIZE} Tf {x:.2f} {y:.2f} Td {show(line)} ET")
                y -= LEAD
        ops.append(f"BT /F2 9 Tf {W / 2 - 3:.2f} 36 Td ({n + 41}) Tj ET")
        truth.append("\n\n".join(([page["heading"]] if page["heading"] else []) + page["paras"]))
        pg = pikepdf.Page(pikepdf.Dictionary(
            Type=pikepdf.Name.Page, MediaBox=[0, 0, W, H],
            Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=body, F2=helvf)),
            Contents=pdf.make_stream("\n".join(ops).encode())))
        pdf.pages.append(pg)
    pdf.docinfo["/Producer"] = pikepdf.String("Microsoft: Print To PDF")
    pdf.docinfo["/Title"] = pikepdf.String("The Ledger of Reed Marsh")
    pdf.save(HERE / f"v{variant}.pdf")
    return truth


def main():
    data, font, metrics = build_font()
    truth = None
    for v in (sys.argv[1:] or ["A", "B", "C", "D", "E"]):
        truth = make(v, data, font, metrics)
    (HERE / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
