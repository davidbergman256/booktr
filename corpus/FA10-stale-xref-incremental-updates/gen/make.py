"""Generator for FA10-stale-xref-incremental-updates.

Writes, into the directory given as argv[1] (default: the case dir):
  truth.json          the text each page shows in every revision, per variant
  <variant>.pdf       a 6-page A5 English memoir excerpt (Word-like metadata, embedded Caladea, two JPEG
                      illustrations) saved, then edited and saved INCREMENTALLY three times:
    rev0  original export (classic xref table)
    rev1  "Edit PDF" save: page 2's content stream replaced in place (same object number), new /Info
    rev2  page 5's content stream AND page 5's illustration image replaced (same object numbers)
    rev3  page 3's content stream AND page 3's illustration replaced, new /Info -- the save CRASHED:
      t_crash_tail     rev3 objects written completely, xref table cut off mid-way (no trailer, no
                       startxref, no %%EOF): the last startxref in the file is rev2's (valid) but it is
                       >4 KB from the end, so PDFium (Edge) / MuPDF / Acrobat rebuild the xref and show
                       rev3; pdfminer silently reads rev2.
      m_mid_object     rev3 complete, but its startxref points into the middle of rev3's image stream.
      s_stale_offsets  rev3 complete with a valid startxref, but rev3's xref offsets were computed before
                       the writer re-encoded the new picture, so every rev3 offset is stale (-37 bytes).
Every paragraph carries a page tag word (Ashcombe / Brindle / ...) and each revision a revision word
("hawthorn" in rev3 text), so the reader of the output can tell which revision a page came from.
"""
from __future__ import annotations

import io
import json
import sys
import zlib
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
FONTS = "/usr/share/fonts/truetype/crosextra/"
W, H = 419.53, 595.28  # A5
TITLE, AUTHOR = "The Orchard Years", "Margaret Ellison"
INFO0 = (f"<< /Title ({TITLE}) /Author ({AUTHOR}) /Creator (Microsoft\\256 Word for Microsoft 365) "
         "/Producer (Microsoft\\256 Word for Microsoft 365) /CreationDate (D:20240311094512+01'00') "
         "/ModDate (D:20240311094512+01'00') >>")


def info(n: int, stamp: str) -> str:
    return (f"<< /Title ({TITLE}) /Author ({AUTHOR}) /Creator (Microsoft\\256 Word for Microsoft 365) "
            f"/Producer (Adobe Acrobat Pro 24.1.20643) /CreationDate (D:20240311094512+01'00') "
            f"/ModDate ({stamp}) >>")


# ---------------------------------------------------------------- text of every page and revision
P2 = ["Chapter One: Ashcombe",
      "We moved to Ashcombe in the spring of my eighth year, when the lane was still mud and the orchard "
      "behind the cottage had not been pruned for a decade. My father said the trees were older than the "
      "house, and he was probably right.",
      "The cottage at Ashcombe had three rooms downstairs and two under the roof. My sister and I shared the "
      "smaller one, which smelled of apples in autumn and of damp plaster for the rest of the year.",
      "Every morning the postman left his bicycle against the Ashcombe gate and walked the last stretch, "
      "because the ruts were deep enough to swallow a wheel. He brought news, gossip and, once, a goose."]
P2_R1 = P2[:3] + [
      "Every morning the postman propped his red bicycle against the Ashcombe gate and walked the rest of the "
      "way on foot, because the ruts were deep enough to swallow a wheel. He brought letters, rumours and, "
      "one memorable Tuesday, a live goose in a sack."]
P3 = ["Our neighbour at Brindle Farm kept bees in white hives along the hedge. She wore no veil and claimed "
      "the bees knew her, which none of us children dared to test for ourselves.",
      "In July the Brindle honey was taken off in a single afternoon. We were allowed to turn the handle of "
      "the extractor, and for days afterwards everything we touched was faintly sticky.",
      "The orchard behind the cottage, drawn by my sister in 1952."]
P3_R3 = ["Our neighbour at Brindle Farm kept bees in white hives along the hawthorn hedge. She never wore a "
         "veil and swore the bees recognised her voice, which none of us children ever dared to test.",
         "In July the Brindle honey was taken off in a single long afternoon, and we were allowed to turn the "
         "handle of the extractor until our arms ached. For days afterwards every door handle in the house "
         "was faintly sticky.",
         "Mrs Hale's beehives under the hawthorn hedge, from a photograph taken in 1953."]
P4 = ["Chapter Two: The Winter of the Flood",
      "The river at Cobbold Bridge rose in the night and by morning it had crossed the lower meadow. We "
      "watched from the bedroom window as fence posts drifted past like slow brown boats.",
      "Father waded out to the Cobbold sheep pen with a lantern and a length of rope. He came back soaked to "
      "the chest, carrying a lamb under each arm and laughing at himself.",
      "For a week the Cobbold road was closed, and the village sent bread across in a rowing boat that the "
      "vicar had borrowed from a cousin who fished on the estuary."]
P5 = ["When the water at Dunmore Lane finally went down it left a line of silt along every wall, a tidemark "
      "that my mother scrubbed at for months and never quite removed.",
      "The Dunmore orchard survived, although two of the oldest trees leaned towards the river ever after, "
      "as though they were still listening for it.",
      "The lower meadow at Dunmore after the flood, January 1955."]
P5_R2 = ["When the water at Dunmore Lane finally went down it left a brown line of silt along every wall, a "
         "tidemark that my mother scrubbed at all spring and never entirely removed.",
         "The Dunmore orchard survived the winter, although the two oldest pear trees leaned towards the river "
         "ever after, as though they were still listening for it at night.",
         "The flooded lane below Dunmore, photographed by the vicar in January 1955."]
P6 = ["Chapter Three: Leaving",
      "We left Elverton station on a grey September morning with two trunks, a crate of preserves and the "
      "cat in a basket that she disliked intensely.",
      "From the Elverton train I could see the orchard for perhaps half a minute, a smudge of green above the "
      "hedges, and then the cutting closed around us and it was gone.",
      "I have been back to Elverton only once since then. The cottage is a holiday let now, and somebody has "
      "cut down every one of the apple trees."]


# ---------------------------------------------------------------- pictures
def picture(kind: str, size=(900, 560)) -> bytes:
    img = Image.new("RGB", size, (250, 246, 232))
    d = ImageDraw.Draw(img)
    if kind == "orchard":
        d.rectangle([0, 380, 900, 560], fill=(120, 160, 80))
        for x in range(60, 900, 160):
            d.rectangle([x + 40, 250, x + 58, 400], fill=(100, 70, 40))
            d.ellipse([x, 140, x + 100, 280], fill=(60, 130, 60))
            for k in range(5):
                d.ellipse([x + 15 + 15 * k, 190 + (k % 2) * 30, x + 27 + 15 * k, 202 + (k % 2) * 30],
                          fill=(200, 30, 30))
    elif kind == "hives":
        d.rectangle([0, 0, 900, 300], fill=(170, 200, 230))
        d.rectangle([0, 300, 900, 560], fill=(90, 140, 60))
        for x in range(40, 900, 120):
            d.ellipse([x - 30, 150, x + 60, 320], fill=(40, 100, 40))  # hawthorn hedge
        for x in range(80, 860, 190):
            d.rectangle([x, 330, x + 110, 470], fill=(245, 245, 240), outline=(80, 80, 80), width=4)
            d.polygon([(x - 10, 330), (x + 55, 290), (x + 120, 330)], fill=(230, 230, 225))
            for k in range(4):
                d.line([x, 360 + 28 * k, x + 110, 360 + 28 * k], fill=(150, 150, 150), width=3)
    elif kind == "meadow":
        d.rectangle([0, 0, 900, 250], fill=(180, 180, 175))
        d.rectangle([0, 250, 900, 560], fill=(120, 150, 90))
        for x in range(0, 900, 70):
            d.line([x, 300, x + 40, 300], fill=(110, 90, 60), width=6)
    elif kind == "lane":
        d.rectangle([0, 0, 900, 220], fill=(200, 200, 205))
        d.polygon([(380, 560), (520, 560), (470, 220), (440, 220)], fill=(110, 90, 60))
        d.rectangle([0, 380, 900, 560], fill=(120, 110, 95))
        for x in range(20, 900, 90):
            d.rectangle([x, 200, x + 12, 330], fill=(70, 50, 30))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


# ---------------------------------------------------------------- simple PDF writer
class Font:
    def __init__(self, path: str, name: str):
        self.data = Path(path).read_bytes()
        tt = TTFont(path)
        self.upm = tt["head"].unitsPerEm
        cmap = tt.getBestCmap()
        hmtx = tt["hmtx"]
        self.widths = []
        for code in range(32, 256):
            ch = bytes([code]).decode("cp1252", "replace")
            gname = cmap.get(ord(ch))
            self.widths.append(round(hmtx[gname][0] * 1000 / self.upm) if gname else 0)
        self.name = name
        hhea, os2 = tt["hhea"], tt["OS/2"]
        self.ascent = round(hhea.ascent * 1000 / self.upm)
        self.descent = round(hhea.descent * 1000 / self.upm)
        self.cap = round(getattr(os2, "sCapHeight", 700) * 1000 / self.upm)
        self.bbox = [round(v * 1000 / self.upm) for v in (tt["head"].xMin, tt["head"].yMin,
                                                           tt["head"].xMax, tt["head"].yMax)]

    def width(self, text: str, size: float) -> float:
        return sum(self.widths[b - 32] if b >= 32 else 0 for b in text.encode("cp1252")) * size / 1000


REG = Font(FONTS + "Caladea-Regular.ttf", "Caladea")
BOLD = Font(FONTS + "Caladea-Bold.ttf", "Caladea-Bold")


def esc(text: str) -> str:
    raw = text.encode("cp1252")
    out = []
    for b in raw:
        if b in (0x28, 0x29, 0x5C):
            out.append("\\" + chr(b))
        elif b < 32 or b > 126:
            out.append("\\%03o" % b)
        else:
            out.append(chr(b))
    return "".join(out)


def wrap(text: str, font: Font, size: float, width: float, indent: float = 0) -> list[str]:
    lines, cur = [], ""
    avail = width - indent
    for word in text.split():
        trial = (cur + " " + word).strip()
        if font.width(trial, size) <= avail:
            cur = trial
        else:
            lines.append(cur)
            cur, avail = word, width
    lines.append(cur)
    return lines


ML, MR, MT = 50, 50, 55
TW = W - ML - MR


def page_content(page_no: int, blocks: list[tuple], has_image: bool) -> bytes:
    """blocks: (kind, text) with kind in title/byline/head/body/caption/image."""
    ops = []
    y = H - MT
    for kind, text in blocks:
        if kind == "title":
            y -= 180
            ops.append(f"BT /F2 26 Tf {(W - BOLD.width(text, 26)) / 2:.2f} {y:.2f} Td ({esc(text)}) Tj ET")
            y -= 40
        elif kind == "byline":
            ops.append(f"BT /F1 14 Tf {(W - REG.width(text, 14)) / 2:.2f} {y:.2f} Td ({esc(text)}) Tj ET")
        elif kind == "head":
            y -= 20
            ops.append(f"BT /F2 15 Tf {ML} {y:.2f} Td ({esc(text)}) Tj ET")
            y -= 14
        elif kind == "body":
            lines = wrap(text, REG, 11, TW, 14)
            for i, line in enumerate(lines):
                y -= 14.5
                x = ML + (14 if i == 0 else 0)
                words = line.split(" ")
                last = i == len(lines) - 1
                if not last and len(words) > 1:  # justified: word spacing via Tw
                    gap = (TW - (14 if i == 0 else 0) - REG.width(line, 11)) / (len(words) - 1)
                    ops.append(f"BT /F1 11 Tf {gap:.3f} Tw {x:.2f} {y:.2f} Td ({esc(line)}) Tj ET")
                else:
                    ops.append(f"BT /F1 11 Tf 0 Tw {x:.2f} {y:.2f} Td ({esc(line)}) Tj ET")
            y -= 4
        elif kind == "image":
            iw, ih = 300, 300 * 560 / 900
            y -= ih + 10
            ops.append(f"q {iw} 0 0 {ih:.2f} {(W - iw) / 2:.2f} {y:.2f} cm /Im1 Do Q")
        elif kind == "caption":
            y -= 13
            ops.append(f"BT /F1 9 Tf 0 Tw {(W - REG.width(text, 9)) / 2:.2f} {y:.2f} Td ({esc(text)}) Tj ET")
    if page_no > 1:
        folio = str(page_no)
        ops.append(f"BT /F1 9 Tf 0 Tw {(W - REG.width(folio, 9)) / 2:.2f} 30 Td ({folio}) Tj ET")
    return zlib.compress("\n".join(ops).encode("latin-1"), 9)


def stream_obj(data: bytes, extra: str = "") -> bytes:
    return f"<< /Length {len(data)} {extra}>>\nstream\n".encode() + data + b"\nendstream"


def blocks_for(texts: list[str], heading: bool, image: bool) -> list[tuple]:
    out = []
    body = list(texts)
    if heading:
        out.append(("head", body.pop(0)))
    caption = body.pop() if image else None
    out += [("body", t) for t in body]
    if image:
        out += [("image", None), ("caption", caption)]
    return out


# object numbers
CATALOG, PAGES, INFO = 1, 2, 3
F1, FD1, FF1, F2, FD2, FF2 = 4, 5, 6, 7, 8, 9
IMG3, IMG5 = 10, 11
PAGE0 = 12  # page n (1-based) = PAGE0 + 2*(n-1), its content = +1


def font_objs(font: Font, fobj: int, fdobj: int, ffobj: int) -> dict[int, bytes]:
    ff = zlib.compress(font.data, 9)
    return {
        fobj: (f"<< /Type /Font /Subtype /TrueType /BaseFont /{font.name} /FirstChar 32 /LastChar 255 "
               f"/Widths [{' '.join(map(str, font.widths))}] /Encoding /WinAnsiEncoding "
               f"/FontDescriptor {fdobj} 0 R >>").encode(),
        fdobj: (f"<< /Type /FontDescriptor /FontName /{font.name} /Flags 34 /FontBBox [{' '.join(map(str, font.bbox))}] "
                f"/ItalicAngle 0 /Ascent {font.ascent} /Descent {font.descent} /CapHeight {font.cap} /StemV 80 "
                f"/FontFile2 {ffobj} 0 R >>").encode(),
        ffobj: stream_obj(ff, f"/Filter /FlateDecode /Length1 {len(font.data)} "),
    }


def image_obj(jpg: bytes) -> bytes:
    im = Image.open(io.BytesIO(jpg))
    return stream_obj(jpg, f"/Type /XObject /Subtype /Image /Width {im.width} /Height {im.height} "
                           f"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode ")


PAGE_TEXTS = {1: [TITLE, AUTHOR], 2: P2, 3: P3, 4: P4, 5: P5, 6: P6}
HEADED = {2, 4, 6}
IMAGED = {3: IMG3, 5: IMG5}


def content_for(n: int, texts: list[str]) -> bytes:
    if n == 1:
        return stream_obj(page_content(1, [("title", TITLE), ("byline", AUTHOR)], False), "/Filter /FlateDecode ")
    return stream_obj(page_content(n, blocks_for(texts, n in HEADED, n in IMAGED), n in IMAGED),
                      "/Filter /FlateDecode ")


def rev0() -> dict[int, bytes]:
    objs: dict[int, bytes] = {}
    kids = " ".join(f"{PAGE0 + 2 * i} 0 R" for i in range(6))
    objs[CATALOG] = f"<< /Type /Catalog /Pages {PAGES} 0 R /Lang (en-GB) >>".encode()
    objs[PAGES] = f"<< /Type /Pages /Kids [{kids}] /Count 6 >>".encode()
    objs[INFO] = INFO0.encode()
    objs.update(font_objs(REG, F1, FD1, FF1))
    objs.update(font_objs(BOLD, F2, FD2, FF2))
    objs[IMG3] = image_obj(picture("orchard"))
    objs[IMG5] = image_obj(picture("meadow"))
    for n in range(1, 7):
        pobj = PAGE0 + 2 * (n - 1)
        xo = f" /XObject << /Im1 {IMAGED[n]} 0 R >>" if n in IMAGED else ""
        objs[pobj] = (f"<< /Type /Page /Parent {PAGES} 0 R /MediaBox [0 0 {W} {H}] /Contents {pobj + 1} 0 R "
                      f"/Resources << /Font << /F1 {F1} 0 R /F2 {F2} 0 R >>{xo} /ProcSet [/PDF /Text /ImageC] >> >>"
                      ).encode()
        objs[pobj + 1] = content_for(n, PAGE_TEXTS[n])
    return objs


def serialize(objs: dict[int, bytes], start: int) -> tuple[bytes, dict[int, int]]:
    out = io.BytesIO()
    offsets = {}
    for num in sorted(objs):
        offsets[num] = start + out.tell()
        out.write(f"{num} 0 obj\n".encode() + objs[num] + b"\nendobj\n")
    return out.getvalue(), offsets


def xref_table(offsets: dict[int, int], first: bool) -> bytes:
    lines = [b"xref"]
    nums = sorted(offsets)
    if first:
        nums = [0] + nums
    # subsections of consecutive numbers
    groups, cur = [], [nums[0]]
    for n in nums[1:]:
        if n == cur[-1] + 1:
            cur.append(n)
        else:
            groups.append(cur)
            cur = [n]
    groups.append(cur)
    for g in groups:
        lines.append(f"{g[0]} {len(g)}".encode())
        for n in g:
            lines.append(b"0000000000 65535 f\r" if n == 0 else f"{offsets[n]:010d} 00000 n\r".encode())
    return b"\n".join(lines) + b"\n"


SIZE = PAGE0 + 12
FILE_ID = "<6A1F0C9E2B7D4E21A3C5F00B19E8D7C4>"


def build(variant: str) -> bytes:
    pdf = io.BytesIO()
    pdf.write(b"%PDF-1.7\n%\xb5\xb5\xb5\xb5\n")
    body, offs = serialize(rev0(), pdf.tell())
    pdf.write(body)
    xref_at = pdf.tell()
    pdf.write(xref_table(offs, True))
    pdf.write(f"trailer\n<< /Size {SIZE} /Root {CATALOG} 0 R /Info {INFO} 0 R /ID [{FILE_ID} {FILE_ID}] >>\n"
              f"startxref\n{xref_at}\n%%EOF\n".encode())
    prev = xref_at

    def update(objs: dict[int, bytes], damage: str | None = None) -> None:
        nonlocal prev
        start = pdf.tell()
        body, offs = serialize(objs, start)
        pdf.write(body)
        xref_at = pdf.tell()
        if damage == "crash_tail":
            table = xref_table(offs, False)
            pdf.write(table[: len(table) // 2])  # writer died here
            return
        if damage == "stale_offsets":
            offs = {n: o - 37 for n, o in offs.items()}
        pdf.write(xref_table(offs, False))
        startxref = xref_at
        if damage == "mid_object":
            startxref = offs[IMG3] + len(objs[IMG3]) // 2
        pdf.write(f"trailer\n<< /Size {SIZE} /Root {CATALOG} 0 R /Info {INFO} 0 R /ID [{FILE_ID} "
                  f"<{(prev * 7919) % (1 << 64):032X}>] /Prev {prev} >>\nstartxref\n{startxref}\n%%EOF\n".encode())
        prev = xref_at

    update({INFO: info(1, "D:20240402181133+02'00'").encode(), PAGE0 + 3: content_for(2, P2_R1)})
    update({INFO: info(2, "D:20240519100208+02'00'").encode(), IMG5: image_obj(picture("lane")),
            PAGE0 + 9: content_for(5, P5_R2)})
    damage = {"t": "crash_tail", "m": "mid_object", "s": "stale_offsets"}[variant]
    update({INFO: info(3, "D:20240607213045+02'00'").encode(), IMG3: image_obj(picture("hives")),
            PAGE0 + 5: content_for(3, P3_R3)}, damage)
    return pdf.getvalue()


VARIANTS = {"t": "t_crash_tail.pdf", "m": "m_mid_object.pdf", "s": "s_stale_offsets.pdf"}

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for key, name in VARIANTS.items():
        (OUT / name).write_bytes(build(key))
    viewer = {1: [TITLE, AUTHOR], 2: P2_R1, 3: P3_R3, 4: P4, 5: P5_R2, 6: P6}  # what viewers show (rev3)
    rev2 = {**viewer, 3: P3}
    (OUT / "truth.json").write_text(json.dumps({
        "viewer_pages": [viewer[n] for n in range(1, 7)],
        "rev2_pages": [rev2[n] for n in range(1, 7)],
        "stale_only": {"p2_rev0": P2[3], "p3_rev0": P3, "p5_rev0": P5},
        "images": {"page3_rev3": "hives", "page3_rev0": "orchard", "page5_rev2": "lane", "page5_rev0": "meadow"},
    }, indent=1, ensure_ascii=False), "utf-8")
