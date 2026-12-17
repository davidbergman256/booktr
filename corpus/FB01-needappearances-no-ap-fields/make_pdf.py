"""Generate the FB01 needappearances-no-ap-fields corpus PDFs.

A digital English "guided reading journal" (Word-style text layer) whose answer
boxes are AcroForm text fields filled in a browser / macOS Preview: every
filled field carries its value only in /V (and, for the XFA variant, in the XFA
datasets), the AcroForm sets /NeedAppearances true and NO widget has an /AP
stream. A viewer prints the answers only because it regenerates appearances.

Variants (all 5 pages, Letter):
  a  journal-needapp.pdf     terminal fields, /DA "/Helv 0 Tf 0 g", /DR has /Helv
  b  journal-needapp-kids.pdf  hierarchical fields: /V and /DA only on the parent
                              field, widgets are kids; AcroForm /DA only; /DR has
                              no font at all (viewer must substitute); values as
                              UTF-16BE with curly quotes, em dashes, a Czech name
                              and a Greek word; one combo box + one /RV rich text.
  c  journal-needapp-xfa.pdf  terminal fields like (a), answers of (b) as UTF-16BE
                              /V, AcroForm /DA names /Helv but there is no /DR, and the
                              AcroForm also has a static XFA packet whose datasets
                              hold all answers; three widget /V entries are empty
                              (value only in the XFA datasets, as written by XFA
                              data-merge tools such as iText fillXfaForm). PRIMARY.
Usage: python make_pdf.py OUTDIR
"""
import io
from xml.sax.saxutils import escape
import sys
from pathlib import Path

import pikepdf
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

W, H = letter
LM, RM = 72, W - 72

BODY = {
    1: ["The Lighthouse Garden", "A Guided Reading Journal",
        "Companion workbook for book circles and quiet evenings at home"],
    2: ["Chapter One: The Keeper's Daughter",
        "The novel opens in a narrow stone cottage where Agnes Morrow tends a garden of salt-tolerant herbs "
        "beneath the lighthouse her father keeps. Every morning she climbs the iron stair with his breakfast "
        "and counts the ships that slip past the headland before the fog rolls in.",
        "Readers often notice how the author lets the weather carry the feeling of each scene, so that a "
        "calm sea mirrors a quiet household and a gale arrives just as old quarrels return."],
    3: ["Chapter Two: Letters from the Mainland",
        "When the supply boat brings a bundle of letters addressed to a mother who left long ago, Agnes "
        "must decide whether to open them or burn them in the stove. The chapter moves slowly, and the "
        "reader waits with her through a whole evening of hesitation.",
        "Think about the small objects the author describes in this chapter: the chipped enamel kettle, "
        "the brass key on its faded ribbon, and the seed packets tucked between the pages of an almanac."],
    4: ["Chapter Three: The Winter Storm",
        "The great storm of the third chapter tears the glass from the lantern room and forces father and "
        "daughter to work together through the night. By dawn the garden is buried under shingle and "
        "kelp, yet the light never went dark.",
        "Many book circles find that this is the moment when the novel turns from grief toward hope."],
    5: ["Closing Reflections",
        "Use the space below to gather your final thoughts about the novel before your circle meets. "
        "There are no wrong answers; the journal is meant to help you remember what moved you."],
}

# (page, field name, question printed natively, answer typed into the field)
FIELDS = [
    (1, "reader_name", "Prepared for:",
     "Margaret Ellison Holloway, Thursday book circle at Saint Brigid library"),
    (2, "q1_answer", "1. What does the garden mean to Agnes at the start of the story?",
     "The garden is the only place Agnes feels in charge of her own life. She talks to the rosemary and "
     "the sea kale the way other girls talk to a sister, and I think the tidy rows are her answer to the "
     "chaos her mother left behind."),
    (2, "q2_answer", "2. Which description of the weather stayed with you most?",
     "The copper colored fog that creeps up the cliff path in the evening. My grandmother used to call "
     "that kind of fog a widow's shawl, and reading it brought her voice back to me."),
    (3, "q3_answer", "3. Would you have opened the letters? Why or why not?",
     "Yes, but only after supper with the curtains drawn. I would read them aloud to the cat first so "
     "the words would not feel quite so heavy, and I would keep the envelopes in the bread tin."),
    (3, "q4_answer", "4. Which small object would you keep, and why?",
     "The brass key on the faded ribbon. It reminds me of the pantry key my father wore on his watch "
     "chain, which nobody ever saw him use."),
    (4, "q5_answer", "5. How did the storm change the relationship between Agnes and her father?",
     "They finally stop pretending. Hauling the tarpaulin over the broken lantern glass, they shout "
     "at each other and then laugh, and afterwards he tells her about the quarrel at the harbour pub "
     "that drove her mother away."),
    (5, "final_notes", "My notes for the book circle:",
     "I want to ask the circle whether Agnes forgives her mother or simply stops waiting for her. "
     "I also want to bring the pressed sea lavender from my own garden and read the passage about the "
     "almanac seeds, because the ending made me plant marigolds along the fence again this spring."),
]

# Variant b swaps some answers for mixed-script / typographic text.
FIELDS_B = dict((f[1], f[3]) for f in FIELDS)
FIELDS_B["reader_name"] = "Margaret Ellison Holloway \u2014 Thursday book circle, Saint Brigid library"
FIELDS_B["q2_answer"] = ("The copper\u2011coloured fog that creeps up the cliff path. My grandmother called it "
                         "\u201ca widow\u2019s shawl\u201d \u2014 and our Czech neighbour, pan Dvo\u0159\u00e1k, "
                         "had a word for it too, \u201cmlha\u201d.")
FIELDS_B["q4_answer"] = ("The brass key on the faded ribbon. My father wore a pantry key on his watch chain; "
                         "he called it his \u1f00\u03b3\u03ac\u03c0\u03b7 key, Greek for love, and nobody saw him use it.")
XFA_ONLY = {"q1_answer", "q3_answer", "final_notes"}   # variant c: /V empty, value only in datasets


def wrap(c, text, font, size, width):
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if c.stringWidth(trial, font, size) > width and line:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def base_pdf():
    """Native text layer + printed answer boxes; returns (bytes, {name: (page, rect)})."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    c.setTitle("The Lighthouse Garden - Guided Reading Journal")
    c.setAuthor("Harbour Light Book Circles")
    c.setCreator("Microsoft Word for Microsoft 365")
    rects = {}
    for page in range(1, 6):
        y = H - 90
        paras = BODY[page]
        if page == 1:
            c.setFont("Times-Bold", 30)
            c.drawCentredString(W / 2, H - 230, paras[0])
            c.setFont("Times-Italic", 18)
            c.drawCentredString(W / 2, H - 265, paras[1])
            c.setFont("Times-Roman", 12)
            c.drawCentredString(W / 2, H - 300, paras[2])
            y = H - 420
        else:
            c.setFont("Times-Bold", 18)
            c.drawString(LM, y, paras[0])
            y -= 34
            for para in paras[1:]:
                for line in wrap(c, para, "Times-Roman", 12, RM - LM):
                    c.setFont("Times-Roman", 12)
                    c.drawString(LM, y, line)
                    y -= 16
                y -= 10
            y -= 10
        for fpage, name, question, answer in FIELDS:
            if fpage != page:
                continue
            c.setFont("Times-Bold", 12)
            if page == 1:
                c.drawCentredString(W / 2, y, question)
                y -= 12
                box = (LM + 40, y - 24, RM - 40, y)
            else:
                c.drawString(LM, y, question)
                y -= 8
                lines = 6 if name == "final_notes" else 4
                box = (LM, y - 16 * lines - 8, RM, y)
            c.setStrokeColorRGB(.55, .6, .7)
            c.setLineWidth(.6)
            c.rect(box[0], box[1], box[2] - box[0], box[3] - box[1])
            rects[name] = (page, box)
            y = box[1] - 28
        c.setFont("Times-Roman", 9)
        c.drawCentredString(W / 2, 40, str(page))
        c.showPage()
    c.save()
    return buf.getvalue(), rects


def text_string(value, utf16):
    if utf16:
        return pikepdf.String(b"\xfe\xff" + value.encode("utf-16-be"))
    return pikepdf.String(value)


def build(path, variant):
    data, rects = base_pdf()
    pdf = pikepdf.open(io.BytesIO(data))
    helv = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1,
                                                BaseFont=pikepdf.Name.Helvetica,
                                                Encoding=pikepdf.Name.WinAnsiEncoding))
    fields = pikepdf.Array()
    values = FIELDS_B if variant in "bc" else {f[1]: f[3] for f in FIELDS}
    for fpage, name, _q, _a in FIELDS:
        page = pdf.pages[fpage - 1]
        x0, y0, x1, y1 = rects[name][1]
        value = values[name]
        multiline = name != "reader_name"
        widget = pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget,
                                    Rect=[x0 + 1, y0 + 1, x1 - 1, y1 - 1], F=4, P=page.obj,
                                    MK=pikepdf.Dictionary())
        if variant == "b":
            parent = pdf.make_indirect(pikepdf.Dictionary(FT=pikepdf.Name.Tx, T=pikepdf.String(name),
                                                          V=text_string(value, True),
                                                          Ff=4096 if multiline else 0))
            if name == "q5_answer":
                parent.FT = pikepdf.Name.Ch
                parent.Ff = 1 << 17 | 1 << 18  # combo + edit
                parent.Opt = pikepdf.Array([pikepdf.String("(choose one)")])
            if name == "final_notes":
                parent.RV = pikepdf.String('<?xml version="1.0"?><body xmlns="http://www.w3.org/1999/xhtml" '
                                           'xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/" '
                                           'xfa:APIVersion="Acroform:2.7.0.0" xfa:spec="2.1"><p>'
                                           + value + "</p></body>")
            widget.Parent = parent
            widget = pdf.make_indirect(widget)
            parent.Kids = pikepdf.Array([widget])
            fields.append(parent)
        else:
            widget.FT = pikepdf.Name.Tx
            widget.T = pikepdf.String(name)
            widget.DA = pikepdf.String("/Helv 0 Tf 0 g")
            widget.Ff = 4096 if multiline else 0
            if variant == "c" and name in XFA_ONLY:
                widget.V = pikepdf.String("")
            else:
                widget.V = text_string(value, variant == "c")
            widget = pdf.make_indirect(widget)
            fields.append(widget)
        if "/Annots" not in page.obj:
            page.obj.Annots = pdf.make_indirect(pikepdf.Array())
        page.obj.Annots.append(widget)
    acro = pikepdf.Dictionary(Fields=fields, NeedAppearances=True, DA=pikepdf.String("/Helv 0 Tf 0 g"))
    if variant == "a":
        acro.DR = pikepdf.Dictionary(Font=pikepdf.Dictionary(Helv=helv))
    if variant == "c":
        data_xml = "".join(f"<{name}>{escape(values[name])}</{name}>" for _p, name, _q, _a in FIELDS)
        fields_xml = "".join(f'<field name="{name}"><ui><textEdit multiLine="1"/></ui></field>'
                             for _p, name, _q, _a in FIELDS)
        xdp = ('<?xml version="1.0" encoding="UTF-8"?><xdp:xdp xmlns:xdp="http://ns.adobe.com/xdp/">'
               '<template xmlns="http://www.xfa.org/schema/xfa-template/3.3/"><subform name="journal" '
               f'layout="position">{fields_xml}</subform></template>'
               '<xfa:datasets xmlns:xfa="http://www.xfa.org/schema/xfa-data/1.0/"><xfa:data>'
               f'<journal>{data_xml}</journal></xfa:data></xfa:datasets></xdp:xdp>')
        acro.XFA = pdf.make_stream(xdp.encode("utf-8"))
    pdf.Root.AcroForm = pdf.make_indirect(acro)
    pdf.save(path)


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    for name, variant in (("journal-needapp.pdf", "a"), ("journal-needapp-kids.pdf", "b"),
                          ("journal-needapp-xfa.pdf", "c")):
        build(str(out / name), variant)
        print("wrote", out / name)
