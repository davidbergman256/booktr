"""Generate AES-encrypted English book PDFs whose selected streams carry a per-stream
/Filter [/Crypt /FlateDecode] /DecodeParms [<</Name /Identity>> null] crypt filter, i.e. they
are stored UNENCRYPTED inside an encrypted file (valid per ISO 32000 7.4.10 / 7.6.5; seen in
files from document-management / DRM "partial encryption" exporters that leave page content
or embedded fonts in the clear so a server can index or subset them).

All variants open without a password (owner password only, empty user password) and display
normally in PDFium (Edge/Chrome), MuPDF and qpdf.

  a_content_identity.pdf  - AES-256 (V5/R6). Every page content stream is Identity (plain);
                            fonts, image, strings encrypted.
  b_font_identity.pdf     - AES-256 (V5/R6). Embedded TrueType font programs (FontFile2) and
                            ToUnicode CMaps Identity; content encrypted.
  c_mixed_identity.pdf    - AES-128 (V4/R4, AESV2). Content streams of pages 2 and 4, all
                            ToUnicode CMaps and the illustration XObject Identity; the rest
                            encrypted. THE CASE PDF.
  d_image_identity.pdf    - AES-128 (V4/R4). Only the title-page illustration (JPEG) is Identity.

Run with the tools venv: python make_pdfs.py
"""
import hashlib
import io
import os
import random
import zlib
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
TITLE = "The Orchard at Hollow Lane"

CH1 = [
    "When Margaret Ellison inherited her grandmother's cottage, she found the orchard behind it so overgrown that the apple trees could hardly be seen through the brambles and the nettles.",
    "She spent the first spring cutting back the thorns with a pair of rusty shears she found in the shed, and every evening her arms were scratched from the wrists to the elbows.",
    "By June she had uncovered eleven trees, each one bent and mossy, and on the oldest of them she found a small tin label with the words Hollow Lane Pippin stamped into the metal.",
]
CH2 = [
    "Nobody in the village had heard of a Hollow Lane Pippin, not even old Mr Carver, who had worked in the nurseries at Ashby for forty years and claimed to know every apple in the county.",
    "He came to look at the tree one Sunday afternoon, walked around it twice with his hands behind his back, and then asked whether he might take a few cuttings home to graft in the spring.",
    "Margaret agreed, and that autumn the old tree gave a small harvest of yellow apples with a red blush, sharp at first and then sweet, which tasted faintly of honey and pear.",
]
CH3 = [
    "Three years later the nursery at Ashby sold its first young Hollow Lane Pippins, and Mr Carver insisted that every label should carry the name of the woman who had saved the tree.",
    "Margaret still walks through the orchard each morning before breakfast, and she still keeps the rusty shears on a nail by the door, in case the brambles ever try to come back.",
]


def illustration() -> bytes:
    img = Image.new("RGB", (600, 400), (215, 235, 210))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 300, 600, 400], fill=(90, 140, 70))
    rnd = random.Random(7)
    for x in (90, 250, 420):
        d.rectangle([x - 12, 200, x + 12, 320], fill=(110, 80, 50))
        d.ellipse([x - 90, 70, x + 90, 230], fill=(60, 120, 50))
        for _ in range(14):
            ax, ay = x + rnd.randint(-70, 70), rnd.randint(95, 210)
            d.ellipse([ax - 8, ay - 8, ax + 8, ay + 8], fill=(220, 190, 40))
    d.polygon([(470, 300), (520, 250), (570, 300)], fill=(150, 60, 50))
    d.rectangle([480, 300, 560, 350], fill=(230, 220, 200))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def build_book() -> bytes:
    pdfmetrics.registerFont(TTFont("LiberationSerif", str(FONTS / "LiberationSerif-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("LiberationSerif-Bold", str(FONTS / "LiberationSerif-Bold.ttf")))
    body = ParagraphStyle("body", fontName="LiberationSerif", fontSize=11, leading=15,
                          firstLineIndent=5 * mm, alignment=4, spaceAfter=3)
    head = ParagraphStyle("head", fontName="LiberationSerif-Bold", fontSize=16, leading=20,
                          spaceAfter=10 * mm, spaceBefore=8 * mm)
    title = ParagraphStyle("title", fontName="LiberationSerif-Bold", fontSize=22, leading=28,
                           alignment=1)
    byline = ParagraphStyle("byline", fontName="LiberationSerif", fontSize=13, leading=18,
                            alignment=1)
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm, title=TITLE,
                            author="Eleanor Whitby")
    story = [Spacer(1, 40 * mm), Paragraph(TITLE, title), Spacer(1, 8 * mm),
             Paragraph("Eleanor Whitby", byline), Spacer(1, 10 * mm),
             RLImage(io.BytesIO(illustration()), width=90 * mm, height=60 * mm), PageBreak()]
    for name, paras in (("Chapter One: The Brambles", CH1), ("Chapter Two: The Pippin", CH2),
                        ("Chapter Three: The Nursery", CH3)):
        story.append(Paragraph(name, head))
        story += [Paragraph(p, body) for p in paras]
        story.append(PageBreak())
    doc.build(story[:-1])
    return out.getvalue()


# --------------------------------------------------------------------------- encryption
PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0C A9FE6453697A".replace(" ", ""))


def aes_cbc_encrypt(key: bytes, data: bytes) -> bytes:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    iv = hashlib.md5(key + data).digest()  # deterministic output
    n = 16 - len(data) % 16
    data = data + bytes([n]) * n
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return iv + enc.update(data) + enc.finalize()


def rc4(key, data):
    s = list(range(256)); j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256; s[i], s[j] = s[j], s[i]
    i = j = 0; out = bytearray()
    for b in data:
        i = (i + 1) % 256; j = (j + s[i]) % 256; s[i], s[j] = s[j], s[i]
        out.append(b ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def r4_encrypt_dict(owner: bytes, user: bytes, P: int, doc_id: bytes):
    """Standard security handler V4/R4 AESV2, 128-bit key (Algorithms 2, 3, 5)."""
    n = 16
    # Algorithm 3: O
    h = hashlib.md5((owner + PAD)[:32]).digest()
    for _ in range(50):
        h = hashlib.md5(h[:n]).digest()
    okey = h[:n]
    o = rc4(okey, (user + PAD)[:32])
    for i in range(1, 20):
        o = rc4(bytes(b ^ i for b in okey), o)
    # Algorithm 2: file key
    h = hashlib.md5((user + PAD)[:32] + o + (P & 0xFFFFFFFF).to_bytes(4, "little") + doc_id).digest()
    for _ in range(50):
        h = hashlib.md5(h[:n]).digest()
    key = h[:n]
    # Algorithm 5: U
    u = rc4(key, hashlib.md5(PAD + doc_id).digest())
    for i in range(1, 20):
        u = rc4(bytes(b ^ i for b in key), u)
    u = u + bytes(16)
    enc = {"/Filter": "/Standard", "/V": 4, "/R": 4, "/Length": 128, "/P": P,
           "/O": o, "/U": u,
           "/CF": {"/StdCF": {"/Type": "/CryptFilter", "/CFM": "/AESV2", "/AuthEvent": "/DocOpen",
                              "/Length": 16}},
           "/StmF": "/StdCF", "/StrF": "/StdCF"}
    return key, enc


def obj_key_r4(key, num, gen):
    return hashlib.md5(key + num.to_bytes(3, "little") + gen.to_bytes(2, "little") + b"sAlT").digest()[:16]


def ser(obj, enc_str, top=False) -> bytes:
    """Serialize a direct pikepdf object, encrypting strings with enc_str."""
    if not top and isinstance(obj, pikepdf.Object) and obj.is_indirect:
        return f"{obj.objgen[0]} {obj.objgen[1]} R".encode()
    if isinstance(obj, pikepdf.Dictionary):
        return b"<<" + b"".join(pikepdf.Name(k).unparse() + b" " + ser(v, enc_str) for k, v in obj.items()) + b">>"
    if isinstance(obj, pikepdf.Array):
        return b"[" + b" ".join(ser(v, enc_str) for v in obj) + b"]"
    if isinstance(obj, pikepdf.String):
        return b"<" + enc_str(bytes(obj)).hex().encode() + b">"
    if isinstance(obj, pikepdf.Object) and obj.is_indirect:
        return f"{obj.objgen[0]} {obj.objgen[1]} R".encode()
    if isinstance(obj, bool):
        return b"true" if obj else b"false"
    if obj is None:
        return b"null"
    if isinstance(obj, (int, float, __import__("decimal").Decimal)):
        return str(obj).encode()
    if isinstance(obj, pikepdf.Object):
        return obj.unparse()
    raise TypeError(type(obj))


def py_ser(v) -> bytes:
    if isinstance(v, dict):
        return b"<<" + b"".join(k.encode() + b" " + py_ser(x) for k, x in v.items()) + b">>"
    if isinstance(v, bytes):
        return b"<" + v.hex().encode() + b">"
    if isinstance(v, str):
        return v.encode()
    return str(v).encode()


def write_encrypted(plain: bytes, out: Path, identity, mode: str):
    """identity(pdf, objgen, stream) -> True to store that stream with an Identity crypt filter."""
    pdf = pikepdf.open(io.BytesIO(plain))
    doc_id = hashlib.md5(out.name.encode()).digest()
    P = -3904  # no print/copy/modify, like a "secured" e-book
    if mode == "r4":
        key, enc = r4_encrypt_dict(b"owner-secret", b"", P, doc_id)
        objkey = lambda n, g: obj_key_r4(key, n, g)  # noqa: E731
    else:
        # AES-256 R6: let qpdf build O/U/OE/UE/Perms and read back its file key.
        tmp = io.BytesIO()
        pdf.save(tmp, encryption=pikepdf.Encryption(owner="owner-secret", user="", R=6,
                 allow=pikepdf.Permissions(extract=False, print_highres=False, print_lowres=False,
                                           modify_other=False)),
                 static_id=True)
        ep = pikepdf.open(io.BytesIO(tmp.getvalue()))
        key = ep.encryption.encryption_key
        e = ep.trailer.Encrypt
        enc = {"/Filter": "/Standard", "/V": 5, "/R": 6, "/Length": 256, "/P": int(e.P),
               "/O": bytes(e.O), "/U": bytes(e.U), "/OE": bytes(e.OE), "/UE": bytes(e.UE),
               "/Perms": bytes(e.Perms),
               "/CF": {"/StdCF": {"/Type": "/CryptFilter", "/CFM": "/AESV3", "/AuthEvent": "/DocOpen",
                                  "/Length": 32}},
               "/StmF": "/StdCF", "/StrF": "/StdCF"}
        doc_id = bytes(ep.trailer.ID[0])
        objkey = lambda n, g: key  # noqa: E731
    buf = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    marked = 0
    for obj in pdf.objects:
        if obj is None or not obj.is_indirect:
            continue
        num, gen = obj.objgen
        if num == 0:
            continue
        k = objkey(num, gen)
        enc_str = lambda b, k=k: aes_cbc_encrypt(k, b)  # noqa: E731
        offsets[num] = len(buf)
        buf += f"{num} {gen} obj\n".encode()
        if isinstance(obj, pikepdf.Stream):
            raw = obj.read_raw_bytes()
            d = pikepdf.Dictionary({kk: vv for kk, vv in obj.stream_dict.items() if kk not in ("/Length",)})
            if identity(pdf, obj.objgen, obj):
                marked += 1
                if "/Filter" not in d:
                    raw = zlib.compress(raw)
                    filters = [pikepdf.Name.FlateDecode]
                    parms = [None]
                else:
                    f = d.Filter
                    filters = list(f) if isinstance(f, pikepdf.Array) else [f]
                    p = d.get("/DecodeParms")
                    parms = list(p) if isinstance(p, pikepdf.Array) else [p] * len(filters)
                d.Filter = pikepdf.Array([pikepdf.Name.Crypt] + filters)
                d.DecodeParms = pikepdf.Array(
                    [pikepdf.Dictionary(Type=pikepdf.Name.CryptFilterDecodeParms, Name=pikepdf.Name.Identity)]
                    + [x if x is not None else pikepdf.Object.parse(b"null") for x in parms])
                data = raw
            else:
                data = aes_cbc_encrypt(k, raw)
            d.Length = len(data)
            buf += ser(d, enc_str) + b"\nstream\n" + data + b"\nendstream\nendobj\n"
        else:
            buf += ser(obj, enc_str, top=True) + b"\nendobj\n"
    enc_num = max(offsets) + 1
    offsets[enc_num] = len(buf)
    buf += f"{enc_num} 0 obj\n".encode() + py_ser(enc) + b"\nendobj\n"
    size = enc_num + 1
    xref = len(buf)
    buf += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    for n in range(1, size):
        if n in offsets:
            buf += f"{offsets[n]:010d} 00000 n \n".encode()
        else:
            buf += b"0000000000 65535 f \n"
    root = pdf.Root.objgen[0]
    info = pdf.trailer.get("/Info")
    info_s = f"/Info {info.objgen[0]} 0 R " if info is not None else ""
    buf += (f"trailer\n<</Size {size} /Root {root} 0 R {info_s}/Encrypt {enc_num} 0 R "
            f"/ID [<{doc_id.hex()}> <{doc_id.hex()}>]>>\nstartxref\n{xref}\n%%EOF\n").encode()
    out.write_bytes(bytes(buf))
    return marked


def page_contents(pdf):
    res = {}
    for i, p in enumerate(pdf.pages):
        c = p.obj.get("/Contents")
        cs = list(c) if isinstance(c, pikepdf.Array) else [c]
        for s in cs:
            res[s.objgen] = i
    return res


def is_type(stream, *keys):
    return any(k in stream.stream_dict for k in keys)


def main():
    plain = pikepdf.open(io.BytesIO(build_book()))
    b = io.BytesIO()
    plain.save(b, object_stream_mode=pikepdf.ObjectStreamMode.disable)
    plain_bytes = b.getvalue()

    pdf = pikepdf.open(io.BytesIO(plain_bytes))
    contents = page_contents(pdf)
    fontfiles, tounicode = set(), set()
    for obj in pdf.objects:
        if isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/FontDescriptor":
            for k in ("/FontFile", "/FontFile2", "/FontFile3"):
                if k in obj:
                    fontfiles.add(obj[k].objgen)
        if isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/Font" and "/ToUnicode" in obj:
            tounicode.add(obj.ToUnicode.objgen)
    images = {o.objgen for o in pdf.objects if isinstance(o, pikepdf.Stream) and o.get("/Subtype") == "/Image"}

    a = write_encrypted(plain_bytes, HERE / "a_content_identity.pdf",
                        lambda p, og, s: og in contents, "r6")
    bb = write_encrypted(plain_bytes, HERE / "b_font_identity.pdf",
                         lambda p, og, s: og in fontfiles or og in tounicode, "r6")
    c = write_encrypted(plain_bytes, HERE / "c_mixed_identity.pdf",
                        lambda p, og, s: contents.get(og) in (1, 3) or og in tounicode or og in images, "r4")
    d = write_encrypted(plain_bytes, HERE / "d_image_identity.pdf",
                        lambda p, og, s: og in images, "r4")
    print("identity streams:", a, bb, c, d)


if __name__ == "__main__":
    main()
