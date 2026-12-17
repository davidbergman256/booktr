"""Generate the annotation/form-text niche PDFs (synthetic, deterministic).

A small English memoir edited in Acrobat Reader: some meaningful prose exists
ONLY in annotations (FreeText "Add text" boxes, a text Stamp, a sticky note)
and in filled AcroForm text fields (a chapter reflection worksheet). The
AcroForm carries an /XFA entry (LiveCycle static-form flag) as Adobe forms do.

Variants:
  a  mixed: native body text on every page + annotation/field-only paragraphs
  b  all-forms: a "fillable" book where every page's prose lives in widgets
     and FreeText annotations; page content holds only a thin page frame.
  c  as b without the page frame: the page content streams are empty.

Usage: python make_pdf.py OUT_DIR
"""
import sys
from pathlib import Path

import pikepdf
import pymupdf

SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
W, H = 612, 792

NATIVE = {
    "title": "The Lantern Keeper",
    "author": "Memories of a Coastal Childhood",
    "p2": [
        "Chapter One",
        "My grandfather kept the lighthouse on Gannet Point for thirty-one winters. "
        "Every evening he climbed the iron stairs with a can of paraffin and a rag, "
        "and every morning he wrote the weather into a ledger bound in sailcloth.",
        "The ledger is still in my kitchen drawer. Its pages smell of salt and smoke, "
        "and the handwriting grows smaller each year, as if he were saving paper for a "
        "storm that never quite arrived.",
    ],
    "p3": [
        "Our cottage had two rooms and a stove that ate driftwood faster than we could "
        "gather it. My mother baked bread on Thursdays, and the whole headland knew it "
        "by noon, because the gulls gathered on our roof like impatient customers.",
        "On Sundays we rowed across the bay to the chapel at Kilbrennan. My brother "
        "counted the oar strokes aloud, and my father pretended not to hear him.",
    ],
    "p4": ["Reflection Questions for Chapter One",
           "1. Which object from your childhood home would you keep, and why?",
           "2. Describe a sound you still remember from those years."],
    "p5": [
        "Chapter Two",
        "The winter of the great storm began with a red sky and a silence in the harbour. "
        "Fishermen pulled their boats high onto the shingle and tied them to the rocks "
        "with every rope they owned.",
    ],
}
# Prose that exists only outside the page content stream.
FREETEXT_SUBTITLE = "A family memoir by Eleanor Whitcombe"
FREETEXT_INSERT = ("Editor's addition: Grandfather Tobias never learned to swim, yet he "
                   "rescued four sailors from the schooner Wren in the autumn of nineteen "
                   "twenty-eight, wading out along the reef with a lantern tied to his wrist.")
FREETEXT_P5 = ("Mother sealed the windows with candle wax and sang hymns until the "
               "shutters stopped rattling. By morning the boathouse roof lay in the "
               "Hennessy orchard, half a mile inland.")
FIELD_ANSWER_1 = ("I would keep the brass barometer from the hallway. Grandmother Philippa "
                  "tapped it every morning before breakfast, and its needle decided whether "
                  "we went to school by boat or by the cliff path.")
FIELD_ANSWER_2 = ("The foghorn at Saltmarsh Light, two long notes every minute, which "
                  "sounded like a cow lowing somewhere beneath the sea.")
STICKY = "Check the date of the Wren rescue against the parish records."
STAMP = "REVIEW COPY"


def put_lines(page, rect, paras, size=12, gap=10):
    y = rect.y0
    for para in paras:
        r = pymupdf.Rect(rect.x0, y, rect.x1, rect.y1)
        rc = page.insert_textbox(r, para, fontsize=size, fontname="dserif",
                                 fontfile=SERIF, lineheight=1.35)
        used = r.height - rc if rc >= 0 else r.height
        y += used + gap
    return y


def freetext(page, rect, text, size=12):
    annot = page.add_freetext_annot(rect, text, fontsize=size, fontname="Helv",
                                    text_color=(0, 0, 0), fill_color=None, border_width=0)
    annot.set_info(title="Eleanor Whitcombe", content=text)
    annot.update(fontsize=size, text_color=(0, 0, 0))
    return annot


def field(page, name, rect, value, size=11):
    w = pymupdf.Widget()
    w.field_name = name
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_flags = pymupdf.PDF_TX_FIELD_IS_MULTILINE
    w.rect = rect
    w.text_font = "Helv"
    w.text_fontsize = size
    w.field_value = value
    w.border_color = (0.4, 0.4, 0.4)
    w.border_width = 0.5
    page.add_widget(w)


def stamp(page, rect, text):
    annot = page.add_stamp_annot(rect, stamp=0)
    annot.set_info(content=text, title="Reviewer")
    annot.update()


def variant_a(path):
    doc = pymupdf.open()
    # p1 title: native title, subtitle only as FreeText, stamp
    p = doc.new_page(width=W, height=H)
    p.insert_textbox(pymupdf.Rect(72, 250, 540, 300), NATIVE["title"], fontsize=28,
                     fontname="dserif", fontfile=SERIF, align=1)
    p.insert_textbox(pymupdf.Rect(72, 310, 540, 340), NATIVE["author"], fontsize=14,
                     fontname="dserif", fontfile=SERIF, align=1)
    freetext(p, pymupdf.Rect(150, 360, 462, 385), FREETEXT_SUBTITLE, size=13)
    stamp(p, pymupdf.Rect(400, 40, 560, 90), STAMP)
    # p2 chapter 1: native paragraphs, then a FreeText inserted paragraph
    p = doc.new_page(width=W, height=H)
    y = put_lines(p, pymupdf.Rect(72, 80, 540, 700), NATIVE["p2"])
    freetext(p, pymupdf.Rect(72, y + 6, 540, y + 80), FREETEXT_INSERT)
    p.add_text_annot(pymupdf.Point(548, y + 10), STICKY).set_info(title="Proofreader")
    # p3 native only
    p = doc.new_page(width=W, height=H)
    put_lines(p, pymupdf.Rect(72, 80, 540, 700), NATIVE["p3"])
    # p4 worksheet: native questions + filled multi-line fields
    p = doc.new_page(width=W, height=H)
    p.insert_textbox(pymupdf.Rect(72, 80, 540, 110), NATIVE["p4"][0], fontsize=15,
                     fontname="dserif", fontfile=SERIF)
    p.insert_textbox(pymupdf.Rect(72, 130, 540, 160), NATIVE["p4"][1], fontsize=12,
                     fontname="dserif", fontfile=SERIF)
    field(p, "Reflection.Q1", pymupdf.Rect(72, 165, 540, 255), FIELD_ANSWER_1)
    p.insert_textbox(pymupdf.Rect(72, 280, 540, 310), NATIVE["p4"][2], fontsize=12,
                     fontname="dserif", fontfile=SERIF)
    field(p, "Reflection.Q2", pymupdf.Rect(72, 315, 540, 385), FIELD_ANSWER_2)
    # p5 chapter 2: native heading + para, FreeText continuation paragraph
    p = doc.new_page(width=W, height=H)
    y = put_lines(p, pymupdf.Rect(72, 80, 540, 700), NATIVE["p5"])
    freetext(p, pymupdf.Rect(72, y + 6, 540, y + 70), FREETEXT_P5)
    doc.subset_fonts()
    doc.save(path, garbage=3, deflate=True)
    doc.close()


def variant_b(path, frame=True):
    """Every prose paragraph is a widget value or FreeText; content = outlines."""
    doc = pymupdf.open()
    pages = [
        [("ft", NATIVE["title"], 26), ("ft", FREETEXT_SUBTITLE, 13)],
        [("ft", NATIVE["p2"][0], 18)] + [("fld", t, 11) for t in NATIVE["p2"][1:]] + [("fld", FREETEXT_INSERT, 11)],
        [("fld", t, 11) for t in NATIVE["p3"]],
        [("ft", NATIVE["p4"][1], 12), ("fld", FIELD_ANSWER_1, 11), ("ft", NATIVE["p4"][2], 12),
         ("fld", FIELD_ANSWER_2, 11)],
        [("ft", NATIVE["p5"][0], 18), ("fld", NATIVE["p5"][1], 11), ("fld", FREETEXT_P5, 11)],
    ]
    n = 0
    for spec in pages:
        p = doc.new_page(width=W, height=H)
        # LiveCycle static forms print a thin page frame in the content stream
        if frame:
            shape = p.new_shape()
            shape.draw_rect(pymupdf.Rect(54, 54, 558, 738))
            shape.finish(color=(0.6, 0.6, 0.6), width=0.6)
            shape.commit()
        y = 90
        for kind, text, size in spec:
            if kind == "ft":
                hgt = 40 if size > 14 else 26
                freetext(p, pymupdf.Rect(72, y, 540, y + hgt), text, size=size)
            else:
                hgt = 24 + 15 * (len(text) // 80 + 1)
                n += 1
                field(p, f"form1[0].Page{len(doc)}[0].Body{n}[0]", pymupdf.Rect(72, y, 540, y + hgt), text, size)
            y += hgt + 14
    doc.save(path, garbage=3, deflate=True)
    doc.close()


def add_xfa(path):
    """Flag the AcroForm as an XFA (LiveCycle static) form like Designer does."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        acro = pdf.Root.AcroForm
        xdp = (b'<?xml version="1.0" encoding="UTF-8"?>\n'
               b'<xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/"><template '
               b'xmlns="http://www.xfa.org/schema/xfa-template/3.3/"><subform name="form1" '
               b'layout="tb"><pageSet><pageArea name="Page1"/></pageSet></subform></template>'
               b'<xfa:datasets xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/"><xfa:data>'
               b'<form1/></xfa:data></xfa:datasets></xdp:xdp>')
        acro.XFA = pikepdf.Array([pikepdf.String("xdp"), pdf.make_stream(xdp)])
        acro.NeedAppearances = False
        pdf.Root.NeedsRendering = False
        pdf.docinfo["/Producer"] = "Adobe LiveCycle Designer ES 9.0"
        pdf.docinfo["/Title"] = "The Lantern Keeper"
        pdf.save(path)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    for name, fn in (("annot-form-mixed.pdf", variant_a), ("annot-form-allfields.pdf", variant_b),
                     ("annot-form-noframe.pdf", lambda path: variant_b(path, frame=False))):
        fn(str(out / name))
        add_xfa(str(out / name))
        print(out / name)
