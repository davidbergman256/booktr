"""Build bilevel scan PDFs: CCITT G4 + embedded JBIG2 (generic region, MMR) page images.

usage: build_pdf.py PAGES_DIR OUT.pdf VARIANT
  VARIANT b: odd pages JBIG2Decode, even pages CCITTFaxDecode; images are 1-bit
             DeviceGray, drawn via a per-page Form XObject (like many scanner SDKs).
  VARIANT c: same encodings but the MediaBox is in raw pixels (DPI tag lost -> 72 dpi
             assumption): 5100 x 6600 pt pages.
  VARIANT d: /ImageMask stencils (black fill), /Decode [1 0] on CCITT, mixed JBIG2.
"""
import io, struct, sys
from pathlib import Path
import pikepdf
from PIL import Image

pages_dir, out, variant = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
files = sorted(pages_dir.glob("page*.png"), key=lambda p: int(p.stem[4:]))

def g4(im):
    """Raw T.6 data for the whole image (single strip), 0 bits coded as white runs."""
    buf = io.BytesIO()
    # PhotometricInterpretation 0 (WhiteIsZero) so libtiff codes paper as white runs.
    im.save(buf, "TIFF", compression="group4", strip_size=2 ** 30, tiffinfo={262: 0})
    t = Image.open(io.BytesIO(buf.getvalue()))
    off, cnt = t.tag_v2[273], t.tag_v2[279]
    assert len(off) == 1, "need single strip"
    photometric = t.tag_v2[262]
    return buf.getvalue()[off[0]:off[0] + cnt[0]], photometric

def seg(num, typ, page, data):
    return struct.pack(">IBBBI", num, typ, 0, page, len(data)) + data

def jbig2_mmr(im, raw):
    w, h = im.size
    pinfo = struct.pack(">IIIIBH", w, h, 23622, 23622, 0x01, 0)  # 600 dpi in px/m, lossless
    region = struct.pack(">IIIIB", w, h, 0, 0, 0) + bytes([0x01]) + raw  # MMR=1
    return seg(0, 48, 1, pinfo) + seg(1, 39, 1, region) + seg(2, 49, 1, b"")

pdf = pikepdf.new()
pdf.docinfo["/Producer"] = "ScanSnap Manager #iX500 (Bilevel 600dpi)"
pdf.docinfo["/Creator"] = "PFU ScanSnap"
from PIL import ImageFilter
for i, f in enumerate(files, 1):
    im = Image.open(f).convert("1")
    full_w, full_h = im.size
    ox = oy = 0
    if variant == "e":
        # MRC/JBIG2 compressors drop blank margins: despeckle, trim the mask to its ink
        # bounding box (+pad) and position it with the CTM on the full-size page.
        ink = Image.eval(im.convert("L").filter(ImageFilter.MaxFilter(3)), lambda v: 255 - v)
        x0, y0, x1, y1 = ink.getbbox()
        pad = 30
        x0, y0, x1, y1 = max(0, x0 - pad), max(0, y0 - pad), min(full_w, x1 + pad), min(full_h, y1 + pad)
        im = im.crop((x0, y0, x1, y1))
        ox, oy = x0, full_h - y1
    w, h = im.size
    raw, photometric = g4(im)
    use_jbig2 = (i % 2 == 1)
    # G4 'white' runs are 0 bits. With WhiteIsZero libtiff codes white paper as white runs,
    # so the decoded CCITT sample 0 = black only when BlackIs1 is true... verified by rendering.
    if use_jbig2:
        d = dict(Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=w, Height=h,
                 BitsPerComponent=1, Filter=pikepdf.Name.JBIG2Decode)
        data = jbig2_mmr(im, raw)
    else:
        d = dict(Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=w, Height=h,
                 BitsPerComponent=1, Filter=pikepdf.Name.CCITTFaxDecode,
                 DecodeParms=pikepdf.Dictionary(K=-1, Columns=w, Rows=h))
        data = raw
    if variant in ("d", "e"):
        d["ImageMask"] = True
        d.pop("ColorSpace", None)
        if not use_jbig2:
            d["Decode"] = pikepdf.Array([0, 1])  # explicit default, as some SDKs write
    else:
        d["ColorSpace"] = pikepdf.Name.DeviceGray
    img = pikepdf.Stream(pdf, data, **d) if False else pikepdf.Stream(pdf, data)
    for k, v in d.items():
        img[pikepdf.Name("/" + k)] = v
    if variant == "c":
        pw, ph = full_w, full_h
    else:
        pw, ph = full_w * 72 / 600, full_h * 72 / 600
    iw, ih, tx, ty = w * 72 / 600, h * 72 / 600, ox * 72 / 600, oy * 72 / 600
    if variant == "c":
        iw, ih = w, h
    fill = b"0 g " if variant in ("d", "e") else b""
    form = pikepdf.Stream(pdf, b"q " + fill + f"{iw:.4f} 0 0 {ih:.4f} {tx:.4f} {ty:.4f} cm /Im0 Do Q".encode())
    form["/Type"] = pikepdf.Name.XObject
    form["/Subtype"] = pikepdf.Name.Form
    form["/BBox"] = pikepdf.Array([0, 0, pw, ph])
    form["/Resources"] = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=img))
    page = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=pikepdf.Array([0, 0, pw, ph]),
                              Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Fm0=form)),
                              Contents=pikepdf.Stream(pdf, b"/Fm0 Do"))
    pdf.pages.append(pikepdf.Page(page))
pdf.save(out)
print("wrote", out)
