"""Generator for 41-outline-chaos (run with the tools venv).

A Word-style "Administrator Reference and FAQ" for a home router (A4, Carlito
11 pt body, 16/14 pt numbered headings, a heading above nearly every
paragraph; the FAQ chapter uses long questions as Heading 2 with one-line
answers, several of which start with a number).  Post-processing with pikepdf
adds what a chaotic export / bookmark-plugin leaves behind:

  * an /Outlines tree with 500 nested bookmarks (depth up to 9), many with
    broken destinations (dangling object refs, missing named dests, integer
    page numbers past the end, null/short dest arrays, URI actions), and a
    cycle (a deep item's /Next points back to the first top-level item and
    another item's /First points to its own ancestor; /Count lies);
  * link annotations on the Contents page: some valid (/XYZ null null null),
    some broken (missing named dest, dangling ref, GoTo action whose /Next
    chain is cyclic, Dest arrays that are too short).

Writes outline-chaos.pdf (main) and truth.json; with --variant b it writes
var_b.pdf (same content, outline-only chaos, no TOC links); --variant c writes
var_c.pdf (like b, but no FAQ answer starts with a number).
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import pikepdf
import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

HERE = Path(__file__).resolve().parent
F = "/usr/share/fonts/truetype/crosextra/"
pdfmetrics.registerFont(TTFont("Carlito", F + "Carlito-Regular.ttf"))
pdfmetrics.registerFont(TTFont("Carlito-Bold", F + "Carlito-Bold.ttf"))

BODY = ParagraphStyle("body", fontName="Carlito", fontSize=11, leading=13.4, spaceAfter=6)
H1 = ParagraphStyle("h1", fontName="Carlito-Bold", fontSize=16, leading=19.5, spaceBefore=12, spaceAfter=6)
H2 = ParagraphStyle("h2", fontName="Carlito-Bold", fontSize=14, leading=17, spaceBefore=8, spaceAfter=4)
TITLE = ParagraphStyle("t", fontName="Carlito-Bold", fontSize=26, leading=32, alignment=1)
SUB = ParagraphStyle("s", fontName="Carlito", fontSize=15, leading=19, alignment=1)
TOC = ParagraphStyle("toc", fontName="Carlito", fontSize=11, leading=16)

rng = random.Random(41)
FEATURES = ["guest network", "parental controls", "port forwarding", "firmware updates", "the mesh satellite",
            "the USB storage share", "quality of service", "the VPN server", "dynamic DNS", "the firewall log",
            "WPS pairing", "the 5 GHz radio", "IPv6 prefix delegation", "the status light", "remote management",
            "the time schedule", "MAC address filtering", "the DHCP lease table", "the admin password",
            "the backup file", "band steering", "the LAN ports", "the WAN connection", "smart home devices"]
ACTIONS = ["open the web interface and sign in with the administrator account",
           "select Advanced in the left menu and then choose the matching settings page",
           "write down the current values before you change anything",
           "press Save and wait until the status light stops blinking",
           "restart the router only when the interface asks you to do so",
           "check that every computer in the house can still reach the internet",
           "use a cable connection while you make the change, because wireless clients may drop",
           "keep the printed label from the bottom of the router close at hand"]
NOTES = ["Most households never need to touch this setting.",
         "The change takes effect for new connections only.",
         "Older phones and printers sometimes need to be reconnected afterwards.",
         "If you are unsure, leave the factory default in place.",
         "Your internet provider may also offer help with this step.",
         "The router remembers this choice after a power cut."]


def para_for(feature: str, n: int) -> str:
    a, b = rng.sample(ACTIONS, 2)
    note = NOTES[n % len(NOTES)]
    return (f"To adjust {feature}, {a}. After that, {b}. {note} "
            f"This is step {n} of the reference and it applies to all hardware revisions.")


FAQ = [
    ("How long does the router keep the history of devices that connected to the guest network while I was away on holiday?",
     "24 hours, after which the list is cleared automatically."),
    ("What happens when somebody types the wrong administrator password several times in a row on the sign-in page?",
     "3 failed attempts lock the sign-in page for fifteen minutes."),
    ("Which wireless band should I choose for an old laptop that keeps losing the connection in the back bedroom?",
     "2.4 GHz reaches further through walls, so try that band first."),
    ("How many devices can be connected to the router at the same time before it becomes noticeably slower for everybody?",
     "64 devices are supported, but streaming slows down well before that."),
    ("Can I see how much data each of the children used last month without installing any extra software on their tablets?",
     "Yes, the Usage page shows thirty days of data for every device."),
    ("What does it mean when the status light on the front of the router slowly pulses orange instead of shining white?",
     "The router has lost the internet connection and keeps trying to reconnect."),
    ("Why does my smart television stop finding the router every time the power comes back after a short outage?",
     "10 minutes is how long the router needs to start all radios; wait and try again."),
    ("Is it safe to leave remote management switched on if I want my son to help me with the settings from his own home?",
     "Only with a long password, and switch it off again when he is done."),
    ("How often does the router look for new firmware and does it install the updates without asking me first?",
     "7 days pass between checks, and updates install at night only if you allowed it."),
    ("What should I do if the printed label on the bottom of the router has worn off and I cannot read the wireless key?",
     "Sign in with a cable and read the key on the Wireless page."),
    ("Where can I find the address of the router if my computer does not open the sign-in page automatically?",
     "192.168.1.1 is the default address printed in the quick start leaflet."),
    ("Will the guest network still work if I switch off the main wireless network for the night?",
     "No, both networks share the same radios and switch off together."),
]

CHAPTERS = [
    ("Getting started", 9),
    ("Wireless settings", 12),
    ("Security and access", 12),
    ("Sharing and storage", 9),
]


def build(path: Path):
    units = []  # (kind, text)
    story = [Spacer(1, 70 * mm), Paragraph("Harbor Point HP-450 Wireless Router", TITLE), Spacer(1, 8 * mm),
             Paragraph("Administrator Reference and Frequently Asked Questions", SUB), PageBreak()]
    units += [("title", "Harbor Point HP-450 Wireless Router"),
              ("title", "Administrator Reference and Frequently Asked Questions")]
    toc_lines = [f"{n} {name.capitalize()}" for n, (name, _) in enumerate(CHAPTERS, 1)]
    toc_lines.append(f"{len(CHAPTERS) + 1} Frequently asked questions")
    story.append(Paragraph("Contents", H1))
    units.append(("toc", "Contents"))
    for line in toc_lines:
        story.append(Paragraph(line, TOC))
        units.append(("toc", line))
    story.append(PageBreak())
    feats = FEATURES[:]
    step = 1
    for c, (name, count) in enumerate(CHAPTERS, 1):
        h = f"{c} {name.capitalize()}"
        story.append(Paragraph(h, H1)); units.append(("h1", h))
        for s in range(1, count + 1):
            feature = feats[(step - 1) % len(feats)]
            # Every paragraph gets its own numbered Heading 2; one in three is
            # long enough to wrap onto a second line.
            if s % 3 == 0:
                h2 = f"{c}.{s} Changing {feature} safely when other people in the household are online"
            else:
                h2 = f"{c}.{s} {feature[0].upper() + feature[1:]}"
            story.append(Paragraph(h2, H2)); units.append(("h2", h2))
            p = para_for(feature, step)
            story.append(Paragraph(p, BODY)); units.append(("body", p))
            step += 1
        story.append(PageBreak())
    hf = f"{len(CHAPTERS) + 1} Frequently asked questions"
    story.append(Paragraph(hf, H1)); units.append(("h1", hf))
    for q, a in FAQ:
        if VARIANT == "c" and a[:1].isdigit():
            a = "About " + a
        story.append(Paragraph(q, H2)); units.append(("h2", q))
        story.append(Paragraph(a, BODY)); units.append(("body", a))
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=25 * mm, rightMargin=25 * mm,
                            topMargin=25 * mm, bottomMargin=25 * mm,
                            title="HP-450 Administrator Reference", author="Harbor Point Networks",
                            creator="Microsoft® Word for Microsoft 365", producer="Microsoft® Word for Microsoft 365")
    doc.build(story)
    return units, toc_lines


def chaos(path: Path, out: Path, toc_lines, toc_links: bool):
    rng2 = random.Random(4141)
    with pikepdf.open(path) as pdf:
        pages = pdf.pages
        npages = len(pages)
        # --- 500 nested bookmarks -------------------------------------------
        root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Outlines))
        dangling = pikepdf.Array([pikepdf.Integer(0)])  # placeholder, replaced below
        items = []

        def dest_for(i):
            kind = i % 9
            page = pages[rng2.randrange(npages)].obj
            if kind == 0:
                return {"Dest": pikepdf.Array([page, pikepdf.Name.XYZ, None, None, None])}
            if kind == 1:
                return {"Dest": pikepdf.Array([page, pikepdf.Name.Fit])}
            if kind == 2:
                return {"Dest": pikepdf.String(f"_Toc{180000 + i}")}  # named dest that does not exist
            if kind == 3:
                return {"Dest": pikepdf.Array([pikepdf.Integer(npages + 40 + i)])}  # page index past the end
            if kind == 4:
                return {"Dest": pikepdf.Array([])}  # empty
            if kind == 5:
                return {"A": pikepdf.Dictionary(S=pikepdf.Name.GoTo, D=pikepdf.Name(f"/_Ref{i}"))}
            if kind == 6:
                return {"A": pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String("file:///C:/Users/Public/HP450.docx"))}
            if kind == 7:
                return {"Dest": pikepdf.Array([page, pikepdf.Name.XYZ])}  # too short
            return {"Dest": None}

        def add(parent, depth, budget):
            made = []
            n_children = rng2.randint(1, 6) if depth < 9 else 0
            prev = None
            for k in range(n_children):
                if len(items) >= 500:
                    break
                i = len(items)
                d = pikepdf.Dictionary(Title=pikepdf.String(f"{'.'.join(str(rng2.randint(1, 12)) for _ in range(depth + 1))} Section entry {i}"),
                                       Parent=parent, Count=pikepdf.Integer(rng2.choice([0, 3, -7, 999])))
                for key, value in dest_for(i).items():
                    d[pikepdf.Name("/" + key)] = value if value is not None else pikepdf.Array()
                d = pdf.make_indirect(d)
                items.append(d)
                if prev is not None:
                    prev.Next = d
                    d.Prev = prev
                prev = d
                made.append(d)
            for d in made:
                if len(items) < 500:
                    kids = add(d, depth + 1, budget)
                    if kids:
                        d.First, d.Last = kids[0], kids[-1]
            return made

        top = []
        while len(items) < 500:
            chunk = add(root, 0, 500)
            if top and chunk:
                top[-1].Next = chunk[0]
                chunk[0].Prev = top[-1]
            top += chunk
        root.First, root.Last, root.Count = top[0], top[-1], pikepdf.Integer(500)
        deepest = max(items, key=lambda it: len(str(it.Title)))
        # cycles: a leaf's /Next loops to the first top-level bookmark, and a
        # nested item's /First points back to its own grandparent.
        leaf = next(it for it in reversed(items) if "/First" not in it and "/Next" not in it)
        leaf.Next = top[0]
        nested = next(it for it in items[50:] if "/Parent" in it and "/Parent" in it.Parent and it.Parent.Parent != root)
        nested.First = nested.Parent.Parent
        nested.Last = nested.Parent
        pdf.Root.Outlines = root
        pdf.Root.PageMode = pikepdf.Name.UseOutlines
        # a Dests dictionary that names nothing useful
        pdf.Root.Names = pikepdf.Dictionary(Dests=pdf.make_indirect(pikepdf.Dictionary(
            Names=pikepdf.Array([pikepdf.String("_Toc1"), pikepdf.Array([pikepdf.Integer(99)])]))))
        pdf.save(out.with_suffix(".tmp.pdf"))
    if not toc_links:
        out.with_suffix(".tmp.pdf").replace(out)
        return len(items)
    # --- link annotations on the Contents page -------------------------------
    doc = pymupdf.open(out.with_suffix(".tmp.pdf"))
    boxes = []
    for line in toc_lines:
        hits = doc[1].search_for(line)
        boxes.append(list(hits[0]) if hits else None)
    h = doc[1].rect.height
    doc.close()
    with pikepdf.open(out.with_suffix(".tmp.pdf")) as pdf:
        page = pdf.pages[1]
        annots = pikepdf.Array()
        targets = [2, 3, 4, 5, 6]
        for n, box in enumerate(boxes):
            if not box:
                continue
            rect = pikepdf.Array([box[0], h - box[3], box[2] + 300, h - box[1]])
            link = pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link, Rect=rect,
                                      Border=pikepdf.Array([0, 0, 0]))
            if n == 0:
                link.Dest = pikepdf.Array([pdf.pages[targets[n]].obj, pikepdf.Name.XYZ, None, None, None])
            elif n == 1:
                link.Dest = pikepdf.String("_Toc180000999")  # missing named destination
            elif n == 2:
                action = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.GoTo, D=pikepdf.Array(
                    [pdf.pages[targets[n]].obj, pikepdf.Name.XYZ, 72, 700, 0])))
                second = pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.GoTo, D=pikepdf.String("_Toc2"), Next=action))
                action.Next = second  # cyclic action chain
                link.A = action
                link.Contents = pikepdf.String("Footnote 3")  # tooltip text left by a plugin
            elif n == 3:
                link.Dest = pikepdf.Array([pdf.pages[targets[n]].obj, pikepdf.Name.XYZ, None, None])
                link.Contents = pikepdf.String("Footnote 4")
            else:
                ghost = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Page))
                link.Dest = pikepdf.Array([ghost, pikepdf.Name.XYZ, 0, 800, None])  # page not in the tree
            annots.append(pdf.make_indirect(link))
        page.Annots = annots
        pdf.save(out)
    out.with_suffix(".tmp.pdf").unlink()
    return len(items)


VARIANT = sys.argv[sys.argv.index("--variant") + 1] if "--variant" in sys.argv else "a"


def main():
    variant = VARIANT
    name = {"a": "outline-chaos.pdf", "b": "var_b.pdf", "c": "var_c.pdf"}[variant]
    base = HERE / "runs" / "base.pdf"
    base.parent.mkdir(exist_ok=True)
    units, toc_lines = build(base)
    n = chaos(base, HERE / name, toc_lines, toc_links=(variant == "a"))
    if variant in ("a", "c"):
        (HERE / ("truth.json" if variant == "a" else "truth_c.json")).write_text(json.dumps({"units": units}, ensure_ascii=False, indent=1), "utf-8")
    print(name, "bookmarks:", n, "units:", len(units))


if __name__ == "__main__":
    main()
