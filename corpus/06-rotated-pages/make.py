"""Generate rotated-pages.pdf: a digital book with mixed /Rotate and CTM-rotated content.

Usage: toolsvenv/bin/python make.py [variant]
"""
import io, json, sys
from pathlib import Path
from reportlab.pdfgen import canvas
from reportlab.lib.utils import simpleSplit, ImageReader
from PIL import Image, ImageDraw
import pikepdf

HERE = Path(__file__).parent
W, H = 432.0, 648.0  # 6x9in trade book
FONT, SIZE, LEAD = "Times-Roman", 11, 14.5

P = {
 1: ["Chapter One: The Harbour at Wexley",
     "The fishing boats of Wexley left the harbour before dawn, as they had done for three hundred years, and the town woke only when the gulls began to quarrel over the first catch of the morning.",
     "Margaret Ashdown kept the lighthouse ledger in a careful hand, recording every vessel that passed the breakwater and every storm that pressed against the old granite walls of the tower.",
     "Her father had kept the same ledger before her, and his father before him, so that the shelves of the lamp room held a quiet history of the coast written in faded brown ink."],
 2: ["Table of Tides, Autumn Season (landscape page)",
     "The landscape tables in this appendix were printed sideways so that the long columns of the tide almanac could fit across the width of a single page without crowding the figures.",
     "Readers should note that the spring tides of October were unusually high in the year of the great flood, when the water reached the steps of the Customs House on Quay Street."],
 3: ["The ledger page that was scanned upside down still reads correctly, because the printer corrected the orientation before binding the second edition of the almanac.",
     "Margaret noticed that the lamp oil deliveries had been recorded twice in March, and she spent an entire evening reconciling the accounts with the harbourmaster's receipts.",
     "By midnight the numbers agreed, and she closed the book with the satisfaction of a keeper who knows that every line of her record can be trusted by those who come after."],
 4: ["A second landscape page follows, turned the other way, which records the names of the pilots who guided merchant ships through the narrow channel past Gull Rock.",
     "Captain Elias Thornbury served as pilot for forty-one years and never lost a vessel, although he twice ran aground on the sandbar during the fog of the long winter."],
 5: ["Appendix Note on the Channel Survey (printed sideways without page rotation)",
     "The survey of the channel was completed in the spring by a team from the Admiralty, who measured the depth of the water at every hundred yards between the breakwater and the open sea.",
     "Their soundings showed that the channel had narrowed by almost a third since the previous survey, and they recommended that the harbour authority begin dredging before the autumn storms."],
 7: ["Figure 2 shows the lighthouse lamp mechanism as drawn by the engineer Josiah Penhallow, whose clockwork rotation device allowed a single keeper to maintain the light through the night.",
     "The brass gears were cleaned every Sunday, and Margaret wrote the date of each cleaning in the margin of the ledger beside the weather report for that day."],
 8: ["Chapter Two: The Storm of the Century",
     "The storm arrived on the last night of October with a wind so strong that the windows of the lamp room rattled in their frames and the whole tower seemed to hum with the pressure of the air.",
     "Margaret kept the light burning until morning, and when the sky cleared she counted eleven fishing boats safely moored inside the harbour, every one of them accounted for in her ledger."],
}

SCAN = ["Scanned ledger page about the winter of the great frost, when ice formed in the harbour for the first time in living memory.",
        "The fishermen walked across the frozen water to the breakwater and lit fires on the ice to warm their hands."]

def paragraphs(c, paras, x, y, width, heading_first=True):
    """Draw paragraphs top-down starting at baseline y in the current user space."""
    for n, p in enumerate(paras):
        if n == 0 and heading_first and (p.startswith("Chapter") or "(" in p):
            c.setFont("Times-Bold", 14)
            for line in simpleSplit(p, "Times-Bold", 14, width):
                c.drawString(x, y, line); y -= 20
            y -= 6
            continue
        c.setFont(FONT, SIZE)
        lines = simpleSplit(p, FONT, SIZE, width - 14)
        for k, line in enumerate(lines):
            c.drawString(x + (14 if k == 0 else 0), y, line); y -= LEAD
        y -= 4
    return y

def folio(c, n, w):
    c.setFont(FONT, 9); c.drawCentredString(w / 2, 30, str(n))

def scan_image(paras, size=(int(W * 200 / 72), int(H * 200 / 72))):
    from PIL import ImageFont
    img = Image.new("L", size, 245)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Times New Roman.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    y = 160
    for p in paras:
        for line in simpleSplit(p, FONT, SIZE, W - 2 * 54):
            d.text((150, y), line, fill=20, font=font); y += 40
        y += 20
    return img

def figure_image():
    img = Image.new("RGB", (600, 400), (230, 240, 250))
    d = ImageDraw.Draw(img)
    d.rectangle([250, 40, 350, 360], fill=(180, 60, 40))   # tower
    d.polygon([(230, 40), (370, 40), (300, 5)], fill=(40, 40, 40))
    for k in range(6):
        d.ellipse([60 + 80 * k, 300, 120 + 80 * k, 360], outline=(20, 90, 40), width=6)  # gears
    d.line([(0, 380), (600, 380)], fill=(0, 0, 120), width=8)
    return img

def build(variant: str, out: Path):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle("The Keeper's Ledger"); c.setAuthor("A. Writer"); c.setCreator("Microsoft Word")
    rotate = {}
    M = 54
    # p1 upright
    paragraphs(c, P[1], M, H - 90, W - 2 * M); folio(c, 1, W); c.showPage()
    # p2: /Rotate 90 (clockwise on display); content drawn CCW so it reads upright landscape.
    c.saveState(); c.transform(0, 1, -1, 0, W, 0)   # user (u,v) -> (W - v, u); landscape space H x W
    paragraphs(c, P[2], M, W - 70, H - 2 * M)
    c.restoreState(); rotate[2] = 90; c.showPage()
    # p3: /Rotate 180 with content upside-down in user space
    c.saveState(); c.transform(-1, 0, 0, -1, W, H)
    paragraphs(c, P[3], M, H - 90, W - 2 * M); folio(c, 3, W)
    c.restoreState(); rotate[3] = 180; c.showPage()
    # p4: /Rotate 270 with content drawn CW
    c.saveState(); c.transform(0, -1, 1, 0, 0, H)
    paragraphs(c, P[4], M, W - 70, H - 2 * M)
    c.restoreState(); rotate[4] = 270; c.showPage()
    # p5: no /Rotate, landscape content rotated by CTM only (reader turns the book)
    if variant != "B":
      c.saveState(); c.transform(0, 1, -1, 0, W, 0)
      paragraphs(c, P[5], M, W - 70, H - 2 * M)
      c.restoreState(); folio(c, 5, W); c.showPage()
    # p6: scanned page stored sideways (scanner fed landscape), corrected with /Rotate 90
    scan = scan_image(SCAN)
    sideways = scan.rotate(90, expand=True)  # stored CCW; /Rotate 90 turns it back upright
    c.setPageSize((H, W))  # scanner wrote a landscape MediaBox
    c.drawImage(ImageReader(sideways), 0, 0, H, W)
    if variant == "C":
        # Scanner OCR software adds an invisible text layer, drawn upright for the reader.
        c.saveState(); c.transform(0, 1, -1, 0, H, 0)
        t = c.beginText(); t.setTextRenderMode(3); t.setFont(FONT, 10.8)
        y = W * 0 + H - 57.6 - 10
        for p in SCAN:
            for line in simpleSplit(p, FONT, SIZE, W - 2 * 54):
                t.setTextOrigin(54, y); t.textOut(line); y -= 14.4
            y -= 7.2
        c.drawText(t); c.restoreState()
    rotate[6] = 90; c.showPage(); c.setPageSize((W, H))
    # p7: /Rotate 90 page with text AND an illustration, content compensated
    c.saveState(); c.transform(0, 1, -1, 0, W, 0)
    c.drawImage(ImageReader(figure_image()), M, W - 70 - 250, 300, 200)
    c.setFont("Times-Italic", 10); c.drawString(M, W - 70 - 265, "Figure 2. The lamp mechanism of the Wexley light.")
    paragraphs(c, P[7], M + 320, W - 80, H - 2 * M - 320, heading_first=False)
    c.restoreState(); rotate[7] = 90; c.showPage()
    # p8 upright
    paragraphs(c, P[8], M, H - 90, W - 2 * M); folio(c, 8, W); c.showPage()
    c.save()
    pdf = pikepdf.open(io.BytesIO(buf.getvalue()))
    for n, r in rotate.items():
        pdf.pages[n - 1 - (variant == "B" and n > 5)].obj["/Rotate"] = r
    if variant == "landscape_mediabox":
        pass
    pdf.save(out)

if __name__ == "__main__":
    variant = sys.argv[1] if len(sys.argv) > 1 else "A"
    out = HERE / ("rotated-pages.pdf" if variant == "A" else f"rotated-pages-{variant}.pdf")
    build(variant, out)
    (HERE / "expected.json").write_text(json.dumps({str(k): v for k, v in P.items()}, indent=1))
    print(out)
