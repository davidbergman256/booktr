"""Generate FB14 case PDFs: a short English book saved incrementally with a damaged trailer.

base.pdf             undamaged control (reportlab, Liberation Serif, A5, title page + 3 pages prose)
a_info_selfref.pdf   incremental metadata update; trailer /Info 13 0 R, and object 13 is written as
                     "13 0 R" (an indirect reference to itself) - a buggy metadata editor wrote the
                     reference instead of the dictionary. Viewers ignore the bad /Info.
b_prev_selfloop.pdf  incremental metadata update with a complete xref table whose trailer /Prev points
                     at its own xref section (writer copied startxref of the new section into /Prev).
                     Viewers stop at the loop; the complete table still locates every object.
c_info_cycle_prev_stream.pdf  update where /Info 13 -> "14 0 R", 14 -> "13 0 R" (two-object cycle) and
                     an older update's /Prev points at a content stream instead of an xref.
Run: toolsvenv/bin/python gen/make.py OUTDIR
"""
import re
import sys
from pathlib import Path

from reportlab.lib.pagesizes import A5
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
FONTS = "/usr/share/fonts/truetype/liberation"
pdfmetrics.registerFont(TTFont("LibSerif", f"{FONTS}/LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("LibSerif-Bold", f"{FONTS}/LiberationSerif-Bold.ttf"))

TITLE = ["The Lantern Keeper", "A Story of the Northern Coast", "Margaret Ellison"]
CHAPTERS = [
    ("Chapter One: The Lighthouse", [
        "The lighthouse stood at the end of a long stony spit, and every evening Thomas climbed its one hundred and twelve steps to light the great lamp before the sun touched the sea.",
        "He had kept the light for nineteen years, ever since his father had grown too weak to manage the stairs, and in all that time the lamp had never once failed to burn until dawn.",
        "The fishermen of the village called him the quiet keeper, because he spoke so rarely in the tavern, yet every one of them owed him a safe return on some black and stormy night.",
    ]),
    ("Chapter Two: The Storm", [
        "In the autumn of that year a storm came out of the north with a fury that nobody in the village could remember, and the waves broke clean over the rocks below the tower.",
        "Thomas worked through the night, trimming the wick and polishing the salt from the glass, while the wind howled against the iron gallery and shook the whole building to its foundations.",
        "Near midnight he saw a small light flickering far out beyond the reef, rising and falling with the swell, and he knew at once that a boat was in terrible danger.",
    ]),
    ("Chapter Three: The Rescue", [
        "He rang the warning bell until his arms ached, and soon he saw lanterns moving along the harbour wall as the men of the village hurried down to launch the lifeboat.",
        "By morning the storm had passed, the sea lay grey and exhausted under a pale sky, and four tired sailors sat wrapped in blankets beside the fire in the keeper's small kitchen.",
        "They thanked him again and again, but Thomas only smiled, poured them hot tea, and went back up the stairs to clean the lamp for the coming night.",
    ]),
]


def build_base(path: Path) -> None:
    body = ParagraphStyle("body", fontName="LibSerif", fontSize=11, leading=15, alignment=TA_JUSTIFY,
                          firstLineIndent=12, spaceAfter=4)
    head = ParagraphStyle("head", fontName="LibSerif-Bold", fontSize=15, leading=19, spaceAfter=12)
    t1 = ParagraphStyle("t1", fontName="LibSerif-Bold", fontSize=24, leading=30, alignment=TA_CENTER)
    t2 = ParagraphStyle("t2", fontName="LibSerif", fontSize=14, leading=20, alignment=TA_CENTER)
    story = [Spacer(1, 50 * mm), Paragraph(TITLE[0], t1), Spacer(1, 8 * mm), Paragraph(TITLE[1], t2),
             Spacer(1, 30 * mm), Paragraph(TITLE[2], t2), PageBreak()]
    for i, (heading, paras) in enumerate(CHAPTERS):
        story.append(Paragraph(heading, head))
        story.extend(Paragraph(p, body) for p in paras)
        if i < len(CHAPTERS) - 1:
            story.append(PageBreak())
    doc = SimpleDocTemplate(str(path), pagesize=A5, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=20 * mm, bottomMargin=20 * mm, title=TITLE[0], author=TITLE[2],
                            creator="Microsoft Word for Microsoft 365", producer="Microsoft Word for Microsoft 365")
    doc.build(story)


def tail_info(data: bytes):
    startxref = int(re.findall(rb"startxref\s+(\d+)", data)[-1])
    size = int(re.findall(rb"/Size\s+(\d+)", data)[-1])
    root = re.findall(rb"/Root\s+(\d+\s+\d+\s+R)", data)[-1]
    ident = re.findall(rb"/ID\s*(\[[^\]]*\])", data)
    return startxref, size, root, (ident[-1] if ident else None)


def append_update(data: bytes, objects: dict, info: bytes, prev: int | None, size: int, root: bytes,
                  ident, self_prev: bool = False, full: bool = False) -> bytes:
    """Append a classic incremental update (objects, xref subsections, trailer)."""
    if not data.endswith(b"\n"):
        data += b"\n"
    offsets = {}
    out = bytearray(data)
    for num, body in objects.items():
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    xref_pos = len(out)
    out += b"xref\n"
    if full:
        # Some writers emit a complete table in every update section.
        for m in re.finditer(rb"(?:^|\n)(\d+) 0 obj", data):
            offsets.setdefault(int(m[1]), m.end() - len(m[0].lstrip(b"\n")))
        out += b"0 1\n0000000000 65535 f \n"
    for num in sorted(offsets):
        out += b"%d 1\n%010d 00000 n \n" % (num, offsets[num])
    new_size = max(size, max(offsets) + 1)
    trailer = b"<< /Size %d /Root %s /Info %s" % (new_size, root, info)
    p = xref_pos if self_prev else prev
    if p is not None:
        trailer += b" /Prev %d" % p
    if ident:
        trailer += b" /ID " + ident
    trailer += b" >>"
    out += b"trailer\n" + trailer + b"\nstartxref\n%d\n%%%%EOF\n" % xref_pos
    return bytes(out)


META = (b"<< /Title (The Lantern Keeper) /Author (Margaret Ellison) /Creator (Microsoft Word for Microsoft 365)"
        b" /Producer (Microsoft Word for Microsoft 365; modified by PDF Metadata Editor 2.1)"
        b" /ModDate (D:20240312101500+01'00') >>")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    base = OUT / "base.pdf"
    build_base(base)
    data = base.read_bytes()
    startxref, size, root, ident = tail_info(data)

    # a: /Info points at an object that is itself only a reference to itself.
    a = append_update(data, {size: b"%d 0 R" % size}, b"%d 0 R" % size, startxref, size, root, ident)
    (OUT / "a_info_selfref.pdf").write_bytes(a)

    # b: well-formed new Info, but /Prev points at the update's own xref section.
    b = append_update(data, {size: META}, b"%d 0 R" % size, None, size, root, ident, self_prev=True, full=True)
    (OUT / "b_prev_selfloop.pdf").write_bytes(b)

    # c: first update (good metadata) with /Prev to a content stream object; second update whose
    # /Info is a two-object reference cycle; its /Prev correctly points at the first update.
    stream_obj = int(re.search(rb"(\d+) 0 obj\s*<<[^>]*/Length", data)[1])
    stream_pos = re.search(rb"\n%d 0 obj" % stream_obj, data).start() + 1
    c1 = append_update(data, {size: META}, b"%d 0 R" % size, stream_pos, size, root, ident)
    x1, size1, _, _ = tail_info(c1)
    c2 = append_update(c1, {size1: b"%d 0 R" % (size1 + 1), size1 + 1: b"%d 0 R" % size1},
                       b"%d 0 R" % size1, x1, size1, root, ident)
    (OUT / "c_info_cycle_prev_stream.pdf").write_bytes(c2)


if __name__ == "__main__":
    main()
