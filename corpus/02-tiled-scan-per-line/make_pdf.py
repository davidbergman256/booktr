"""Synthesize an image-only 'per-line raster' PDF like Edge / Word print-to-PDF
emits when a document is printed through a GDI driver that rasterizes each text
line separately (one XObject per line, width = inked width of that line), plus
one real photograph. No text layer at all.

usage: make_pdf.py OUT.pdf --mode gray|stencil|alpha --photo-frac F
"""
import argparse
import io
import math
import random
import zlib

import pikepdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DPI = 300
PT = DPI / 72
FONT = "/System/Library/Fonts/Supplemental/Times New Roman.ttf"
FONT_B = "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf"
FONT_I = "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf"

PAGES = [
    [("h", "Chapter Three"), ("h", "The Summer in Telč"),
     ("p", "We arrived in Telč on the last Friday of June, when the square was still wet from a morning storm "
           "and the arcades smelled of bread and cold stone. My grandmother had written the address on the back "
           "of an envelope, and she kept it folded inside her glove the whole journey from Brno."),
     ("p", "The house belonged to her cousin Marta, a widow who had taught piano at the local school for thirty "
           "years. She met us at the gate with a basket of cherries and a dog that refused to stop barking at my "
           "father's suitcase. Nobody ever explained what the dog had against that suitcase."),
     ("p", "That first evening we ate on the terrace behind the kitchen. Marta served potato soup with marjoram, "
           "then a plum cake so heavy that my brother claimed it could be used to anchor a boat. The adults talked "
           "about people I had never met, and I fell asleep listening to the swallows over the pond.")],
    [("p", "In the mornings Marta played scales in the front room while the rest of the house was still dark. "
           "She played them slowly, almost carefully, as if each note had to be checked before it could be let "
           "out of the window. Later I understood that she was practising for no one but herself."),
     ("p", "She liked to quote her old teacher in Czech and then translate for us, never quite the same way twice: "
           "„Kdo nic nedělá, nic nezkazí,“ she would say, and then add with a shrug that the Greeks had a better "
           "word for it, ἀρετή, which she wrote on a napkin and left on my plate."),
     ("p", "My father spent most of that week repairing the garden fence. He had no tools of his own, so he "
           "borrowed a hammer from the neighbour, a saw from the priest, and a box of nails from a man at the "
           "market who insisted on being paid in cigarettes. The fence was finished on Thursday and fell over on "
           "Saturday, which everyone agreed was a respectable result."),
     ("p", "My brother and I explored the town. We counted the gables on the square, ninety-one by his count and "
           "eighty-seven by mine, and we argued about it until supper.")],
    [("p", "On Sunday we walked out past the ponds to the chapel on the hill. Marta brought her camera, an old "
           "folding Zeiss with a cracked leather strap, and took the only photograph of that summer that survives."),
     ("img", None),
     ("c", "The ponds below the chapel, photographed by Marta in July."),
     ("p", "I still have the print. The corners are soft from being carried in a wallet for forty years, and "
           "somebody has written the date on the back in pencil, although the date is wrong.")],
    [("p", "We left on the second Monday of July. Marta stood at the gate exactly where she had met us, without "
           "the cherries this time, and the dog barked at the suitcase one last time for good measure."),
     ("p", "My grandmother cried on the train as far as Jihlava and then fell asleep with the envelope still "
           "folded in her glove. When we got home she put it in the drawer of the sewing table, where I found it "
           "again many years later, after she was gone."),
     ("p", "On the back, under the address, she had written a single line in her small, careful hand: "
           "remember the music in the mornings. I have tried to.")],
]


def fake_photo(w, h, seed=7):
    """A plausible scanned colour photo: sky, hills, pond reflection, grain."""
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h))
    px = img.load()
    horizon = int(h * 0.45)
    for y in range(h):
        for x in range(w):
            if y < horizon:
                t = y / horizon
                c = (int(120 + 90 * t), int(160 + 60 * t), int(210 + 30 * t))
            else:
                t = (y - horizon) / (h - horizon)
                c = (int(60 + 40 * t), int(100 + 30 * t), int(70 + 20 * t))
            px[x, y] = c
    d = ImageDraw.Draw(img)
    for k in range(5):
        cx = rnd.randint(0, w); r = rnd.randint(w // 6, w // 3)
        d.ellipse([cx - r, horizon - r // 2, cx + r, horizon + r // 2], fill=(50 + 10 * k, 90 + 8 * k, 50))
    d.rectangle([int(w * .1), int(h * .62), int(w * .9), int(h * .85)], fill=(80, 110, 140))
    d.polygon([(w * .62, horizon - h * .18), (w * .66, horizon - h * .3), (w * .70, horizon - h * .18)], fill=(230, 225, 210))
    d.rectangle([int(w * .62), int(horizon - h * .18), int(w * .70), int(horizon - h * .02)], fill=(235, 230, 215))
    noise = Image.effect_noise((w, h), 28).convert("RGB")
    img = Image.blend(img, noise, 0.12).filter(ImageFilter.GaussianBlur(1.2))
    # sepia-ish aging
    r, g, b = img.split()
    img = Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.05 + 12))), g, b.point(lambda v: int(v * .88))))
    return img


def wrap(text, font, max_px, draw):
    words, lines, cur = text.split(), [], ""
    for word in words:
        trial = (cur + " " + word).strip()
        if draw.textlength(trial, font=font) <= max_px:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def line_image(text, font, mode, indent_px=0):
    probe = ImageDraw.Draw(Image.new("L", (10, 10)))
    l, t, r, b = probe.textbbox((0, 0), text, font=font)
    asc, desc = font.getmetrics()
    w = int(r) + 4
    h = asc + desc + 6
    im = Image.new("L", (w, h), 255)
    ImageDraw.Draw(im).text((2, 3), text, font=font, fill=0)
    bbox = Image.eval(im, lambda v: 255 - v).getbbox()
    # crop horizontally to ink (varying width per line), keep fixed line height
    im = im.crop((bbox[0], 0, bbox[2], h))
    return im


def add_image(pdf, im, mode):
    if mode == "stencil":
        bw = im.point(lambda v: 0 if v < 140 else 255, "1")
        # ImageMask: 1 bits = paint with fill colour when Decode [1 0]... use default [0 1]: 0 paints
        raw = bw.tobytes()
        obj = pikepdf.Stream(pdf, zlib.compress(raw))
        obj.Type = pikepdf.Name.XObject; obj.Subtype = pikepdf.Name.Image
        obj.Width = im.width; obj.Height = im.height
        obj.ImageMask = True; obj.BitsPerComponent = 1
        obj.Filter = pikepdf.Name.FlateDecode
        return obj
    if mode == "alpha":
        # black RGB with an SMask carrying the glyph coverage (Edge print path)
        rgb = pikepdf.Stream(pdf, zlib.compress(bytes(im.width * im.height * 3)))
        alpha = Image.eval(im, lambda v: 255 - v)
        sm = pikepdf.Stream(pdf, zlib.compress(alpha.tobytes()))
        sm.Type = pikepdf.Name.XObject; sm.Subtype = pikepdf.Name.Image
        sm.Width = im.width; sm.Height = im.height; sm.ColorSpace = pikepdf.Name.DeviceGray
        sm.BitsPerComponent = 8; sm.Filter = pikepdf.Name.FlateDecode
        rgb.Type = pikepdf.Name.XObject; rgb.Subtype = pikepdf.Name.Image
        rgb.Width = im.width; rgb.Height = im.height; rgb.ColorSpace = pikepdf.Name.DeviceRGB
        rgb.BitsPerComponent = 8; rgb.Filter = pikepdf.Name.FlateDecode; rgb.SMask = sm
        return rgb
    obj = pikepdf.Stream(pdf, zlib.compress(im.tobytes()))
    obj.Type = pikepdf.Name.XObject; obj.Subtype = pikepdf.Name.Image
    obj.Width = im.width; obj.Height = im.height; obj.ColorSpace = pikepdf.Name.DeviceGray
    obj.BitsPerComponent = 8; obj.Filter = pikepdf.Name.FlateDecode
    return obj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--mode", default="gray", choices=["gray", "stencil", "alpha"])
    ap.add_argument("--photo-frac", type=float, default=0.25, help="photo area as fraction of page")
    args = ap.parse_args()

    W, H = 595.28, 841.89  # A4, as Word in Europe
    margin = 72
    body = ImageFont.truetype(FONT, int(11.5 * PT))
    head = ImageFont.truetype(FONT_B, int(20 * PT))
    cap = ImageFont.truetype(FONT_I, int(10 * PT))
    probe = ImageDraw.Draw(Image.new("L", (10, 10)))
    max_px = (W - 2 * margin) * PT

    pdf = pikepdf.new()
    pdf.docinfo["/Producer"] = "Microsoft: Print To PDF"
    pdf.docinfo["/Title"] = "Telc memoir - Microsoft Word"
    for pno, blocks in enumerate(PAGES, start=1):
        content, xobjs, n = [], {}, 0

        def place(im, x_pt, y_top_pt):
            nonlocal n
            n += 1
            name = f"/Im{n}"
            xobjs[name] = pdf.make_indirect(add_image(pdf, im, args.mode))
            w_pt, h_pt = im.width / PT, im.height / PT
            fill = "0 g " if args.mode == "stencil" else ""
            content.append(f"q {fill}{w_pt:.3f} 0 0 {h_pt:.3f} {x_pt:.3f} {H - y_top_pt - h_pt:.3f} cm {name} Do Q")
            return h_pt

        y = margin
        for kind, text in blocks:
            if kind == "h":
                im = line_image(text, head, args.mode)
                x = (W - im.width / PT) / 2
                y += place(im, x, y) + 6
                if text.startswith("The"):
                    y += 14
            elif kind == "p":
                lines = wrap(text, body, max_px - 18 * PT, probe)
                for i, ln in enumerate(lines):
                    im = line_image(ln, body, args.mode)
                    x = margin + (18 if i == 0 else 0)
                    y += place(im, x, y) + 1.5
                y += 8
            elif kind == "c":
                im = line_image(text, cap, args.mode)
                y += place(im, (W - im.width / PT) / 2, y) + 10
            elif kind == "img":
                area = args.photo_frac * W * H
                pw = min(W - 2 * margin, math.sqrt(area * 1.5))
                ph = area / pw
                photo = fake_photo(int(pw * 200 / 72), int(ph * 200 / 72))
                buf = io.BytesIO(); photo.save(buf, "JPEG", quality=85)
                st = pikepdf.Stream(pdf, buf.getvalue())
                st.Type = pikepdf.Name.XObject; st.Subtype = pikepdf.Name.Image
                st.Width = photo.width; st.Height = photo.height
                st.ColorSpace = pikepdf.Name.DeviceRGB; st.BitsPerComponent = 8
                st.Filter = pikepdf.Name.DCTDecode
                n += 1
                name = f"/Im{n}"
                xobjs[name] = pdf.make_indirect(st)
                y += 6
                content.append(f"q {pw:.3f} 0 0 {ph:.3f} {(W - pw) / 2:.3f} {H - y - ph:.3f} cm {name} Do Q")
                y += ph + 6
        # page number footer as a line image too, like the rest
        im = line_image(str(pno), cap, args.mode)
        place(im, (W - im.width / PT) / 2, H - 50)
        page = pikepdf.Dictionary(
            Type=pikepdf.Name.Page, MediaBox=[0, 0, W, H],
            Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary({k: v for k, v in xobjs.items()})),
            Contents=pdf.make_stream("\n".join(content).encode()))
        pdf.pages.append(pikepdf.Page(page))
    pdf.save(args.out)


if __name__ == "__main__":
    main()
