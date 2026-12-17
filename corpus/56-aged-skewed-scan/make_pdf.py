"""Generate the 56-aged-skewed-scan corpus PDFs (run with toolsvenv python).

An aged 1868 pamphlet scanned on a flatbed by library scanning software with
"high compression" (MRC, as ABBYY FineReader / Foxit / LuraTech / Xerox
scanners write it) and a searchable text layer:

  * the yellowed, foxed, low-contrast paper is a full-page 100 dpi colour JPEG
    (the MRC background layer), with the 3 degree skew of the leaf on the
    scanner glass and grey scanner-lid wedges in the corners;
  * the printed text is a 300 dpi 1-bit stencil (/ImageMask) filled with faded
    brown ink, cropped to its ink bounding box (MRC foreground layer);
  * a red library stamp and blue/pencil handwritten marginalia are their own
    coloured stencil masks (one MRC foreground layer per ink colour);
  * a woodcut illustration is a separate continuous-tone JPEG picture region;
  * the OCR text layer is invisible (Tr 3), one rotated Tm per line, as ABBYY
    writes it for a skewed page, including junk read from the handwriting.

Variants:
  aged-mrc.pdf        (case PDF) layered MRC as above
  aged-mrc-notext.pdf the same layers without an OCR text layer
  aged-flat.pdf       control: one flattened full-page JPEG per page + OCR layer
"""
from __future__ import annotations

import io
import json
import math
import random
import sys
import zlib
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
PW, PH = 378.0, 576.0          # 5.25 x 8 in pamphlet
SKEW = 3.0                      # degrees, counter-clockwise
DPI = 300
BG_DPI = 100
INK = (0.40, 0.33, 0.24)        # faded brown ink on yellow paper (low contrast)
STAMP = (0.72, 0.22, 0.20)
PENCIL = (0.38, 0.40, 0.55)     # blue-grey ink of the marginalia
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SERIF_I = "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"
HAND = "/usr/share/fonts/truetype/freefont/FreeSerifBoldItalic.ttf"

PAGES = [
    {   # title page
        "lines": [("A RAMBLE THROUGH", 22, "b", "c"), ("THE FENS", 22, "b", "c"), ("", 12, "r", "c"),
                  ("Letters on Country Life", 13, "i", "c"), ("written to a Friend in Town", 13, "i", "c"),
                  ("", 30, "r", "c"), ("BY", 10, "r", "c"), ("THOMAS ARKWRIGHT", 13, "r", "c"),
                  ("", 70, "r", "c"), ("LONDON:", 10, "r", "c"),
                  ("PRINTED BY J. HADDON AND SONS,", 10, "r", "c"), ("1868.", 10, "r", "c")],
        "stamp": ("BOROUGH OF ELY", "PUBLIC LIBRARY", "WITHDRAWN"), "stamp_at": (250, 330),
        "hand": [("J. Miller, Jan. 1902", (60, 520))],
    },
    {
        "lines": "LETTER I.\nTHE morning broke grey and still over the low country, and I set out from the inn before the carrier had harnessed his horses. The road runs on a bank above the water, and from it one sees the whole level spread out like a map, with here and there a church tower standing up against the sky.\nI walked for two hours without meeting a soul, save an old man cutting reeds, who told me that the floods of the last winter had been the worst within his memory, and that half the parish had kept to their upper rooms for a fortnight.\nThe birds of the fen are its chief glory. I counted eleven herons in a single meadow, each standing motionless at the edge of a dyke, and the larks rose singing from the very edge of the path.",
        "hand": [("see p. 41!", (10, 150)), ("true", (12, 360))],
    },
    {
        "woodcut": True,
        "lines": "Fig. 1. The pumping mill at Stretham.\nIt is a strange thing to stand beside the great engine and to think that all this green country was once a waste of water and sedge. The mill lifts the water from the drains into the river, and the river carries it slowly to the sea.\nThe keeper, a kindly man named Rowell, showed me the boilers and the great beam, and spoke of the engine as if it were a living creature that needed rest.",
        "stamp": ("BOROUGH OF ELY", "PUBLIC LIBRARY", "REF."), "stamp_at": (255, 520),
    },
    {
        "lines": "LETTER II.\nYOU ask me whether I do not find the fen dull after the bustle of town. I answer that I have never been less dull in my life. There is always something to watch: the sky, which here fills three parts of the view, the long lines of cattle moving home at dusk, or the barges creeping along the river with their brown sails.\nThe people are slow of speech but quick of kindness, and I have been asked into more cottages in a week than I could enter in a year at home. Of their customs and their stories I shall write to you at length in my next letter.",
        "hand": [("cf. Defoe", (10, 210)), ("Ely 1903", (300, 548))],
    },
]

TRUTH_NOTE = "Body paragraphs per page (what a correct OCR returns), for reference."


def font(style, size_pt):
    path = {"b": SERIF_B, "i": SERIF_I, "r": SERIF}[style]
    return ImageFont.truetype(path, round(size_pt * DPI / 72))


def px(v):
    return round(v * DPI / 72)


def wrap(text, fnt, width_px, draw):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if draw.textlength(trial, font=fnt) <= width_px or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def layout(spec):
    """Return text lines with (x, baseline_y, size, text, width) in unrotated pt, top-down."""
    probe = ImageDraw.Draw(Image.new("1", (10, 10)))
    out, y = [], 70.0
    left, right = 52.0, PW - 46.0
    if isinstance(spec["lines"], list):
        y = 90.0
        for text, size, style, _ in spec["lines"]:
            fnt = font(style, size)
            y += size * 1.35
            if text:
                w = probe.textlength(text, font=fnt) * 72 / DPI
                out.append({"x": (PW - w) / 2, "y": y, "size": size, "text": text, "w": w, "style": style})
        return out, []
    paragraphs = spec["lines"].split("\n")
    figure = None
    if spec.get("woodcut"):
        figure = [80.0, 62.0, PW - 80.0, 250.0]
        y = figure[3] + 4
    size, lead = 10.5, 13.6
    fnt = font("r", size)
    for n, para in enumerate(paragraphs):
        if para.startswith("LETTER"):
            fh = font("b", 12)
            w = probe.textlength(para, font=fh) * 72 / DPI
            y += 18
            out.append({"x": (PW - w) / 2, "y": y, "size": 12, "text": para, "w": w, "style": "b"})
            y += 8
            continue
        if para.startswith("Fig."):
            fi = font("i", 9)
            w = probe.textlength(para, font=fi) * 72 / DPI
            y += 11
            out.append({"x": (PW - w) / 2, "y": y, "size": 9, "text": para, "w": w, "style": "i"})
            y += 8
            continue
        lines = wrap(para, fnt, px(right - left - 14), probe)
        for k, line in enumerate(lines):
            y += lead
            x = left + (14 if k == 0 else 0)
            w = probe.textlength(line, font=fnt) * 72 / DPI
            out.append({"x": x, "y": y, "size": size, "text": line, "w": w, "style": "r"})
    return out, ([figure] if figure else [])


def rotate_point(x, y):
    """Rotate a top-down pt point CCW by SKEW about the page centre (visual)."""
    a = math.radians(SKEW)
    cx, cy = PW / 2, PH / 2
    dx, dy = x - cx, cy - y          # to y-up
    rx = dx * math.cos(a) - dy * math.sin(a)
    ry = dx * math.sin(a) + dy * math.cos(a)
    return cx + rx, cy + ry          # PDF y-up coordinates


def blank_layer():
    return Image.new("L", (px(PW), px(PH)), 255)


def skew(layer, fill=255):
    return layer.rotate(SKEW, resample=Image.Resampling.BICUBIC, fillcolor=fill)


def draw_text_layer(lines):
    layer = blank_layer()
    d = ImageDraw.Draw(layer)
    for ln in lines:
        fnt = font(ln["style"], ln["size"])
        d.text((px(ln["x"]), px(ln["y"])), ln["text"], font=fnt, fill=0, anchor="ls")
    return layer


def woodcut(box, rng):
    w, h = px(box[2] - box[0]) * 2 // 3, px(box[3] - box[1]) * 2 // 3  # 200 dpi
    img = Image.new("RGB", (w, h), (226, 208, 160))
    d = ImageDraw.Draw(img)
    ink = (70, 55, 38)
    for yy in range(0, h // 2, 5):            # hatched sky
        d.line([(0, yy), (w, yy + rng.randint(-2, 2))], fill=ink, width=1 + (yy < h // 6))
    d.rectangle([0, h * 2 // 3, w, h], fill=(120, 100, 70))
    for yy in range(h * 2 // 3, h, 4):        # water
        d.line([(0, yy), (w, yy)], fill=(200, 180, 130), width=1)
    mx = w // 2                                # the engine house and chimney
    d.rectangle([mx - 90, h // 3, mx + 60, h * 2 // 3], fill=ink)
    d.rectangle([mx + 80, h // 8, mx + 100, h * 2 // 3], fill=ink)
    d.polygon([(mx - 100, h // 3), (mx - 15, h // 5), (mx + 70, h // 3)], fill=(60, 45, 30))
    for k in range(6):
        d.rectangle([mx - 75 + 22 * k, h // 3 + 25, mx - 63 + 22 * k, h // 3 + 45], fill=(226, 208, 160))
    for k in range(40):                        # reeds
        x = rng.randint(0, w)
        d.line([(x, h * 2 // 3), (x + rng.randint(-6, 6), h * 2 // 3 - rng.randint(15, 45))], fill=ink, width=2)
    img = img.filter(ImageFilter.GaussianBlur(.6))
    return img.rotate(SKEW, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(222, 203, 152))


def stamp_layer(words, at, rng):
    layer = blank_layer()
    s = Image.new("L", (px(110), px(110)), 255)
    d = ImageDraw.Draw(s)
    c = px(55)
    d.ellipse([px(3), px(3), px(107), px(107)], outline=0, width=px(2.2))
    d.ellipse([px(12), px(12), px(98), px(98)], outline=0, width=px(1))
    for k, word in enumerate(words):
        f = ImageFont.truetype(SERIF_B, px(9 if k < 2 else 13))
        d.text((c, c + px((k - 1) * 17)), word, font=f, fill=0, anchor="mm")
    s = s.rotate(-14, resample=Image.Resampling.BICUBIC, fillcolor=255)
    # Uneven stamping pressure: knock out ink at random.
    noise = Image.effect_noise(s.size, 90).point(lambda v: 255 if v > 175 else 0)
    s = Image.composite(Image.new("L", s.size, 255), s, noise.convert("L").point(lambda v: 255 - v))
    layer.paste(s, (px(at[0]), px(at[1] - 110)))
    return layer


def hand_layer(notes, rng):
    layer = blank_layer()
    d = ImageDraw.Draw(layer)
    for text, (x, y) in notes:
        f = ImageFont.truetype(HAND, px(10))
        cx = px(x)
        for ch in text:
            g = Image.new("L", (px(16), px(20)), 255)
            ImageDraw.Draw(g).text((px(2), px(15)), ch, font=f, fill=0, anchor="ls")
            g = g.rotate(rng.uniform(-12, 4), fillcolor=255)
            layer.paste(Image.new("L", g.size, 0), (cx, px(y) - px(15) + rng.randint(-6, 6)),
                        g.point(lambda v: 255 - v))
            cx += round(d.textlength(ch, font=f) * rng.uniform(.95, 1.15))
        # underline flourish
        d.line([(px(x), px(y) + px(3)), (cx, px(y) + px(2))], fill=0, width=px(.8))
    return layer


def paper(rng):
    w, h = px(PW) // 3, px(PH) // 3        # 100 dpi
    bed = Image.new("RGB", (w, h), (92, 92, 90))   # scanner lid
    leaf = Image.new("RGB", (w, h), (219, 200, 150))
    d = ImageDraw.Draw(leaf)
    for k in range(60):                     # darkened edges
        shade = round(60 * (1 - k / 60) ** 2)
        d.rectangle([k, k, w - 1 - k, h - 1 - k], outline=(219 - shade, 200 - shade - 8, 150 - shade - 18))
    for _ in range(70):                     # foxing spots
        x, y, r = rng.randint(0, w), rng.randint(0, h), rng.randint(1, 4)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(192 + rng.randint(-12, 8), 160, 108))
    d.ellipse([w * .55, h * .62, w * .95, h * .9], outline=(185, 160, 105), width=3)  # tide mark
    for k in range(18):                     # gutter shadow on the left
        d.line([(k, 0), (k, h)], fill=(120 + 5 * k, 105 + 5 * k, 70 + 4 * k))
    leaf = leaf.filter(ImageFilter.GaussianBlur(1.2))
    mask = Image.new("L", (w, h), 255).rotate(SKEW, fillcolor=0)
    leaf = leaf.rotate(SKEW, resample=Image.Resampling.BICUBIC, fillcolor=(92, 92, 90))
    bed.paste(leaf, (0, 0), mask)
    noise = Image.effect_noise((w, h), 10).convert("RGB")
    return Image.blend(bed, noise, .05)


def stencil(layer):
    """Crop a skewed 1-bit layer to its ink and return (pdf_image_stream_args, bbox_pt top-down)."""
    bw = layer.point(lambda v: 0 if v < 128 else 255).convert("1")
    box = bw.point(lambda v: 255 - v).getbbox()
    if not box:
        return None
    pad = 6
    box = (max(0, box[0] - pad), max(0, box[1] - pad), min(bw.width, box[2] + pad), min(bw.height, box[3] + pad))
    crop = bw.crop(box)
    return crop, [v * 72 / DPI for v in box]


def jpeg(img, quality=60):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def build(variant: str, out: Path) -> dict:
    rng = random.Random(56)
    pdf = pikepdf.new()
    helv = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                                BaseFont=pikepdf.Name.Helvetica,
                                                Encoding=pikepdf.Name.WinAnsiEncoding))
    truth = []
    for n, spec in enumerate(PAGES):
        lines, figures = layout(spec)
        truth.append([ln["text"] for ln in lines])
        text = skew(draw_text_layer(lines))
        stamp = skew(stamp_layer(spec["stamp"], spec["stamp_at"], rng)) if spec.get("stamp") else None
        hand = skew(hand_layer(spec["hand"], rng)) if spec.get("hand") else None
        bg = paper(rng)
        cut = woodcut(figures[0], rng) if figures else None
        xobjects, ops = {}, []
        if variant == "flat":
            page = bg.resize((px(PW) // 2, px(PH) // 2), Image.Resampling.BICUBIC)  # 150 dpi
            def tint(layer, color, strength=1.0):
                small = layer.resize(page.size, Image.Resampling.BOX)
                ink = Image.new("RGB", page.size, tuple(round(c * 255) for c in color))
                return small.point(lambda v: round(255 - (255 - v) * strength))
            if cut is not None:
                corner = rotate_point(figures[0][0], figures[0][1])
                pos = (round(min(rotate_point(figures[0][0], figures[0][3])[0], corner[0]) * 150 / 72),
                       round((PH - max(corner[1], rotate_point(figures[0][2], figures[0][1])[1])) * 150 / 72))
                page.paste(cut.resize((cut.width * 3 // 4, cut.height * 3 // 4)), pos)
            for layer, color in ((text, INK), (stamp, STAMP), (hand, PENCIL)):
                if layer is None:
                    continue
                m = tint(layer, color)
                page = Image.composite(page, Image.new("RGB", page.size, tuple(round(c * 255) for c in color)), m)
            xobjects["/Im0"] = pikepdf.Stream(pdf, jpeg(page, 55), Type=pikepdf.Name.XObject,
                                              Subtype=pikepdf.Name.Image, Width=page.width, Height=page.height,
                                              ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8,
                                              Filter=pikepdf.Name.DCTDecode)
            ops.append(f"q {PW} 0 0 {PH} 0 0 cm /Im0 Do Q")
        else:
            xobjects["/BG"] = pikepdf.Stream(pdf, jpeg(bg, 50), Type=pikepdf.Name.XObject,
                                             Subtype=pikepdf.Name.Image, Width=bg.width, Height=bg.height,
                                             ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8,
                                             Filter=pikepdf.Name.DCTDecode)
            ops.append(f"q {PW} 0 0 {PH} 0 0 cm /BG Do Q")
            if cut is not None:
                a = [rotate_point(x, y) for x, y in ((figures[0][0], figures[0][1]), (figures[0][2], figures[0][1]),
                                                       (figures[0][0], figures[0][3]), (figures[0][2], figures[0][3]))]
                x0, x1 = min(p[0] for p in a), max(p[0] for p in a)
                y0, y1 = min(p[1] for p in a), max(p[1] for p in a)
                xobjects["/Pic"] = pikepdf.Stream(pdf, jpeg(cut, 70), Type=pikepdf.Name.XObject,
                                                  Subtype=pikepdf.Name.Image, Width=cut.width, Height=cut.height,
                                                  ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8,
                                                  Filter=pikepdf.Name.DCTDecode)
                ops.append(f"q {x1 - x0:.2f} 0 0 {y1 - y0:.2f} {x0:.2f} {y0:.2f} cm /Pic Do Q")
            for name, layer, color in (("/FgText", text, INK), ("/FgRed", stamp, STAMP), ("/FgBlue", hand, PENCIL)):
                if layer is None:
                    continue
                got = stencil(layer)
                if not got:
                    continue
                crop, (l, t, r, b) = got
                xobjects[name] = pikepdf.Stream(pdf, zlib.compress(crop.tobytes(), 9), Type=pikepdf.Name.XObject,
                                                Subtype=pikepdf.Name.Image, Width=crop.width, Height=crop.height,
                                                ImageMask=True, BitsPerComponent=1,
                                                Filter=pikepdf.Name.FlateDecode)
                ops.append(f"q {color[0]} {color[1]} {color[2]} rg {r - l:.2f} 0 0 {b - t:.2f} {l:.2f} {PH - b:.2f} cm "
                           f"{name} Do Q")
        if variant != "mrc-notext":
            # ABBYY-style invisible OCR layer: one rotated line per Tm, fitted with Tz.
            a = math.radians(SKEW)
            c, s = math.cos(a), math.sin(a)
            ops.append("BT 3 Tr")
            junk = {"see p. 41!": "sec p. 4I1", "true": "tnie", "cf. Defoe": "cf Dcfoc", "Ely 1903": "E1y I9O3",
                    "J. Miller, Jan. 1902": "J. Mi1ler, Ja n. I902"}
            for ln in lines + [{"x": x, "y": y, "size": 10, "text": junk.get(t, t), "w": 6 * len(t)}
                               for t, (x, y) in spec.get("hand", [])]:
                x, y = rotate_point(ln["x"], ln["y"])
                txt = ln["text"].replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                natural = sum(.5 for _ in txt) * ln["size"]
                tz = max(50, min(200, 100 * ln["w"] / max(1, natural)))
                ops.append(f"/F1 {ln['size']} Tf {tz:.1f} Tz {c:.5f} {s:.5f} {-s:.5f} {c:.5f} {x:.2f} {y:.2f} Tm ({txt}) Tj")
            ops.append("ET")
        resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(xobjects))
        if variant != "mrc-notext":
            resources.Font = pikepdf.Dictionary(F1=helv)
        page = pikepdf.Page(pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, PW, PH],
                                               Resources=resources,
                                               Contents=pdf.make_stream("\n".join(ops).encode("latin-1"))))
        pdf.pages.append(page)
    pdf.docinfo["/Producer"] = "ABBYY FineReader 12 (MRC compression)"
    pdf.docinfo["/Creator"] = "Scanner: Plustek OpticBook 4800"
    pdf.docinfo["/Title"] = "A Ramble through the Fens (1868)"
    pdf.save(out, compress_streams=True)
    return {"pages": truth}


if __name__ == "__main__":
    targets = sys.argv[1:] or ["mrc", "mrc-notext", "flat"]
    for variant in targets:
        name = {"mrc": "aged-mrc.pdf", "mrc-notext": "aged-mrc-notext.pdf", "flat": "aged-flat.pdf"}[variant]
        info = build(variant, HERE / name)
        print(name, (HERE / name).stat().st_size)
    (HERE / "source-lines.json").write_text(json.dumps(info["pages"], indent=1), "utf-8")
