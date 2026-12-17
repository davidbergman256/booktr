"""Generate the FA11-incremental-update-history PDFs (tools venv: reportlab, pymupdf, pikepdf, cryptography).

A 7-page A5 English family memoir ("The Saltmarsh Letters", Word-style, embedded Liberation Serif,
one 900x560 JPEG illustration) that went through a typical sign-then-redact life, every step
saved INCREMENTALLY (bytes of earlier revisions untouched, each update appended with its own
xref section and /Prev):

  rev0  Word "Save as PDF": title page, Chapter One (p2), illustration + caption (p3), Chapter Two
        with a family name and a whole paragraph the family later redacts (p4), a "Reader's report"
        page (p5), Chapter Three draft (p6), Afterword (p7).
  rev1  Acrobat "Sign" (visible approval signature, adbe.pkcs7.detached with a real CMS blob over
        a correct /ByteRange): AcroForm, /Sig field + widget on p7 with an appearance stream
        ("Digitally signed by Hannah Pell ...").
  rev2  Acrobat "Mark for Redaction" + Fill & Sign: /Redact annotations over the name and the paragraph
        on p4 (with /OverlayText), and a Fill & Sign FreeText "Thistlewood copy" note on p2.
  rev3  Acrobat "Apply Redactions" + "Organize Pages" + "Edit PDF" (MuPDF does the actual edits):
        redacted glyphs removed from p4's content and black boxes painted, the /Redact annots removed;
        the Fill & Sign note deleted again; p5 deleted; p6's draft text removed and the revised
        Chapter Three typed in its place (new font resource).
  rev4  Acrobat-style clean-up save: every object the final revision no longer uses is FREED
        (xref 'f' entries, generation bumped) -- the superseded content streams, the deleted page,
        the redaction and Fill & Sign annotations -- while their old bytes stay in the file.

Variants written (argv[1] = output dir):
  Saltmarsh_Letters_signed_redacted.pdf  rev0..rev4 (CASE PDF)
  v_redact_only.pdf                      rev0..rev3 (no clean-up save: orphans are merely unreferenced)
  v_marked.pdf                           rev0..rev2 (redactions only MARKED: viewers still show the text)
truth.json: per variant, what Acrobat/Edge show per page plus strings that must NOT appear.
"""
import hashlib
import io
import json
import re
import sys
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw
from reportlab import rl_config
from reportlab.lib.pagesizes import A5
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

rl_config.invariant = 1
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
F = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("LiberationSerif", F + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("LiberationSerif-Bold", F + "LiberationSerif-Bold.ttf"))
pdfmetrics.registerFont(TTFont("LiberationSerif-Italic", F + "LiberationSerif-Italic.ttf"))
W, H = A5
LM, RM, TOP = 54, W - 54, H - 72
SIZE, LEAD = 10.5, 14.2
NAME = "Gideon Ashcombe"
TITLE, SUB, AUTHOR = "The Saltmarsh Letters", "A Family Memoir of the Essex Coast", "Hannah Pell"

P2 = ("Chapter One: The House on the Sea Wall", [
    "My grandmother's house stood on the sea wall at Tollesbury, a tarred weatherboard cottage with a green door "
    "and a kitchen that smelled of paraffin and bread. From its upper window you could watch the tide crawl over "
    "the saltings twice a day.",
    "She kept every letter she ever received in shoeboxes under the stairs, sorted by year and tied with garden "
    "twine. When she died we found forty-one boxes, and in the last of them a bundle addressed to a sister none "
    "of us had ever heard of.",
    "It took my mother and me most of a winter to read them all, with help from my cousin " + NAME + ", who knew "
    "every boat on the river. What follows is the story they told, pieced together over pots of tea at the kitchen "
    "table while the wind rattled the window frames.",
])
P3 = ("", [
    "The letters began in the spring of 1946, when the oyster smacks were being refitted after the war and the "
    "village was full of men looking for work on the water.",
])
CAPTION = "The sea wall at Tollesbury, with the sail lofts behind, drawn by my mother in 1952."
P4_HEAD = "Chapter Two: The Winter of the Great Tide"
P4_A = ("In January 1953 the great tide came over the wall in the night. My grandmother woke to water on the "
        "stairs, and it was my uncle " + NAME + " who rowed down the lane at dawn to fetch her and the dog out "
        "through the bedroom window.")
P4_B = ("For years afterwards nobody in the family would talk about the boat he used that night, which belonged to "
        "the Brandywine syndicate and had not been his to take; the customs men came asking about its cargo twice "
        "before the summer was out.")
P4_C = ("When the water went down the cottage was ruined to the height of the mantelpiece. The letters survived only "
        "because they lived under the stairs, on the one shelf the tide did not reach.")
P5 = ("Reader's report (delete before sending)", [
    "Quillfeather notes for the author: the second chapter names living relatives and should be checked with the "
    "family before the memoir is printed for the village archive.",
    "Please confirm the date of the flood and the spelling of every boat name. The Quillfeather office will need "
    "the corrected file by the end of the month.",
])
P6_OLD = ("Chapter Three: The Orangery", [
    "The orangery draft: after the flood my grandmother moved inland to her sister's house in Witham, where an "
    "old orangery leaned against the south wall and the vines had long since died.",
    "This orangery paragraph is a placeholder until my mother checks the dates in the letters.",
])
P6_NEW = ("Chapter Three: Back to the Water", [
    "After the flood my grandmother refused to move inland. By the autumn she had rented a boathouse two doors "
    "along the wall, and she lived above the boats for the next eleven years.",
    "Her sister wrote every Sunday, begging her to come to Witham where it was dry. My grandmother kept those "
    "letters too, and answered each one with news of the tides.",
])
P7 = ("Afterword", [
    "The shoeboxes now live in the village museum, catalogued and kept in a dry room above the old school. "
    "Visitors can ask to read them on the first Saturday of every month.",
    "I am grateful to the archivist for her patience, to " + NAME + " for lending us the photographs, and to my "
    "mother, who remembered more than she ever admitted to anyone.",
])
FREETEXT = "Thistlewood copy, not for circulation"


def illustration() -> bytes:
    img = Image.new("RGB", (900, 560), (236, 230, 214))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 330, 900, 560], fill=(150, 170, 160))      # water
    d.polygon([(0, 330), (900, 300), (900, 360), (0, 380)], fill=(110, 100, 80))  # sea wall
    for i, x in enumerate(range(60, 860, 140)):
        d.rectangle([x, 160 + (i % 2) * 20, x + 90, 300], fill=(60 + 10 * i, 50, 40))
        d.polygon([(x - 10, 160 + (i % 2) * 20), (x + 45, 110 + (i % 2) * 20), (x + 100, 160 + (i % 2) * 20)],
                  fill=(90, 40, 30))
    for k in range(0, 900, 25):
        d.line([(k, 400 + (k % 50) // 5), (k + 18, 404)], fill=(60, 80, 90), width=2)
    d.ellipse([700, 40, 780, 120], fill=(250, 230, 160))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def para(c, text, y, font="LiberationSerif", size=SIZE, indent=0):
    lines = simpleSplit(text, font, size, RM - LM - indent)
    c.setFont(font, size)
    for n, line in enumerate(lines):
        c.drawString(LM + (indent if n == 0 else 0), y, line)
        y -= LEAD
    return y - 6


def head(c, text, y):
    c.setFont("LiberationSerif-Bold", 15)
    for line in simpleSplit(text, "LiberationSerif-Bold", 15, RM - LM):
        c.drawString(LM, y, line)
        y -= 20
    return y - 10


def folio(c, n):
    c.setFont("LiberationSerif", 9)
    c.drawCentredString(W / 2, 36, str(n))


def rev0() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5, pageCompression=1)
    c.setTitle("The Saltmarsh Letters (draft for family)")
    c.setAuthor(AUTHOR)
    c.setCreator("Microsoft\xae Word for Microsoft 365")
    c.setProducer("Microsoft\xae Word for Microsoft 365")
    # p1 title
    c.setFont("LiberationSerif-Bold", 24)
    c.drawCentredString(W / 2, H - 200, TITLE)
    c.setFont("LiberationSerif-Italic", 13)
    c.drawCentredString(W / 2, H - 230, SUB)
    c.setFont("LiberationSerif", 13)
    c.drawCentredString(W / 2, H - 300, AUTHOR)
    c.showPage()
    # p2
    y = head(c, P2[0], TOP)
    for t in P2[1]:
        y = para(c, t, y, indent=14)
    folio(c, 2)
    c.showPage()
    # p3 illustration
    iw = RM - LM
    ih = iw * 560 / 900
    c.drawImage(ImageReader(io.BytesIO(illustration())), LM, TOP - ih, iw, ih)
    y = TOP - ih - 16
    y = para(c, CAPTION, y, font="LiberationSerif-Italic", size=9.5)
    y -= 8
    for t in P3[1]:
        y = para(c, t, y, indent=14)
    folio(c, 3)
    c.showPage()
    # p4
    y = head(c, P4_HEAD, TOP)
    for t in (P4_A, P4_B, P4_C):
        y = para(c, t, y, indent=14)
    folio(c, 4)
    c.showPage()
    # p5 reader's report
    y = head(c, P5[0], TOP)
    for t in P5[1]:
        y = para(c, t, y, indent=14)
    folio(c, 5)
    c.showPage()
    # p6 draft
    y = head(c, P6_OLD[0], TOP)
    for t in P6_OLD[1]:
        y = para(c, t, y, indent=14)
    folio(c, 6)
    c.showPage()
    # p7
    y = head(c, P7[0], TOP)
    for t in P7[1]:
        y = para(c, t, y, indent=14)
    folio(c, 7)
    c.showPage()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------- incremental writer
def last_xref_info(data: bytes):
    start = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    tail = data[start:]
    trailer = re.search(rb"trailer\s*<<(.*?)>>\s*startxref", tail, re.S)
    t = trailer.group(1)
    size = int(re.search(rb"/Size\s+(\d+)", t).group(1))
    root = re.search(rb"/Root\s+(\d+ \d+ R)", t).group(1)
    info = re.search(rb"/Info\s+(\d+ \d+ R)", t)
    ids = re.search(rb"/ID\s*(\[.*?\])", t, re.S)
    return start, size, root, info.group(1) if info else None, ids.group(1) if ids else None


def append_update(data: bytes, objects: dict, freed: dict | None = None, info_ref: bytes | None = None,
                  size: int | None = None) -> bytes:
    """objects: {num: body bytes}; freed: {num: new_gen}. Classic xref table section with /Prev."""
    prev, old_size, root, info, ids = last_xref_info(data)
    freed = freed or {}
    if not data.endswith(b"\n"):
        data += b"\n"
    out = bytearray(data)
    offsets = {}
    for num in sorted(objects):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objects[num] + b"\nendobj\n"
    new_size = max([old_size, size or 0] + [n + 1 for n in objects] + [n + 1 for n in freed])
    xref_at = len(out)
    entries = {}
    free_sorted = sorted(freed)
    # free list: 0 -> first freed -> ... -> 0
    chain = free_sorted + [0]
    entries[0] = b"%010d 65535 f\r\n" % chain[0]
    for i, num in enumerate(free_sorted):
        entries[num] = b"%010d %05d f\r\n" % (chain[i + 1], freed[num])
    for num, off in offsets.items():
        entries[num] = b"%010d 00000 n\r\n" % off
    out += b"xref\n"
    nums = sorted(entries)
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out += b"%d %d\n" % (nums[i], j - i + 1)
        for n in nums[i:j + 1]:
            out += entries[n]
        i = j + 1
    tr = b"/Size %d /Root %s /Prev %d" % (new_size, root, prev)
    if info_ref or info:
        tr += b" /Info " + (info_ref or info)
    if ids:
        tr += b" /ID " + ids
    out += b"trailer\n<<" + tr + b">>\nstartxref\n%d\n%%%%EOF\n" % xref_at
    return bytes(out)


def obj_body(data: bytes, num: int) -> bytes:
    """Latest body of object num (via pikepdf, unparsed) -- used to patch dictionaries."""
    import pikepdf
    with pikepdf.open(io.BytesIO(data)) as pdf:
        return pdf.get_object((num, 0)).unparse(resolved=False)


def dict_body(obj) -> bytes:
    import pikepdf

    def one(v):
        return v.unparse() if isinstance(v, pikepdf.Object) else pikepdf.Object.parse(str(v).encode()).unparse() \
            if not isinstance(v, (int, float)) else str(v).encode()
    return b"<< " + b" ".join(k.encode() + b" " + one(obj.get(k)) for k in obj.keys()) + b" >>"


# ---------------------------------------------------------------- rev1: visible approval signature
def rev1(data: bytes) -> bytes:
    import pikepdf
    with pikepdf.open(io.BytesIO(data)) as pdf:
        root_num = pdf.Root.objgen[0]
        page7 = pdf.pages[6].obj
        p7_num = page7.objgen[0]
        root_body = dict_body(pdf.Root)
        p7_body = dict_body(page7)
        size = len(pdf.objects) + 1
    _, size, _, _, _ = last_xref_info(data)
    sig_v, widget, ap, font, form = size, size + 1, size + 2, size + 3, size + 4
    rect = [LM, 60, LM + 210, 110]
    ap_text = (b"q 0.93 0.95 1 rg 0 0 210 50 re f Q\n"
               b"BT /Helv 15 Tf 0.1 0.2 0.5 rg 6 18 Td (Hannah Pell) Tj ET\n"
               b"BT /Helv 6.5 Tf 0 g 118 36 Td (Digitally signed by) Tj 0 -9 Td (Hannah Pell) Tj "
               b"0 -9 Td (Date: 2026.10.02) Tj 0 -9 Td (09:14:55 +02'00') Tj ET\n")
    objects = {
        ap: b"<< /Type /XObject /Subtype /Form /BBox [0 0 210 50] /Resources << /Font << /Helv %d 0 R >> >> "
            b"/Length %d >>\nstream\n" % (font, len(ap_text)) + ap_text + b"\nendstream",
        font: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        widget: b"<< /Type /Annot /Subtype /Widget /FT /Sig /T (Signature1) /F 4 /Rect [%d %d %d %d] /P %d 0 R "
                b"/V %d 0 R /AP << /N %d 0 R >> /MK << >> >>" % (*rect, p7_num, sig_v, ap),
        form: b"<< /Fields [%d 0 R] /SigFlags 3 >>" % widget,
    }
    # patch root (AcroForm) and page 7 (Annots)
    objects[root_num] = root_body[:-2] + b" /AcroForm %d 0 R >>" % form
    assert not re.search(rb"/Annots", p7_body)
    objects[p7_num] = p7_body[:-2] + b" /Annots [%d 0 R] >>" % widget
    placeholder_len = 8192
    br_placeholder = b"[0 0000000000 0000000000 0000000000]"
    objects[sig_v] = (b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /Name (Hannah Pell) "
                      b"/M (D:20261002091455+02'00') /Reason (I am the author of this document) "
                      b"/ByteRange " + br_placeholder + b" /Contents <" + b"0" * placeholder_len + b"> >>")
    out = append_update(data, objects)
    # fill in ByteRange and a real detached CMS over the signed bytes
    sig_obj_at = out.rindex(b"%d 0 obj\n<< /Type /Sig" % sig_v)
    c0 = out.index(b"/Contents <", sig_obj_at) + len(b"/Contents ")
    c1 = c0 + placeholder_len + 2
    br = b"[0 %010d %010d %010d]" % (c0, c1, len(out) - c1)
    assert len(br) == len(br_placeholder)
    b0 = out.index(br_placeholder, sig_obj_at)
    out = out[:b0] + br + out[b0 + len(br):]
    signed = out[:c0] + out[c1:]
    cms = make_cms(signed)
    hexed = cms.hex().encode().ljust(placeholder_len, b"0")
    assert len(hexed) == placeholder_len
    out = out[:c0 + 1] + hexed + out[c1 - 1:]
    return out


def make_cms(payload: bytes) -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs7
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Hannah Pell"),
                      x509.NameAttribute(NameOID.EMAIL_ADDRESS, "hannah.pell@example.org")])
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(4242).not_valid_before(start).not_valid_after(start + timedelta(days=3650))
            .sign(key, hashes.SHA256()))
    return (pkcs7.PKCS7SignatureBuilder().set_data(payload).add_signer(cert, key, hashes.SHA256())
            .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature,
                                              pkcs7.PKCS7Options.NoCapabilities]))


# ---------------------------------------------------------------- rev2/rev3 via MuPDF incremental saves
def find_rect(page, text):
    hits = page.search_for(text)
    assert hits, text
    return hits


def rev2(path: Path):
    doc = pymupdf.open(path)
    p4 = doc[3]
    for page in doc:  # Acrobat "Find Text & Redact": every occurrence of the name
        for r in page.search_for(NAME):
            page.add_redact_annot(r, text="", fill=(0, 0, 0))
    # whole paragraph B: union of line rects
    words = p4.get_text("words")
    blines = paragraph_rects(p4, P4_B)
    for r in blines:
        p4.add_redact_annot(r, text="", fill=(0, 0, 0))
    p2 = doc[1]
    ft = p2.add_freetext_annot(pymupdf.Rect(LM, 40, LM + 200, 56), FREETEXT, fontsize=9, fontname="helv",
                               text_color=(0, 0, 0.6))
    ft.set_info(title="Hannah Pell", subject="Fill & Sign")
    ft.update()
    doc.saveIncr()
    doc.close()


def paragraph_rects(page, text):
    """Line rectangles covering paragraph `text` on the page (union per line)."""
    start = text.split()[:5]
    words = page.get_text("words")
    tokens = text.split()
    # find start index
    seq = [w[4] for w in words]
    for i in range(len(seq)):
        if seq[i:i + 5] == start:
            break
    else:
        raise AssertionError("paragraph not found")
    chosen = words[i:i + len(tokens)]
    assert [w[4] for w in chosen] == tokens, ([w[4] for w in chosen][:8], tokens[:8])
    lines = {}
    for w in chosen:
        lines.setdefault((w[5], w[6]), []).append(pymupdf.Rect(w[:4]))
    rects = []
    for ws in lines.values():
        r = ws[0]
        for x in ws[1:]:
            r |= x
        rects.append(r + (-1, -1, 1, 1))
    return rects


def rev3(path: Path):
    doc = pymupdf.open(path)
    p4 = doc[3]
    for page in doc:
        if any(a.type[0] == pymupdf.PDF_ANNOT_REDACT for a in page.annots()):
            page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    p2 = doc[1]
    for a in list(p2.annots(types=[pymupdf.PDF_ANNOT_FREE_TEXT])):
        p2.delete_annot(a)
    # p6 "Edit PDF": remove draft text, type the revised chapter
    p6 = doc[5]
    blocks = [b for b in p6.get_text("blocks") if b[1] < H - 60]
    for b in blocks:
        p6.add_redact_annot(pymupdf.Rect(b[:4]) + (-1, -1, 1, 1), fill=None)
    p6.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                        text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    p6.insert_font(fontname="LibSerB", fontfile=F + "LiberationSerif-Bold.ttf")
    p6.insert_font(fontname="LibSer", fontfile=F + "LiberationSerif-Regular.ttf")
    y = 72
    rc = p6.insert_textbox(pymupdf.Rect(LM, y, RM, y + 60), P6_NEW[0], fontname="LibSerB",
                           fontfile=F + "LiberationSerif-Bold.ttf", fontsize=15)
    y += 50
    for t in P6_NEW[1]:
        box = pymupdf.Rect(LM, y, RM, y + 140)
        rc = p6.insert_textbox(box, "    " + t, fontname="LibSer", fontfile=F + "LiberationSerif-Regular.ttf",
                               fontsize=SIZE, lineheight=1.3)
        assert rc >= 0, rc
        used = 140 - rc
        y += used + 8
    doc.delete_page(4)  # reader's report
    doc.set_metadata({**doc.metadata, "title": "The Saltmarsh Letters", "modDate": "D:20261103141500+01'00'",
                      "producer": "Adobe Acrobat Pro (64-bit) 25.1.20432"})
    doc.saveIncr()
    doc.close()


def rev4(data: bytes) -> bytes:
    """Free every object the final revision no longer reaches (Acrobat clean-up save)."""
    import pikepdf
    with pikepdf.open(io.BytesIO(data)) as pdf:
        reach = set()
        stack = [pdf.trailer]
        while stack:
            o = stack.pop()
            if isinstance(o, pikepdf.Object) and o.is_indirect:
                key = o.objgen
                if key in reach:
                    continue
                reach.add(key)
            if isinstance(o, pikepdf.Dictionary) or isinstance(o, pikepdf.Stream):
                for k in list(o.keys()):
                    stack.append(o[k] if not isinstance(o, pikepdf.Stream) else o.stream_dict[k])
            elif isinstance(o, pikepdf.Array):
                stack.extend(list(o))
        all_objs = {(n, g) for n, g in ((ob.objgen) for ob in pdf.objects if ob.objgen != (0, 0))}
    orphans = {n: g + 1 for n, g in sorted(all_objs - reach)}
    return append_update(data, {}, freed=orphans), orphans


def text_of(data: bytes) -> list[str]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    return [p.get_text() for p in doc]


def main():
    d0 = rev0()
    d1 = rev1(d0)
    work = OUT / "_work.pdf"
    work.write_bytes(d1)
    rev2(work)
    d2 = work.read_bytes()
    assert d2.startswith(d1)
    rev3(work)
    d3 = work.read_bytes()
    assert d3.startswith(d2)
    d4, orphans = rev4(d3)
    work.unlink()
    (OUT / "v_marked.pdf").write_bytes(d2)
    (OUT / "v_redact_only.pdf").write_bytes(d3)
    (OUT / "Saltmarsh_Letters_signed_redacted.pdf").write_bytes(d4)
    print("freed in rev4:", orphans)

    def cut(t):
        return t.replace(" " + NAME, "")
    p4_a = cut(P4_A)
    final_pages = [
        [TITLE, SUB, AUTHOR],
        [P2[0], *map(cut, P2[1])],
        [CAPTION, *P3[1]],
        [P4_HEAD, p4_a, P4_C],
        [P6_NEW[0], *P6_NEW[1]],
        [P7[0], *map(cut, P7[1])],
    ]
    forbidden = ["Ashcombe", "Gideon", "Brandywine", "syndicate", "customs men", "Quillfeather", "Reader's report",
                 "orangery", "Orangery", "placeholder", "Thistlewood"]
    marked_pages = [
        [TITLE, SUB, AUTHOR],
        [P2[0], *P2[1]],
        [CAPTION, *P3[1]],
        [P4_HEAD, P4_A, P4_B, P4_C],
        [P5[0], *P5[1]],
        [P6_OLD[0], *P6_OLD[1]],
        [P7[0], *P7[1]],
    ]
    truth = {
        "Saltmarsh_Letters_signed_redacted": {"pages": final_pages, "forbidden": forbidden},
        "v_redact_only": {"pages": final_pages, "forbidden": forbidden},
        # only marked: every viewer still shows the text under red-outlined redaction marks
        "v_marked": {"pages": marked_pages, "forbidden": ["Back to the Water", "boathouse"]},
    }
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
