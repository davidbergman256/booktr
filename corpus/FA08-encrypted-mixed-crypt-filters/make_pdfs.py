"""Generate valid-but-unusual AES-128 (V4/R4) encrypted English booklets with MIXED crypt filters.

All variants open in Acrobat/qpdf/MuPDF without typing anything (empty user password), except
variant d whose pages are clear and only its attachment is password-protected.

  a_strings_only_aes.pdf   /StmF /Identity, /StrF /StdCF (AESV2): streams (page text, fonts, the
                           JPEG illustration) are stored in clear, only strings (document info,
                           bookmarks, link URIs) are AES encrypted.  Empty user password.
  b_streams_only_aes.pdf   /StmF /StdCF (AESV2), /StrF /Identity: streams encrypted, strings clear.
                           Empty user password.
  c_eff_attachment.pdf     /StmF /StdCF /StrF /StdCF and /EFF /AttCF (AESV2) with an embedded
                           "Answers.txt" attachment stream using the /EFF filter. Empty user password.
  d_attachments_only.pdf   Acrobat "Encrypt only file attachments": /StmF /Identity /StrF /Identity
                           /EFF /StdCF, USER password "garden" (needed only for the attachment).
                           Every page, string and image is clear text.

  e_identity_crypt_image.pdf  /StmF /StdCF /StrF /StdCF (AESV2, empty user password) but the JPEG
                           illustration stream opts out with its own crypt filter
                           (/Filter [/Crypt /DCTDecode], /DecodeParms [<</Name /Identity>> null]),
                           ISO 32000-1 7.4.10 / 7.6.5: stored in clear.
  f_identity_crypt_image_tounicode.pdf  as (e) and the fonts' /ToUnicode CMaps opt out too.

Run with the tools venv: python make_pdfs.py
"""
import hashlib
import io
import os
import struct
from pathlib import Path

import pikepdf
from cryptography.hazmat.primitives import padding as sympad
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A5
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as RLImage, PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = Path("/usr/share/fonts/truetype/liberation")
PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")
P = -1340  # print + copy allowed, modify denied (typical "secured" e-book)

TITLE = "The Orchard Year"
HEADINGS = ["Chapter 1: Pruning in February", "Chapter 2: Blossom and Frost", "Chapter 3: The Autumn Harvest"]
BODY = [
    ["An apple tree that is never pruned becomes a tangle of thin branches that shade each other and bear small, sour fruit.",
     "Choose a dry, still morning in February, when the buds are swelling but have not yet opened, and start by removing any wood that is dead or diseased.",
     "Next cut out the branches that cross through the middle of the tree, so that light and air can reach every leaf in summer."],
    ["The first blossom opens in late April, and for two weeks the whole orchard smells of honey and is loud with bees.",
     "My uncle, who grew apples near Třeboň in southern Bohemia, kept a row of straw fires ready at the edge of his orchard for frosty nights.",
     "If a late frost does catch the open flowers, their centres turn black within a day, and that tree will carry almost no fruit that year."],
    ["An apple is ready when it comes away from the branch with a gentle twist of the hand, without any need to pull.",
     "Store only perfect fruit, wrapped one by one in newspaper, on slatted shelves in a cool, dark shed where the mice cannot reach them.",
     "By Christmas the cellar smells sweet, and the last of the late keepers will still be crisp when the next blossom opens."],
]


def illustration() -> bytes:
    img = Image.new("RGB", (600, 400), (205, 230, 245))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 300, 600, 400], fill=(110, 170, 80))
    for x in (120, 300, 480):
        d.rectangle([x - 12, 200, x + 12, 320], fill=(110, 75, 40))
        d.ellipse([x - 90, 90, x + 90, 240], fill=(60, 140, 60))
        for dx, dy in ((-40, -10), (30, 20), (0, -40), (50, -30), (-20, 40)):
            d.ellipse([x + dx - 10, 160 + dy - 10, x + dx + 10, 160 + dy + 10], fill=(200, 30, 30))
    d.ellipse([500, 20, 570, 90], fill=(250, 220, 80))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def base_pdf() -> bytes:
    pdfmetrics.registerFont(TTFont("LibSerif", str(FONTS / "LiberationSerif-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("LibSerifB", str(FONTS / "LiberationSerif-Bold.ttf")))
    body = ParagraphStyle("b", fontName="LibSerif", fontSize=11, leading=14.5, firstLineIndent=12, spaceAfter=5)
    head = ParagraphStyle("h", fontName="LibSerifB", fontSize=15, leading=19, spaceAfter=10, spaceBefore=6)
    title = ParagraphStyle("t", fontName="LibSerifB", fontSize=24, leading=30, alignment=1, spaceAfter=14)
    sub = ParagraphStyle("s", fontName="LibSerif", fontSize=13, leading=17, alignment=1)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A5, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=18 * mm,
                            bottomMargin=18 * mm, title=TITLE, author="Margaret Hollis", creator="Microsoft® Word 2016",
                            producer="Microsoft® Word 2016")
    story = [Spacer(1, 50 * mm), Paragraph(TITLE, title), Paragraph("A small book about growing apples", sub),
             Spacer(1, 6 * mm), Paragraph("by Margaret Hollis", sub), PageBreak()]
    for i, (h, paras) in enumerate(zip(HEADINGS, BODY)):
        story.append(Paragraph(h, head))
        for j, p in enumerate(paras):
            story.append(Paragraph(p, body))
            if i == 1 and j == 0:
                story.append(Spacer(1, 3 * mm))
                story.append(RLImage(io.BytesIO(illustration()), width=90 * mm, height=60 * mm))
                story.append(Spacer(1, 3 * mm))
        if i < 2:
            story.append(PageBreak())
    doc.build(story)
    # add bookmarks and a web link with pikepdf (more strings to encrypt)
    pdf = pikepdf.open(io.BytesIO(buf.getvalue()))
    with pdf.open_outline() as outline:
        for i, h in enumerate(HEADINGS):
            outline.root.append(pikepdf.OutlineItem(h, i + 1))
    last = pdf.pages[-1]
    link = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link,
                             Rect=[46, 40, 200, 52], Border=[0, 0, 0],
                             A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String("https://orchard.example.org/"))))
    last.Annots = pdf.make_indirect(pikepdf.Array([link]))
    out = io.BytesIO()
    pdf.save(out, object_stream_mode=pikepdf.ObjectStreamMode.disable, compress_streams=True)
    return out.getvalue()


def add_attachment(data: bytes) -> bytes:
    pdf = pikepdf.open(io.BytesIO(data))
    spec = pikepdf.AttachedFileSpec(pdf, b"Answers to the end-of-chapter questions.\r\n1. February\r\n2. Straw fires\r\n",
                                    filename="Answers.txt", mime_type="text/plain")
    pdf.attachments["Answers.txt"] = spec
    out = io.BytesIO()
    pdf.save(out, object_stream_mode=pikepdf.ObjectStreamMode.disable)
    return out.getvalue()


# ---- Standard security handler R4 ------------------------------------------------------------

def _pad(pw: bytes) -> bytes:
    return (pw + PAD)[:32]


def _rc4(key: bytes, data: bytes) -> bytes:
    s = list(range(256)); j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) % 256; s[i], s[j] = s[j], s[i]
    i = j = 0; out = bytearray()
    for c in data:
        i = (i + 1) % 256; j = (j + s[i]) % 256; s[i], s[j] = s[j], s[i]
        out.append(c ^ s[(s[i] + s[j]) % 256])
    return bytes(out)


def owner_entry(owner: bytes, user: bytes) -> bytes:
    h = hashlib.md5(_pad(owner)).digest()
    for _ in range(50):
        h = hashlib.md5(h).digest()
    key = h[:16]
    o = _rc4(key, _pad(user))
    for i in range(1, 20):
        o = _rc4(bytes(b ^ i for b in key), o)
    return o


def file_key(user: bytes, o: bytes, p: int, id0: bytes) -> bytes:
    h = hashlib.md5(_pad(user) + o + struct.pack("<i", p) + id0).digest()
    for _ in range(50):
        h = hashlib.md5(h[:16]).digest()
    return h[:16]


def user_entry(key: bytes, id0: bytes) -> bytes:
    u = _rc4(key, hashlib.md5(PAD + id0).digest())
    for i in range(1, 20):
        u = _rc4(bytes(b ^ i for b in key), u)
    return u + os.urandom(16)


def aes(key: bytes, num: int, gen: int, data: bytes) -> bytes:
    k = hashlib.md5(key + struct.pack("<i", num)[:3] + struct.pack("<i", gen)[:2] + b"sAlT").digest()
    iv = os.urandom(16)
    padder = sympad.PKCS7(128).padder()
    enc = Cipher(algorithms.AES(k), modes.CBC(iv)).encryptor()
    return iv + enc.update(padder.update(data) + padder.finalize()) + enc.finalize()


def ser(obj, enc_str, top=False) -> bytes:
    if not top and isinstance(obj, pikepdf.Object) and obj.is_indirect:
        return b"%d %d R" % obj.objgen
    if isinstance(obj, pikepdf.Dictionary):
        return b"<<" + b"".join(pikepdf.Name(k).unparse() + b" " + ser(v, enc_str) for k, v in obj.items()) + b">>"
    if isinstance(obj, pikepdf.Array):
        return b"[" + b" ".join(ser(v, enc_str) for v in obj) + b"]"
    if isinstance(obj, pikepdf.String):
        return b"<" + enc_str(bytes(obj)).hex().encode() + b">"
    if isinstance(obj, pikepdf.Object):
        return obj.unparse()
    if isinstance(obj, bool):
        return b"true" if obj else b"false"
    if obj is None:
        return b"null"
    if isinstance(obj, int):
        return str(obj).encode()
    return format(float(obj), "f").rstrip("0").rstrip(".").encode() or b"0"


def _clear_streams(pdf, kinds) -> set:
    """objgens of streams to store in clear behind a per-stream /Crypt /Identity filter."""
    found = set()
    for ob in pdf.objects:
        if not isinstance(ob, pikepdf.Stream):
            continue
        if "image" in kinds and ob.get("/Subtype") == pikepdf.Name.Image:
            found.add(ob.objgen)
    if "tounicode" in kinds:
        for ob in pdf.objects:
            if isinstance(ob, pikepdf.Dictionary) and ob.get("/Type") == pikepdf.Name.Font:
                for f in [ob] + list(ob.get("/DescendantFonts", [])):
                    if "/ToUnicode" in f:
                        found.add(f.ToUnicode.objgen)
    return found


def _with_identity_crypt(d):
    filters = d.get("/Filter")
    filters = [filters] if isinstance(filters, pikepdf.Name) else list(filters or [])
    parms = d.get("/DecodeParms")
    parms = [parms] if isinstance(parms, pikepdf.Dictionary) else list(parms or [None] * len(filters))
    d["/Filter"] = pikepdf.Array([pikepdf.Name.Crypt] + filters)
    d["/DecodeParms"] = pikepdf.Array([pikepdf.Dictionary(Type=pikepdf.Name.CryptFilterDecodeParms,
                                                           Name=pikepdf.Name.Identity)] + parms)


def encrypt(data: bytes, stmf: str, strf: str, eff: str | None, user: bytes, owner: bytes,
            path: Path, clear_kinds=()) -> None:
    pdf = pikepdf.open(io.BytesIO(data))
    clear = _clear_streams(pdf, clear_kinds)
    id0 = os.urandom(16)
    o = owner_entry(owner, user)
    key = file_key(user, o, P, id0)
    u = user_entry(key, id0)
    objs = list(pdf.objects)
    nums = [ob.objgen for ob in objs if ob.objgen != (0, 0)]
    enc_num = max(n for n, _ in nums) + 1
    cf = {}
    for name in {stmf, strf, eff} - {None, "Identity"}:
        cf[name] = f"/{name} <</Type /CryptFilter /CFM /AESV2 /AuthEvent /{'EFOpen' if name == eff and eff not in (stmf, strf) else 'DocOpen'} /Length 16>>"
    enc_dict = (f"<</Filter /Standard /V 4 /R 4 /Length 128 /P {P} /CF <<{' '.join(cf.values())}>> "
                f"/StmF /{stmf} /StrF /{strf}" + (f" /EFF /{eff}" if eff else "") +
                f" /O <{o.hex()}> /U <{u.hex()}> >>").encode()
    out = bytearray(b"%PDF-1.6\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for ob in objs:
        num, gen = ob.objgen
        if (num, gen) == (0, 0):
            continue
        offsets[num] = (len(out), gen)
        enc_str = (lambda b, n=num, g=gen: aes(key, n, g, b)) if strf != "Identity" else (lambda b: b)
        if isinstance(ob, pikepdf.Stream):
            raw = ob.read_raw_bytes()
            d = pikepdf.Dictionary({k: v for k, v in ob.items() if k != "/Length"})
            is_ef = d.get("/Type") == pikepdf.Name.EmbeddedFile
            filt = eff if is_ef and eff else stmf
            if d.get("/Type") == pikepdf.Name.XRef:
                continue
            if (num, gen) in clear:
                _with_identity_crypt(d)
            elif filt != "Identity":
                raw = aes(key, num, gen, raw)
            d["/Length"] = len(raw)
            body = ser(d, enc_str) + b"\nstream\n" + raw + b"\nendstream"
        else:
            body = ser(ob, enc_str, top=True)
        out += b"%d %d obj\n" % (num, gen) + body + b"\nendobj\n"
    offsets[enc_num] = (len(out), 0)
    out += b"%d 0 obj\n" % enc_num + enc_dict + b"\nendobj\n"
    size = enc_num + 1
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for n in range(1, size):
        if n in offsets:
            out += b"%010d %05d n \n" % offsets[n]
        else:
            out += b"0000000000 00000 f \n"
    root = pdf.trailer.Root.objgen
    info = pdf.trailer.Info.objgen
    out += (b"trailer\n<</Size %d /Root %d %d R /Info %d %d R /Encrypt %d 0 R /ID [<%s><%s>]>>\nstartxref\n%d\n%%%%EOF\n"
            % (size, *root, *info, enc_num, id0.hex().encode(), id0.hex().encode(), xref))
    path.write_bytes(bytes(out))


def main():
    base = base_pdf()
    att = add_attachment(base)
    encrypt(base, "Identity", "StdCF", None, b"", b"orchard-owner", HERE / "a_strings_only_aes.pdf")
    encrypt(base, "StdCF", "Identity", None, b"", b"orchard-owner", HERE / "b_streams_only_aes.pdf")
    encrypt(att, "StdCF", "StdCF", "AttCF", b"", b"orchard-owner", HERE / "c_eff_attachment.pdf")
    encrypt(att, "Identity", "Identity", "StdCF", b"garden", b"orchard-owner", HERE / "d_attachments_only.pdf")
    encrypt(base, "StdCF", "StdCF", None, b"", b"orchard-owner", HERE / "e_identity_crypt_image.pdf",
            clear_kinds=("image",))
    encrypt(base, "StdCF", "StdCF", None, b"", b"orchard-owner", HERE / "f_identity_crypt_image_tounicode.pdf",
            clear_kinds=("image", "tounicode"))


if __name__ == "__main__":
    main()
