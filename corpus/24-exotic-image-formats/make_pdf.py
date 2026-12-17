"""Generate the 24-exotic-image-formats corpus PDFs (synthetic, deterministic).

A 6-page natural-history society handbook (Letter, Liberation Serif, native
text layer on every page) whose figures use the image encodings that real
print/prepress and camera workflows leave in PDFs:

  p1 cover photo: CMYK JPEG (Adobe APP14, inverted, /Decode [1 0 ...]) in an
     /ICCBased N=4 colour space with an embedded CMYK output profile
  p2 fig 1: camera JPEG with an embedded Adobe RGB (1998) ICC profile in its
     APP2 segment, placed raw as /DeviceRGB (reportlab/fpdf/iText style)
  p3 fig 2: 16-bit RGB FlateDecode image with a 16-bit /SMask (soft shadow);
     fig 3: an INLINE image (BI/ID/EI, abbreviated keys, Indexed palette)
  p4 fig 4: stencil /ImageMask (1-bit engraving painted in sepia)
  p5 fig 5: JPEG 2000 (/JPXDecode, colour space from the JP2 header);
     fig 6: /Indexed palette image over an /ICCBased (sRGB) base
  p6 fig 7: /Lab colour space image (wing colour chart)

Variants (argv[2], default "A"):
  A  everything above (moth-handbook-A.pdf)
  B  same text; every photo is a camera JPEG placed raw as /DeviceRGB with an
     embedded wide-gamut ICC profile (Adobe RGB / ProPhoto / Display P3-like)
  C  as B but every photo carries a Display P3 profile (phone photos): the
     colour shift stays under BookTr's own 12-level audit, so it "succeeds"

Usage: toolsvenv/bin/python make_pdf.py [OUTDIR] [A|B|C]
"""
from __future__ import annotations

import io
import math
import random
import struct
import sys
import zlib
from pathlib import Path

import pikepdf
from PIL import Image, ImageCms, ImageDraw, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("Serif", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SerifB", FONTS + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("SerifI", FONTS + "LiberationSerif-Italic.ttf"))

W, H = letter
M = 72

# ---------------------------------------------------------------- ICC profiles


def _s15(v):
    return struct.pack(">i", round(v * 65536))


def _tag_desc(text):
    t = text.encode("ascii") + b"\0"
    return b"desc" + b"\0" * 4 + struct.pack(">I", len(t)) + t + b"\0" * 4 + b"\0" * 4 + b"\0" * 3 + b"\0" * 67


def _tag_text(text):
    return b"text" + b"\0" * 4 + text.encode("ascii") + b"\0"


def _tag_xyz(x, y, z):
    return b"XYZ " + b"\0" * 4 + _s15(x) + _s15(y) + _s15(z)


def _tag_curv(gamma):
    return b"curv" + b"\0" * 4 + struct.pack(">I", 1) + struct.pack(">H", round(gamma * 256)) + b"\0\0"


def _profile(cls, space, pcs, tags):
    """ICC v2.1 profile from [(sig, data)] (shared data allowed)."""
    count = len(tags)
    offset = 128 + 4 + 12 * count
    table, body, seen = b"", b"", {}
    for sig, data in tags:
        if data in seen:
            off, size = seen[data]
        else:
            while (offset + len(body)) % 4:
                body += b"\0"
            off, size = offset + len(body), len(data)
            seen[data] = (off, size)
            body += data
        table += sig + struct.pack(">II", off, size)
    total = offset + len(body)
    header = (struct.pack(">I", total) + b"lcms" + struct.pack(">I", 0x02100000) + cls + space + pcs
              + struct.pack(">6H", 2024, 3, 1, 12, 0, 0) + b"acsp" + b"MSFT" + b"\0" * 4
              + b"\0" * 8 + b"\0" * 8 + struct.pack(">I", 0)
              + _s15(.9642) + _s15(1.0) + _s15(.8249) + b"lcms" + b"\0" * 16 + b"\0" * 28)
    assert len(header) == 128
    return header + struct.pack(">I", count) + table + body


def rgb_profile(name, primaries, gamma):
    curve = _tag_curv(gamma)
    (rx, ry, rz), (gx, gy, gz), (bx, by, bz) = primaries
    return _profile(b"mntr", b"RGB ", b"XYZ ", [
        (b"desc", _tag_desc(name)), (b"cprt", _tag_text("No copyright, use freely")),
        (b"wtpt", _tag_xyz(.9642, 1.0, .8249)),
        (b"rXYZ", _tag_xyz(rx, ry, rz)), (b"gXYZ", _tag_xyz(gx, gy, gz)), (b"bXYZ", _tag_xyz(bx, by, bz)),
        (b"rTRC", curve), (b"gTRC", curve), (b"bTRC", curve)])


ADOBE_RGB = rgb_profile("Adobe RGB (1998)", [(.6097, .3111, .0195), (.2053, .6257, .0609), (.1492, .0632, .7446)], 563 / 256)
PROPHOTO = rgb_profile("ProPhoto RGB", [(.7977, .2880, 0.0), (.1352, .7119, .0001), (.0313, .0001, .8249)], 1.8)
DISPLAY_P3 = rgb_profile("Display P3", [(.5151, .2412, -.0011), (.2920, .6922, .0419), (.1571, .0666, .7841)], 2.2)
SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()

_LAB = ImageCms.createProfile("LAB")
_SRGB = ImageCms.createProfile("sRGB")
_TO_LAB = ImageCms.buildTransform(_SRGB, _LAB, "RGB", "LAB")
_FROM_LAB = ImageCms.buildTransform(_LAB, _SRGB, "LAB", "RGB")


def _lut8(inputs, outputs, grid, fn):
    data = b"mft1" + b"\0" * 4 + bytes([inputs, outputs, grid, 0])
    data += b"".join(_s15(v) for v in (1, 0, 0, 0, 1, 0, 0, 0, 1))
    data += bytes(range(256)) * inputs
    clut = bytearray()
    for idx in range(grid ** inputs):
        coords = []
        for _ in range(inputs):
            coords.append(idx % grid / (grid - 1))
            idx //= grid
        clut += bytes(fn(coords[::-1]))
    data += bytes(clut) + bytes(range(256)) * outputs
    return data


def _cmyk_to_lab(c):
    cc, mm, yy, kk = c
    rgb = tuple(round(255 * (1 - min(1, v * .92 + kk * .9))) for v in (cc, mm, yy))
    lab = ImageCms.applyTransform(Image.new("RGB", (1, 1), rgb), _TO_LAB).getpixel((0, 0))
    return lab


def _lab_to_cmyk(c):
    lab = tuple(round(v * 255) for v in c)
    r, g, b = ImageCms.applyTransform(Image.new("LAB", (1, 1), lab), _FROM_LAB).getpixel((0, 0))
    cmy = [1 - v / 255 for v in (r, g, b)]
    k = min(cmy) * .6
    return [round(255 * max(0, min(1, (v - k * .9) / .92))) for v in cmy] + [round(255 * k)]


CMYK_PROFILE = _profile(b"prtr", b"CMYK", b"Lab ", [
    (b"desc", _tag_desc("Coated Offset (synthetic FOGRA39-like)")), (b"cprt", _tag_text("No copyright, use freely")),
    (b"wtpt", _tag_xyz(.9642, 1.0, .8249)),
    (b"A2B0", _lut8(4, 3, 5, _cmyk_to_lab)), (b"B2A0", _lut8(3, 4, 9, _lab_to_cmyk))])

# --------------------------------------------------------------------- artwork


def photo(w, h, seed):
    """A night photo of a moth on bark: saturated, gradients, texture."""
    r = random.Random(seed)
    img = Image.new("RGB", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            t = (x + y) / (w + h)
            px[x, y] = (int(60 + 120 * t), int(30 + 60 * math.sin(x / 23.0) ** 2), int(140 - 90 * t))
    d = ImageDraw.Draw(img)
    for _ in range(60):
        x, y = r.randrange(w), r.randrange(h)
        d.line([(x, y), (x + r.randrange(-40, 40), y + r.randrange(20, 90))],
               fill=(r.randrange(40, 110), r.randrange(20, 60), r.randrange(10, 40)), width=r.randrange(2, 6))
    cx, cy = w // 2, h // 2
    d.polygon([(cx, cy), (cx - w // 3, cy - h // 4), (cx - w // 4, cy + h // 5)], fill=(230, 120, 20))
    d.polygon([(cx, cy), (cx + w // 3, cy - h // 4), (cx + w // 4, cy + h // 5)], fill=(225, 110, 25))
    d.ellipse([cx - w // 3 + 30, cy - h // 6, cx - w // 3 + 70, cy - h // 6 + 40], fill=(20, 160, 60))
    d.ellipse([cx + w // 3 - 70, cy - h // 6, cx + w // 3 - 30, cy - h // 6 + 40], fill=(20, 160, 60))
    d.ellipse([cx - 12, cy - 50, cx + 12, cy + 60], fill=(70, 40, 20))
    return img.filter(ImageFilter.GaussianBlur(1.2))


def diagram16(w, h):
    """Light-trap diagram as 16-bit RGB + 16-bit soft-shadow alpha."""
    base = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(base)
    d.rectangle([w * .2, h * .55, w * .8, h * .92], fill=(90, 110, 140), outline=(20, 30, 50), width=6)
    d.polygon([(w * .3, h * .55), (w * .5, h * .25), (w * .7, h * .55)], fill=(200, 220, 255), outline=(20, 30, 50))
    d.ellipse([w * .42, h * .08, w * .58, h * .3], fill=(250, 240, 120), outline=(120, 100, 0), width=4)
    for k in range(10):
        a = k * math.pi / 5
        d.line([(w * .5 + 70 * math.cos(a), h * .19 + 70 * math.sin(a)),
                (w * .5 + 110 * math.cos(a), h * .19 + 110 * math.sin(a))], fill=(230, 180, 0), width=4)
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    md.rectangle([w * .2, h * .55, w * .8, h * .92], fill=255)
    md.polygon([(w * .3, h * .55), (w * .5, h * .25), (w * .7, h * .55)], fill=255)
    md.ellipse([w * .42, h * .08, w * .58, h * .3], fill=255)
    for k in range(10):
        a = k * math.pi / 5
        md.line([(w * .5 + 70 * math.cos(a), h * .19 + 70 * math.sin(a)),
                 (w * .5 + 110 * math.cos(a), h * .19 + 110 * math.sin(a))], fill=255, width=4)
    shadow = mask.filter(ImageFilter.GaussianBlur(14)).point(lambda v: v * 0.55)
    alpha = Image.eval(Image.merge("RGB", (mask, shadow, shadow)), lambda v: v).split()
    alpha = Image.composite(mask, alpha[1], mask)
    rgb16 = bytearray()
    for (r, g, b) in base.get_flattened_data():
        for v in (r, g, b):
            rgb16 += struct.pack(">H", v * 257)
    a16 = bytearray()
    for v in alpha.get_flattened_data():
        a16 += struct.pack(">H", v * 257)
    return bytes(rgb16), bytes(a16)


def engraving(w, h):
    """1-bit hatched line engraving of a moth (1 = ink after /Decode [1 0])."""
    img = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(img)
    cx, cy = w // 2, h // 2
    for side in (-1, 1):
        wing = [(cx, cy - 20), (cx + side * w * .45, cy - h * .38), (cx + side * w * .42, cy + h * .05),
                (cx + side * w * .2, cy + h * .4), (cx, cy + 30)]
        d.polygon(wing, outline=1)
        d.line(wing + [wing[0]], fill=1, width=3)
        for k in range(0, int(w * .45), 9):
            x = cx + side * k
            d.line([(x, cy - h * .3 + k * .25), (x + side * 8, cy + h * .25 - k * .3)], fill=1, width=2)
    d.ellipse([cx - 14, cy - 70, cx + 14, cy + 80], fill=1)
    d.line([(cx - 6, cy - 70), (cx - 50, cy - 160)], fill=1, width=3)
    d.line([(cx + 6, cy - 70), (cx + 50, cy - 160)], fill=1, width=3)
    return img


def map_indexed(w, h, seed):
    r = random.Random(seed)
    palette = [(250, 248, 240), (190, 220, 190), (120, 170, 110), (60, 110, 60), (40, 90, 170), (200, 40, 40),
               (240, 200, 80), (30, 30, 30)]
    img = Image.new("P", (w, h), 0)
    d = ImageDraw.Draw(img)
    for _ in range(30):
        x, y = r.randrange(w), r.randrange(h)
        d.ellipse([x - 40, y - 30, x + r.randrange(20, 80), y + r.randrange(20, 60)], fill=r.choice([1, 2, 3]))
    d.line([(0, h * .7), (w * .3, h * .6), (w * .6, h * .75), (w, h * .5)], fill=4, width=8)
    for _ in range(25):
        x, y = r.randrange(20, w - 20), r.randrange(20, h - 20)
        d.ellipse([x - 7, y - 7, x + 7, y + 7], fill=5, outline=7)
    d.rectangle([0, 0, w - 1, h - 1], outline=7, width=3)
    return img, palette


def lab_chart(w, h):
    """Lab colour chart of wing morphs: L, a, b bytes (a/b with Range [-128 127])."""
    cells = [(70, 40, 60), (55, 60, 45), (40, -30, 30), (80, -10, 70), (30, 20, -40), (65, 5, 10),
             (85, 0, 0), (25, 0, 0), (60, 45, -30), (75, 25, 75), (45, -45, -10), (50, 10, 50)]
    data = bytearray()
    cols, rows = 4, 3
    for y in range(h):
        for x in range(w):
            L, a, b = cells[(y * rows // h) * cols + x * cols // w]
            edge = (x % (w // cols) < 4) or (y % (h // rows) < 4)
            if edge:
                L, a, b = 100, 0, 0
            data += bytes([round(L * 255 / 100), a + 128, b + 128])
    return bytes(data)


def cmyk_jpeg(img: Image.Image, q=88) -> bytes:
    buf = io.BytesIO()
    img.convert("CMYK").save(buf, "JPEG", quality=q, icc_profile=CMYK_PROFILE)
    return buf.getvalue()


def icc_jpeg(img: Image.Image, profile: bytes, q=90) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=q, icc_profile=profile, subsampling=0)
    return buf.getvalue()


# ------------------------------------------------------------------------ text

TEXT = [
    # page 1: title page with cover photo
    [("title", "Moths of the Mendip Hedgerows"),
     ("sub", "A Field Recorder's Handbook"),
     ("by", "Somerset Moth Group, Recording Committee"),
     ("FIG", "cover", (M + 36, 250, W - 2 * M - 72, 300)),
     ("small", "Cover: a Large Emerald resting on hawthorn bark near Priddy, photographed at the trap.")],
    # page 2
    [("h", "1. Why We Record Moths at Night"),
     ("p", "Most of the county's moths fly after dusk, when a single warm evening in July can bring more than two hundred species to a lit sheet in a quiet lane. Records gathered by volunteers since 1979 now show which hedgerows still hold the old woodland species and which have lost them."),
     ("p", "A record needs only four things: what you saw, where, when and who saw it. Everything else in this handbook is advice on doing those four things well, so that a sighting from a garden in Wells carries the same weight as one from a nature reserve."),
     ("FIG", "fig1", (M + 54, 0, W - 2 * M - 108, 215)),
     ("cap", "Figure 1. A Burnished Brass on the egg-tray of a garden trap, photographed by flash at midnight."),
     ("p", "Please send records at least once a year, ideally before the end of November, so that the county recorder can check unusual species against the specimens and photographs held by the group.")],
    # page 3
    [("h", "2. Building and Running a Light Trap"),
     ("p", "A light trap is simply a bright lamp above a box of egg-trays. Moths circle the lamp, tire, and drop through the funnel into the dark box where they settle in the trays until morning. No moth is harmed if the box is shaded and emptied before the sun reaches it."),
     ("FIG", "fig2", (M + 90, 0, W - 2 * M - 180, 200)),
     ("cap", "Figure 2. Cross-section of a Robinson-pattern trap: lamp, cone, funnel and collecting box."),
     ("p", "Mains-powered mercury vapour lamps attract the most moths, but battery actinic tubes are lighter to carry into the hills and do not disturb the neighbours. Whichever you choose, note the lamp type on every recording sheet."),
     ("FIG", "fig3", (M + 126, 0, W - 2 * M - 252, 110)),
     ("cap", "Figure 3. Average nightly catch by lamp type, Chewton Mendip trials, 2019 to 2023.")],
    # page 4
    [("h", "3. Identifying the Common Species"),
     ("p", "Begin with the forty species that make up most of any summer catch. The engraving below, reproduced from the group's first handbook of 1932, shows the wing pattern of the Lesser Yellow Underwing, the moth beginners most often confuse with its larger cousin."),
     ("FIG", "fig4", (M + 72, 0, W - 2 * M - 144, 250)),
     ("cap", "Figure 4. Lesser Yellow Underwing, upper side, after an engraving by Hilda Marchant."),
     ("p", "Look first at the size, then at the dark mark near the tip of the forewing, and only then at the hindwing colour, which is hidden when the moth is at rest. If in doubt, photograph the moth from above and keep it cool until the recorder replies.")],
    # page 5
    [("h", "4. Recording Sheets and Distribution Maps"),
     ("p", "Every sheet carries a six-figure grid reference, the date of the night the trap was set rather than the morning it was emptied, and the names of everyone present. Sheets without a grid reference cannot be mapped and are returned to the sender."),
     ("FIG", "fig5", (M + 72, 0, W - 2 * M - 144, 170)),
     ("cap", "Figure 5. The trap site at Ebbor Gorge on a mild September evening."),
     ("p", "The distribution maps published each spring show every one-kilometre square with a record of the species since the year 2000. Red dots mark the squares recorded last year."),
     ("FIG", "fig6", (M + 108, 0, W - 2 * M - 216, 150)),
     ("cap", "Figure 6. Records of the Scarlet Tiger in the Mendip hills, 2000 to 2023.")],
    # page 6
    [("h", "5. Colour Forms and Wing Wear"),
     ("p", "Many species vary in colour from one valley to the next, and worn moths late in the season can look quite unlike the fresh specimens in the field guides. The chart below gives the standard colour references the group uses when describing an unusual form on the recording sheet."),
     ("FIG", "fig7", (M + 90, 0, W - 2 * M - 180, 150)),
     ("cap", "Figure 7. Standard colour references for wing forms, numbered from top left."),
     ("p", "When you have finished a season of recording, send the sheets to the county recorder at the address on the back of the annual report, and keep a copy for yourself. Thank you for every record you send.")],
]

STYLE = {"title": ("SerifB", 28, 36), "sub": ("SerifI", 18, 26), "by": ("Serif", 13, 20),
         "small": ("SerifI", 10, 13), "h": ("SerifB", 16, 26), "p": ("Serif", 11.5, 15),
         "cap": ("SerifI", 10, 13)}


def wrap(text, font, size, width):
    words, lines, line = text.split(), [], ""
    for w in words:
        trial = (line + " " + w).strip()
        if pdfmetrics.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = w
        else:
            line = trial
    return lines + [line]


def layout(variant):
    """Draw the text with reportlab; return {fig: (page, x, y, w, h)} slots."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter, pageCompression=1)
    c.setTitle("Moths of the Mendip Hedgerows")
    c.setAuthor("Somerset Moth Group")
    c.setCreator("Microsoft Word for Microsoft 365")
    slots = {}
    for pno, items in enumerate(TEXT):
        y = H - M - (80 if pno == 0 else 0)
        for kind, *rest in items:
            if kind == "FIG":
                name, (x, _, w, h) = rest
                y -= 8
                slots[name] = (pno, x, y - h, w, h)
                y -= h + 8
                continue
            text = rest[0]
            font, size, lead = STYLE[kind]
            c.setFont(font, size)
            centred = kind in ("title", "sub", "by", "small", "cap")
            for line in wrap(text, font, size, W - 2 * M):
                y -= lead
                if centred:
                    c.drawCentredString(W / 2, y, line)
                else:
                    c.drawString(M, y, line)
            y -= 8 if kind != "title" else 4
        assert y > M - 10, (pno, y)
        c.setFont("Serif", 9)
        c.drawCentredString(W / 2, 40, str(pno + 1))
        c.showPage()
    c.save()
    return buf.getvalue(), slots


def place(pdf, page, name, xobj, x, y, w, h):
    if "/XObject" not in page.Resources:
        page.Resources.XObject = pikepdf.Dictionary()
    page.Resources.XObject[name] = xobj
    page.contents_add(pikepdf.Stream(pdf, f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {y:.2f} cm /{name[1:]} Do Q\n".encode()), prepend=False)


def build(variant: str, out: Path):
    base, slots = layout(variant)
    pdf = pikepdf.open(io.BytesIO(base))
    pages = pdf.pages

    def fig_page(name):
        pno, x, y, w, h = slots[name]
        return pages[pno], x, y, w, h

    if variant == "A":
        # p1 cover: CMYK JPEG (Adobe inverted) in ICCBased N=4
        pg, x, y, w, h = fig_page("cover")
        img = photo(720, 480, 1)
        icc = pikepdf.Stream(pdf, CMYK_PROFILE)
        icc.N = 4
        icc.Alternate = pikepdf.Name.DeviceCMYK
        xo = pikepdf.Stream(pdf, cmyk_jpeg(img))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.BitsPerComponent = 720, 480, 8
        xo.ColorSpace = pikepdf.Array([pikepdf.Name.ICCBased, icc])
        xo.Decode = pikepdf.Array([1, 0] * 4)
        xo.Filter = pikepdf.Name.DCTDecode
        place(pdf, pg, "/ImCover", xo, x, y, w, h)

        # p2 fig1: camera JPEG with Adobe RGB ICC in APP2, placed as DeviceRGB
        pg, x, y, w, h = fig_page("fig1")
        ph = round(800 * h / w)  # placed at its own aspect ratio, as a layout program does
        xo = pikepdf.Stream(pdf, icc_jpeg(photo(800, ph, 2), ADOBE_RGB))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.BitsPerComponent = 800, ph, 8
        xo.ColorSpace = pikepdf.Name.DeviceRGB
        xo.Filter = pikepdf.Name.DCTDecode
        place(pdf, pg, "/ImFig1", xo, x, y, w, h)

        # p3 fig2: 16-bit RGB + 16-bit SMask
        pg, x, y, w, h = fig_page("fig2")
        rgb16, a16 = diagram16(640, 500)
        sm = pikepdf.Stream(pdf, zlib.compress(a16, 9))
        sm.Type, sm.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        sm.Width, sm.Height, sm.BitsPerComponent = 640, 500, 16
        sm.ColorSpace, sm.Filter = pikepdf.Name.DeviceGray, pikepdf.Name.FlateDecode
        icc = pikepdf.Stream(pdf, SRGB)
        icc.N = 3
        xo = pikepdf.Stream(pdf, zlib.compress(rgb16, 9))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.BitsPerComponent = 640, 500, 16
        xo.ColorSpace = pikepdf.Array([pikepdf.Name.ICCBased, icc])
        xo.Filter, xo.SMask = pikepdf.Name.FlateDecode, sm
        place(pdf, pg, "/ImFig2", xo, x, y, w, h)

        # p3 fig3: inline image, abbreviated keys, Indexed RGB palette, Flate
        pg, x, y, w, h = fig_page("fig3")
        bw, bh = 180, 80
        chart = Image.new("P", (bw, bh), 0)
        cd = ImageDraw.Draw(chart)
        for k, val in enumerate((62, 34, 18, 9)):
            cd.rectangle([12 + k * 42, bh - 6 - val, 40 + k * 42, bh - 6], fill=1 + k)
        cd.line([(6, bh - 6), (bw - 4, bh - 6)], fill=5, width=2)
        cd.line([(6, 4), (6, bh - 6)], fill=5, width=2)
        pal = [(255, 255, 255), (200, 60, 40), (230, 150, 40), (90, 140, 200), (90, 170, 90), (20, 20, 20)]
        lookup = "".join("%02X%02X%02X" % c for c in pal)
        data = zlib.compress(chart.tobytes(), 9)
        inline = (f"q {w:.2f} 0 0 {h:.2f} {x:.2f} {y:.2f} cm\nBI /W {bw} /H {bh} /BPC 8 "
                  f"/CS [/I /RGB {len(pal) - 1} <{lookup}>] /F /Fl /L {len(data)}\nID ").encode() + data + b"\nEI Q\n"
        pg.contents_add(pikepdf.Stream(pdf, inline), prepend=False)

        # p4 fig4: stencil ImageMask painted sepia
        pg, x, y, w, h = fig_page("fig4")
        eng = engraving(560, 600)
        packed = eng.tobytes()  # PIL "1": 1 = white bit set -> here ink
        xo = pikepdf.Stream(pdf, zlib.compress(packed, 9))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.BitsPerComponent = 560, 600, 1
        xo.ImageMask = True
        xo.Decode = pikepdf.Array([1, 0])
        xo.Filter = pikepdf.Name.FlateDecode
        if "/XObject" not in pg.Resources:
            pg.Resources.XObject = pikepdf.Dictionary()
        pg.Resources.XObject.ImFig4 = xo
        pg.contents_add(pikepdf.Stream(pdf, f"q 0.42 0.26 0.13 rg {w:.2f} 0 0 {h:.2f} {x:.2f} {y:.2f} cm /ImFig4 Do Q\n".encode()), prepend=False)

        # p5 fig5: JPX, colour space from the JP2 header
        pg, x, y, w, h = fig_page("fig5")
        buf = io.BytesIO()
        photo(640, 300, 5).save(buf, "JPEG2000", quality_mode="rates", quality_layers=[30], irreversible=True)
        xo = pikepdf.Stream(pdf, buf.getvalue())
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height = 640, 300
        xo.Filter = pikepdf.Name.JPXDecode
        place(pdf, pg, "/ImFig5", xo, x, y, w, h)

        # p5 fig6: Indexed over ICCBased sRGB
        pg, x, y, w, h = fig_page("fig6")
        mimg, pal = map_indexed(480, 400, 6)
        icc = pikepdf.Stream(pdf, SRGB)
        icc.N = 3
        xo = pikepdf.Stream(pdf, zlib.compress(mimg.tobytes(), 9))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.BitsPerComponent = 480, 400, 8
        xo.ColorSpace = pikepdf.Array([pikepdf.Name.Indexed, pikepdf.Array([pikepdf.Name.ICCBased, icc]),
                                       len(pal) - 1, pikepdf.String(bytes(v for c in pal for v in c))])
        xo.Filter = pikepdf.Name.FlateDecode
        place(pdf, pg, "/ImFig6", xo, x, y, w, h)

        # p6 fig7: Lab image
        pg, x, y, w, h = fig_page("fig7")
        xo = pikepdf.Stream(pdf, zlib.compress(lab_chart(480, 240), 9))
        xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        xo.Width, xo.Height, xo.BitsPerComponent = 480, 240, 8
        xo.ColorSpace = pikepdf.Array([pikepdf.Name.Lab, pikepdf.Dictionary(
            WhitePoint=pikepdf.Array([.9505, 1.0, 1.089]), Range=pikepdf.Array([-128, 127, -128, 127]))])
        xo.Filter = pikepdf.Name.FlateDecode
        place(pdf, pg, "/ImFig7", xo, x, y, w, h)
    else:
        # B: every figure is a camera/phone JPEG placed raw as DeviceRGB with an
        # embedded wide-gamut profile in APP2 (and the cover as Display P3).
        profiles = {"cover": DISPLAY_P3, "fig1": DISPLAY_P3, "fig2": DISPLAY_P3, "fig3": DISPLAY_P3,
                    "fig4": DISPLAY_P3, "fig5": DISPLAY_P3, "fig6": DISPLAY_P3, "fig7": DISPLAY_P3} if variant == "C" else {
                    "cover": DISPLAY_P3, "fig1": ADOBE_RGB, "fig2": PROPHOTO, "fig3": ADOBE_RGB,
                    "fig4": DISPLAY_P3, "fig5": PROPHOTO, "fig6": ADOBE_RGB, "fig7": DISPLAY_P3}
        for k, (name, prof) in enumerate(profiles.items()):
            pg, x, y, w, h = fig_page(name)
            pw = 800
            ph = round(pw * h / w)
            xo = pikepdf.Stream(pdf, icc_jpeg(photo(pw, ph, 10 + k), prof))
            xo.Type, xo.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
            xo.Width, xo.Height, xo.BitsPerComponent = pw, ph, 8
            xo.ColorSpace = pikepdf.Name.DeviceRGB
            xo.Filter = pikepdf.Name.DCTDecode
            place(pdf, pg, "/Im" + name, xo, x, y, w, h)
    pdf.docinfo.Producer = "Microsoft: Print To PDF" if variant in "BC" else "Adobe PDF Library 17.0"
    pdf.save(out, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.disable)


if __name__ == "__main__":
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent
    variant = sys.argv[2] if len(sys.argv) > 2 else "A"
    build(variant, outdir / f"moth-handbook-{variant}.pdf")
    print("wrote", outdir / f"moth-handbook-{variant}.pdf")
