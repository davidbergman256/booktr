"""Generate FB17 annot-reference-cycles variants.

A 4-page reviewed essay draft ("Reading the Tide Line", Letter, Liberation
Serif 11 pt) printed by reportlab, then marked up the way a buggy phone
annotation app / review tool saves comments: every annotation dictionary
lacks /Type /Annot, so pdfplumber's resolve_all follows /Parent too.

  var_a.pdf  "cycles": per page a sticky note (/Text) whose /Popup's /Parent
             points back at it, a reply whose /IRT points at the note while the
             note's /IRT points at the reply, a link whose /Dest is an outline
             item (outline /Parent,/First,/Next cycle), and a filled text-field
             widget whose /Parent field lists it in /Kids and whose field
             /Parent points back at the widget.
  var_b.pdf  "thread": page 1 also carries a 40-reply review thread: reply k
             has /IRT -> reply k-1 and /Popup -> the thread popup of reply k-1,
             whose /Parent -> reply k-1 (the app reuses the parent's popup);
             the last reply's own popup /Parent points back at it (cycle).
             Every reply reaches its predecessor by two routes, so a recursive
             resolver without memoisation does 2**k work before it ever
             meets the cycle.

Usage: python make_pdf.py  (writes var_a.pdf, var_b.pdf, truth.json)
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pikepdf
from pikepdf import Array, Dictionary, Name, String
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
FONTS = "/usr/share/fonts/truetype/liberation/"
pdfmetrics.registerFont(TTFont("Serif", FONTS + "LiberationSerif-Regular.ttf"))
pdfmetrics.registerFont(TTFont("SerifB", FONTS + "LiberationSerif-Bold.ttf"))

TITLE = "Reading the Tide Line"
SUBTITLE = "A field essay on what the sea leaves behind"
SECTIONS = [
    ("Morning on the Strand", [
        "Every morning the retreating tide writes a sentence along the beach, and every morning the sentence is different. "
        "Kelp, cuttlebone, a gull feather, a sandal without its partner: the line of debris marks the highest reach of the water "
        "and tells anyone who walks it what the night was like out at sea.",
        "I began keeping notes on the tide line during a long winter when there was little else to do. "
        "At first I wrote down only the oddities, the glass float from a distant harbour or the crab shell bigger than my hand, "
        "but soon I found that the ordinary things were the ones that taught me most about the coast.",
        "The strand below our village faces west, so the autumn gales pile everything against the dunes. "
        "In summer the line is thin and polite; in November it can be knee deep and smell of iodine and rot.",
    ]),
    ("What the Wrack Contains", [
        "Most of the wrack is seaweed torn from the rocks offshore. Oarweed and sugar kelp arrive in long ribbons, "
        "bladder wrack in tangled mats, and the fine red weeds in drifts that look like wet newspaper. "
        "Under each mat lives a crowd of sandhoppers that leap in every direction when the weed is lifted.",
        "Mixed into the weed are the remains of animals: mermaid's purses, the empty egg cases of skates and dogfish; "
        "razor shells; the chalky internal shells of cuttlefish; and now and then the delicate test of a sea urchin, "
        "bleached and perfect, as light as paper.",
        "Then there is everything people have lost or thrown away. Rope, netting and plastic crates come from the fishing boats. "
        "Bottle tops, cotton bud sticks and balloon ribbons come from all of us. Counting them became part of my walk, "
        "and the counts rose year after year.",
    ]),
    ("Birds of the Margin", [
        "The tide line is a larder, and the birds know it better than any beachcomber. Turnstones work through the weed in small "
        "busy parties, flipping stones and shells with their short bills. Pied wagtails run after the flies, and rock pipits "
        "pick at the sandhoppers with quiet persistence.",
        "In hard weather the gulls arrive in numbers, quarrelling over anything that might be eaten. "
        "Once, after a three day storm, I watched a raven walk the entire length of the strand, inspecting the line "
        "as carefully as a customs officer.",
        "Waders feed lower down, on the wet sand the water has just uncovered. Sanderlings chase each retreating wave "
        "and run back from the next one, so quickly that their legs blur.",
    ]),
    ("Keeping a Record", [
        "A notebook, a pencil and a regular route are all that is needed to keep a useful record. "
        "I walk the same half mile at the same state of tide, write down the date, the wind and the weather, "
        "and then list what I find in the order I find it.",
        "Over the years these simple lists have shown patterns no single walk could reveal: the week when the cuttlebones come in, "
        "the winter the lugworm casts vanished, the spring after a container ship lost its cargo of plastic toys.",
        "If you live near the sea, I would encourage you to start your own record. "
        "The tide will write its sentence whether or not anyone reads it, but it is a better sentence for having a reader.",
    ]),
]
NOTES = [  # sticky-note comments a reviewer left (not printed on the page)
    ("Editor", "Can we name the village here?"),
    ("Editor", "Check the spelling of oarweed."),
    ("Editor", "Lovely passage - keep it."),
    ("Editor", "Add a source for the plastic counts."),
]


def build_base() -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=72, rightMargin=72, topMargin=72, bottomMargin=72,
                            title=TITLE, author="Field Notes Press")
    body = ParagraphStyle("body", fontName="Serif", fontSize=11, leading=15, spaceAfter=9, firstLineIndent=0)
    head = ParagraphStyle("head", fontName="SerifB", fontSize=15, leading=19, spaceBefore=10, spaceAfter=10)
    title = ParagraphStyle("title", fontName="SerifB", fontSize=22, leading=27, spaceAfter=6)
    sub = ParagraphStyle("sub", fontName="Serif", fontSize=13, leading=17, spaceAfter=24)
    story = [Paragraph(TITLE, title), Paragraph(SUBTITLE, sub)]
    from reportlab.platypus import PageBreak
    for n, (heading, paras) in enumerate(SECTIONS):
        if n:
            story.append(PageBreak())
        story.append(Paragraph(heading, head))
        for p in paras:
            story.append(Paragraph(p, body))
        story.append(Spacer(1, 6))
    doc.build(story)
    return buf.getvalue()


def rect(x0, y0, x1, y1):
    return Array([x0, y0, x1, y1])


def add_outline(pdf):
    """Outline whose second item's /First points back to the root (cycle)."""
    root = pdf.make_indirect(Dictionary(Type=Name.Outlines))
    items = []
    for n, (heading, _p) in enumerate(SECTIONS):
        items.append(pdf.make_indirect(Dictionary(Title=String(heading), Parent=root,
                                                  Dest=Array([pdf.pages[n].obj, Name.Fit]))))
    for a, b in zip(items, items[1:]):
        a.Next = b
        b.Prev = a
    items[-1].Next = items[0]  # cyclic /Next
    items[1].First = root  # child points back at the tree root
    items[1].Last = root
    root.First = items[0]
    root.Last = items[-1]
    root.Count = len(items)
    pdf.Root.Outlines = root
    return items


def annotate_cycles(pdf, outline_items):
    fields = []
    for n, page in enumerate(pdf.pages):
        who, text = NOTES[n]
        note = pdf.make_indirect(Dictionary(Subtype=Name.Text, Rect=rect(40, 690, 60, 710), Contents=String(text),
                                            T=String(who), Name=Name.Comment, F=4, P=page.obj,
                                            C=Array([1, 0.9, 0.2])))
        popup = pdf.make_indirect(Dictionary(Subtype=Name.Popup, Rect=rect(420, 600, 600, 700), Open=False,
                                             Parent=note, F=28))
        note.Popup = popup
        reply = pdf.make_indirect(Dictionary(Subtype=Name.Text, Rect=rect(40, 690, 60, 710),
                                             Contents=String("Agreed, will fix."), T=String("Author"),
                                             IRT=note, RT=Name.R, F=4, Popup=popup, P=page.obj))
        note.IRT = reply  # mutual in-reply-to cycle
        link = pdf.make_indirect(Dictionary(Subtype=Name.Link, Rect=rect(72, 40, 300, 56), Border=Array([0, 0, 0]),
                                            Dest=Array([outline_items[(n + 1) % len(outline_items)]]),
                                            ))
        action = pdf.make_indirect(Dictionary(S=Name.GoTo, D=outline_items[n]))
        action.Next = action  # action chain loops on itself
        link.A = action
        field = pdf.make_indirect(Dictionary(FT=Name.Tx, T=String(f"reviewer{n + 1}"), V=String("OK"), Ff=0))
        widget = pdf.make_indirect(Dictionary(Subtype=Name.Widget, Rect=rect(480, 30, 540, 50), Parent=field,
                                              F=4, P=page.obj, DA=String("/Helv 9 Tf 0 g"),
                                              MK=Dictionary(BC=Array([0.6, 0.6, 0.6]))))
        field.Kids = Array([widget])
        field.Parent = widget  # field tree loops back through its own widget
        fields.append(field)
        page.obj.Annots = pdf.make_indirect(Array([note, popup, reply, link, widget]))
    pdf.Root.AcroForm = Dictionary(Fields=Array(fields), DA=String("/Helv 9 Tf 0 g"),
                                   DR=Dictionary(Font=Dictionary(Helv=pdf.make_indirect(Dictionary(
                                       Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica,
                                       Encoding=Name.WinAnsiEncoding)))))


def add_thread(pdf, replies=40):
    page = pdf.pages[0]
    first = pdf.make_indirect(Dictionary(Subtype=Name.Text, Rect=rect(560, 640, 580, 660), F=4, P=page.obj,
                                         Contents=String("Opening paragraph is too long?"), T=String("Editor"),
                                         Name=Name.Comment))
    first_popup = pdf.make_indirect(Dictionary(Subtype=Name.Popup, Rect=rect(420, 520, 600, 620), Parent=first, F=28))
    # The opening comment's /Popup entry was dropped by the app (only the
    # popup's /Parent links them), so no cycle is reachable from the oldest end.
    chain = [(first, first_popup)]
    others = list(page.obj.Annots)
    annots = [first, first_popup]
    for k in range(1, replies + 1):
        prev, prev_popup = chain[-1]
        reply = pdf.make_indirect(Dictionary(Subtype=Name.Text, Rect=rect(560, 640, 580, 660), F=4, P=page.obj,
                                             Contents=String(f"Reply {k}: {'yes' if k % 2 else 'no'}"),
                                             T=String("Author" if k % 2 else "Editor"), IRT=prev, RT=Name.R,
                                             Popup=prev_popup))
        own_popup = pdf.make_indirect(Dictionary(Subtype=Name.Popup, Rect=rect(420, 520, 600, 620),
                                                 Parent=prev, F=28))
        chain.append((reply, own_popup))
        annots += [reply, own_popup]
    last, last_popup = chain[-1]
    last_popup.Parent = last
    last.Popup = last_popup  # closes the cycle at the newest reply
    # newest reply first, as the app lists the thread; the per-page notes follow
    page.obj.Annots = pdf.make_indirect(Array(list(reversed(annots)) + others))


def main():
    base = build_base()
    truth = {"title": [TITLE, SUBTITLE]}
    units = []
    for heading, paras in SECTIONS:
        units.append(["h1", heading])
        units += [["body", p] for p in paras]
    truth["units"] = units
    (HERE / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False), "utf-8")
    for name, thread in (("var_a.pdf", False), ("var_b.pdf", True)):
        pdf = pikepdf.open(io.BytesIO(base))
        items = add_outline(pdf)
        annotate_cycles(pdf, items)
        if thread:
            add_thread(pdf)
        pdf.save(HERE / name)


if __name__ == "__main__":
    main()
