"""Generate the 46-incremental-updates PDFs (tools venv: reportlab, pikepdf, pillow).

A 7-page English gardening memoir (A5, Carlito 10.5/14, "Microsoft Word" style)
written as a PDF 2.0, linearized ("Fast Web View"), object-stream / xref-stream
file, then edited and saved INCREMENTALLY the way Acrobat Save and online
editors do (all edits are appended after the original %%EOF; nothing is rewritten):

  rev0  original: title page, Chapter One (p2), illustration + caption + paragraph (p3),
        Chapter Two (p4), "Editor's queries" page (p5), Chapter Three (p6, p7).
  rev1  (xref stream update, Acrobat-style Save):
        * p5 "Editor's queries" DELETED: removed from /Kids, its page and content objects freed
          (xref type-0 entries, generation bumped);
        * p4's content stream REPLACED under the same object number (revised paragraph 2);
        * new /Info Title / ModDate.
  rev2  (online editor "Whiteout" + "Add text"): extra content streams paint white boxes over
        p6's heading and 2nd paragraph and type the corrected ones on top, and white out p2's
        3rd paragraph (struck, nothing typed over it).
  rev3  (variant c only): a white-filled Square comment annotation hides p7's last paragraph
        ("delete this"), with an appearance stream, printable.

Variants written (argv[1] = output dir):
  a_struct.pdf   rev0+rev1
  b_whiteout.pdf rev0+rev1+rev2
  The_Quince_Hedge.pdf  rev0+rev1+rev2+rev3 (the case PDF)
truth.json: what a viewer (Acrobat/Edge) shows, per page, plus strings that must NOT appear.
"""
import io
import json
import re
import sys
import zlib
from pathlib import Path

import pikepdf
from PIL import Image, ImageDraw
from reportlab import rl_config
from reportlab.lib.pagesizes import A5
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

rl_config.invariant = 1
OUT = Path(sys.argv[1])
F = "/usr/share/fonts/truetype/crosextra/"
pdfmetrics.registerFont(TTFont("Carlito", F + "Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", F + "Carlito-Bold.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Italic", F + "Carlito-Italic.ttf"))
W, H = A5
LM, RM, TOP = 54, W - 54, H - 70
SIZE, LEAD = 10.5, 14
TITLE, SUB, AUTHOR = "The Quince Hedge", "A Gardener's Year in Thornbury", "Harriet Vale"

PAGES = {
    2: ("Chapter One: Thornbury", [
        "The garden at Thornbury came to us with the house, a long narrow strip that ran down to the brook and "
        "had been left to its own devices for the better part of twenty years.",
        "Our first Thornbury winter was spent with a saw and a bonfire. Every Saturday we cut back another stretch "
        "of bramble and found something underneath: a stone path, a rusted roller, a bed of snowdrops.",
        "By March the Thornbury hedge stood revealed as a row of old quinces, gnarled and leaning, their pale "
        "blossom opening a fortnight before anything else in the lane.",
    ]),
    3: (None, [
        "The Lowmoor nursery sent us three young trees that spring, wrapped in sacking and smelling of wet earth. "
        "We planted them where the old shed had stood, because the soil there was the only soil without stones.",
    ]),
    4: ("Chapter Two: Grafting Season", [
        "Old Mr Penrose at Kestle Farm taught us to graft in the first week of April, standing in his barn with "
        "a knife so sharp that he would not let either of us touch it until the third lesson.",
        "The Kestle method is simple: a clean slanting cut on the rootstock, a matching cut on the scion, the two "
        "bound tightly with raffia and sealed with warm wax before the wood can dry.",
        "Of the twelve Kestle grafts we made that year, nine took. Mr Penrose declared it beginner's luck and "
        "refused to take any credit, though he came round every week to inspect them.",
    ]),
    5: ("Editor's queries", [
        "EDITOR QUERY: Harriet, can you confirm the Penrose spelling with the family before we go to print? "
        "Also check the date of the flood; Marsh Lane records say 1987, not 1986.",
        "EDITOR QUERY: The bonfire anecdote overlaps with chapter four. Suggest cutting one of them. "
        "Placeholder text for the plate on page three still needs the photographer's credit.",
    ]),
    6: ("Chapter Three: The Fruit Store", [
        "The fruit store at Wrenfold had been a dairy once, with slate shelves and a north-facing window that "
        "kept it cool even in August. We scrubbed it out and lined the shelves with newspaper.",
        "Each Wrenfold quince was wrapped in tissue and laid on the slate so that none of them touched. The "
        "scent filled the whole house by November and lingered in our coats until spring.",
        "We made jelly from the Wrenfold windfalls, boiling the fruit for hours until the kitchen windows ran "
        "with steam and the syrup turned from gold to a deep and glowing amber.",
    ]),
    7: (None, [
        "On the shortest day we carried a basket of Yarrowby quinces to every house in the lane. Some neighbours "
        "had never seen one before and asked whether they were some kind of pear.",
        "The Yarrowby children took theirs home and set them on the windowsill, where they glowed like small "
        "lamps against the frost, and nobody had the heart to cook them.",
        "Next year, we promised ourselves, the Yarrowby hedge would be pruned properly, and the jelly would set "
        "on the first attempt rather than the third.",
    ]),
}
CAPTION = "Plate 1. The quince hedge at Thornbury in blossom, drawn from the brook path."
# rev1 replaces page 4 paragraph 2 (content stream replaced under the same object number)
P4_OLD = PAGES[4][1][1]
P4_NEW = ("The Kestle method, as Mr Penrose taught it, is a whip-and-tongue graft: matching slanting cuts on "
          "rootstock and scion, locked together, bound tightly with raffia and sealed with warm grafting wax.")
# rev2 whiteouts page 6 paragraph 2 and types the corrected one on top
P6_OLD = PAGES[6][1][1]
P6_NEW = ("Each Wrenfold quince was wrapped in brown paper and laid on the slate so that none of them touched. "
          "Their scent filled the house by November and lingered in our coats until spring.")
H6_NEW = "Chapter Three: The Apple Loft"
P2_STRUCK = PAGES[2][1][2]
# rev3 (variant c) hides page 7 paragraph 3 under a white Square comment
P7_HIDDEN = PAGES[7][1][2]


def illustration() -> bytes:
    img = Image.new("RGB", (900, 560), (246, 241, 226))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 400, 900, 560], fill=(120, 150, 90))
    for i in range(7):
        x = 70 + i * 120
        d.rectangle([x + 30, 250, x + 45, 420], fill=(95, 70, 45))
        d.ellipse([x - 20, 120, x + 95, 280], fill=(70 + i * 9, 120, 60))
        for k in range(9):
            bx, by = x + (k * 37) % 110 - 15, 140 + (k * 53) % 120
            d.ellipse([bx, by, bx + 12, by + 12], fill=(250, 225, 230))
    d.line([0, 470, 900, 500], fill=(80, 120, 170), width=12)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def para_lines(text, font="Carlito"):
    return simpleSplit(text, font, SIZE, RM - LM)


positions = {}  # (page, para index) -> (top y of first baseline, n lines)


def build_base() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5, pageCompression=1)
    c.setTitle("The Quince Hedge (draft 3)")
    c.setAuthor(AUTHOR)
    c.setCreator("Microsoft® Word for Microsoft 365")
    c.setProducer("Microsoft® Word for Microsoft 365")
    # title page
    c.setFont("Carlito-Bold", 24)
    c.drawCentredString(W / 2, H * .62, TITLE)
    c.setFont("Carlito-Italic", 13)
    c.drawCentredString(W / 2, H * .62 - 30, SUB)
    c.setFont("Carlito", 12)
    c.drawCentredString(W / 2, H * .62 - 70, AUTHOR)
    c.showPage()
    jpg = ImageReader(io.BytesIO(illustration()))
    for pno in range(2, 8):
        heading, paras = PAGES[pno]
        y = TOP
        if heading:
            c.setFont("Carlito-Bold", 15)
            c.drawString(LM, y, heading)
            y -= 34
        if pno == 3:
            iw = RM - LM
            ih = iw * 560 / 900
            c.drawImage(jpg, LM, y - ih, iw, ih)
            y -= ih + 16
            c.setFont("Carlito-Italic", 9)
            for line in simpleSplit(CAPTION, "Carlito-Italic", 9, RM - LM):
                c.drawString(LM, y, line)
                y -= 12
            y -= 14
        c.setFont("Carlito", SIZE)
        for i, para in enumerate(paras):
            lines = para_lines(para)
            positions[(pno, i)] = (y, len(lines))
            for line in lines:
                c.drawString(LM, y, line)
                y -= LEAD
            y -= 8
        c.setFont("Carlito", 9)
        c.drawCentredString(W / 2, 36, str(pno))
        c.showPage()
    c.save()
    return buf.getvalue()


def rev0(base: bytes) -> bytes:
    pdf = pikepdf.open(io.BytesIO(base))
    out = io.BytesIO()
    pdf.save(out, linearize=True, object_stream_mode=pikepdf.ObjectStreamMode.generate,
             force_version="2.0", deterministic_id=True)
    return out.getvalue()



def rect_of(pno, i, ph=H):
    y, n = positions[(pno, i)]
    import pymupdf
    return pymupdf.Rect(LM - 2, ph - (y + SIZE * .95), RM + 2, ph - (y - (n - 1) * LEAD - SIZE * .3))


def save_incr(doc) -> bytes:
    doc.saveIncr()
    return Path(doc.name).read_bytes()


def main():
    import pymupdf
    OUT.mkdir(parents=True, exist_ok=True)
    work = OUT / "_work.pdf"
    data = rev0(build_base())
    pdf = pikepdf.open(io.BytesIO(data))
    assert pdf.pdf_version == "2.0" and pdf.is_linearized
    pdf.close()
    work.write_bytes(data)
    # ---- rev1: Acrobat-style Save: delete the "Editor's queries" page (objects freed), replace p4 paragraph 2
    doc = pymupdf.open(work)
    p5 = doc[4]
    dead = [p5.xref] + [x for x in p5.get_contents()]
    doc.delete_page(4)
    for x in dead:
        doc._deleteObject(x)
    p4 = doc[3]
    r = rect_of(4, 1)
    p4.add_redact_annot(r)
    p4.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    p4.insert_font(fontname="Carl", fontfile=F + "Carlito-Regular.ttf")
    y, n = positions[(4, 1)]
    for k, line in enumerate(para_lines(P4_NEW)):
        p4.insert_text((LM, H - (y - k * LEAD)), line, fontname="Carl", fontsize=SIZE)
    doc.set_metadata({**doc.metadata, "title": TITLE, "modDate": "D:20240611093000+01'00'",
                      "producer": "Adobe Acrobat Pro (64-bit) 24.2.20759"})
    a = save_incr(doc)
    doc.close()
    (OUT / "a_struct.pdf").write_bytes(a)
    # ---- rev2: online editor whiteout + add text on (old) page 6, now page index 4
    doc = pymupdf.open(work)
    pg = doc[4]
    pg.draw_rect(rect_of(6, 1), color=None, fill=(1, 1, 1), overlay=True)
    pg.insert_font(fontname="Helv", fontfile=None)
    y, n = positions[(6, 1)]
    for k, line in enumerate(simpleSplit(P6_NEW, "Helvetica", SIZE - .5, RM - LM)):
        pg.insert_text((LM, H - (y - k * LEAD)), line, fontname="helv", fontsize=SIZE - .5)
    # a paragraph struck from Chapter One: whiteout only, nothing typed over it
    doc[1].draw_rect(rect_of(2, 2), color=None, fill=(1, 1, 1), overlay=True)
    # renamed chapter heading on the same page as the corrected paragraph
    y = TOP
    pg.draw_rect(pymupdf.Rect(LM - 2, H - (y + 15 * .95), RM + 2, H - (y - 15 * .3)), color=None,
                 fill=(1, 1, 1), overlay=True)
    pg.insert_text((LM, H - y), H6_NEW, fontname="helv", fontsize=14)
    b = save_incr(doc)
    doc.close()
    (OUT / "b_whiteout.pdf").write_bytes(b)
    # ---- rev3: white Square comment hides (old) page 7 paragraph 3
    doc = pymupdf.open(work)
    pg = doc[5]
    an = pg.add_rect_annot(rect_of(7, 2))
    an.set_colors(stroke=(1, 1, 1), fill=(1, 1, 1))
    an.set_info(content="delete this", title="Harriet")
    an.update()
    c = save_incr(doc)
    doc.close()
    (OUT / "The_Quince_Hedge.pdf").write_bytes(c)
    work.unlink()
    viewer = {1: [TITLE, SUB, AUTHOR]}
    for pno in (2, 3, 4, 6, 7):
        heading, paras = PAGES[pno]
        texts = ([heading] if heading else []) + ([CAPTION] if pno == 3 else []) + list(paras)
        viewer[pno] = texts
    viewer[4] = [t if t != P4_OLD else P4_NEW for t in viewer[4]]
    truth = {
        "title": TITLE,
        "a_struct": {"pages": [viewer[p] for p in (1, 2, 3, 4, 6, 7)],
                     "absent": [P4_OLD, *PAGES[5][1], PAGES[5][0]]},
    }
    vb = dict(viewer)
    vb[6] = [{P6_OLD: P6_NEW, PAGES[6][0]: H6_NEW}.get(t, t) for t in vb[6]]
    vb[2] = [t for t in vb[2] if t != P2_STRUCK]
    truth["b_whiteout"] = {"pages": [vb[p] for p in (1, 2, 3, 4, 6, 7)],
                           "absent": truth["a_struct"]["absent"] + [P6_OLD, P2_STRUCK, PAGES[6][0]]}
    vc = dict(vb)
    vc[7] = [t for t in vc[7] if t != P7_HIDDEN]
    truth["The_Quince_Hedge"] = {"pages": [vc[p] for p in (1, 2, 3, 4, 6, 7)],
                      "absent": truth["b_whiteout"]["absent"] + [P7_HIDDEN]}
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")


if __name__ == "__main__":
    main()
