"""Oracle for 23-huge-image (huge-image-B.pdf = make_pdfs.py B).

A 3-page Word-style parish booklet with a native text layer (Liberation Serif).
Page 2 carries one enormous embedded picture between its paragraphs: a
20000 x 20000 px 1-bit FlateDecode line drawing (survey plan of the churchyard,
a 2400 dpi plotter/scanner export, 400 Mpx) displayed 350 x 350 pt, with a
native caption below it. Nothing is wrong with the file: every viewer shows it.

Correct behaviour = success with a complete readable Czech PDF:
  * job finished ('done'), no exception (no 'unknown' DecompressionBombError,
    no job left 'running' after the translation credits were spent),
  * all 14 source items (3 headings, 10 paragraphs, the caption) translated
    (pseudo mock: "CZ:" prefix, "š" appended to words; stripped before matching),
    in source page order,
  * the survey plan reproduced exactly once, intact (one roughly square image
    >= 150 pt wide, not strips), on the same output page as the yew text, and
    rendering correctly in PDFium (Edge/Chrome, the default Windows viewers):
    some ink on a mostly white sheet, no black band; output picture <= 100 Mpx
    (PDFium blacks out the bottom of a 400 Mpx 24-bit picture, MuPDF/SumatraPDF
    refuses it as "Overly large image"),
  * output PDF of sensible size for a 3-page booklet (<= 60 MB) and the run
    reasonably fast (<= 240 s on the harness box).
Run: toolsvenv/bin/python check.py report.json
"""
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
fail = []

if not report.get("success"):
    exc = report.get("exception") or {}
    print(f"FAIL: app did not succeed on a valid digital PDF with one huge picture: {exc.get('type')} "
          f"code={exc.get('code')} detail={str(exc.get('detail'))[:300]} job_status={report.get('job_status')}")
    sys.exit(1)

import pymupdf

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but output PDF missing:", out)
    sys.exit(1)
status = (report.get("job_status") or {}).get("status")
if status != "done":
    fail.append(f"job status is {status!r}, expected 'done'")

doc = pymupdf.open(out)
pages_text = []
for page in doc:
    t = re.sub(r"\xad\s*\n?|-\n", "", page.get_text()).replace("š", "").replace("\n", " ")
    pages_text.append(re.sub(r"\s+", " ", t).casefold())
text = " ".join(pages_text)

EXPECT = [
    ("p1 heading", ["short history of saint brannock"]),
    ("p1 para1", ["drovers", "heritage committee"]),
    ("p1 para2", ["warelwast", "vestry floor"]),
    ("p1 para3", ["wool merchants", "courtenay"]),
    ("p2 heading", ["churchyard and its yew"]),
    ("p2 para1", ["conservation foundation", "bell tower"]),
    ("p2 para2", ["storm of october 2023", "headstone"]),
    ("p2 caption", ["survey plan of the churchyard", "1:200"]),
    ("p2 para3", ["young farmers", "roof fund"]),
    ("p3 heading", ["visiting and bell ringing"]),
    ("p3 para1", ["michaelmas", "ringing chamber"]),
    ("p3 para2", ["thursday evenings", "chew stoke"]),
    ("p3 para3", ["wall safe", "diocesan giving"]),
]
missing = [name for name, words in EXPECT if not all(w in text for w in words)]
if missing:
    fail.append(f"source items missing from output: {missing}")
else:
    pos = [text.find(words[0]) for _, words in EXPECT]
    if pos != sorted(pos):
        fail.append("source items out of order in output")
if text.count("cz:") < 14:
    fail.append(f"only {text.count('cz:')} translated ('CZ:') entries in output, expected >= 14")

# Judge the picture the way the user sees it: PDFium is the engine of Microsoft
# Edge and Chrome, the default PDF viewers on Windows. A 400 Mpx 24-bit picture
# renders with a solid black band over its bottom tenth in PDFium, and MuPDF
# (SumatraPDF) refuses to decode it ("Overly large image"), so the output picture
# must also be of sensible pixel size (<= 100 Mpx; 350 pt at 600 dpi is ~8.5 Mpx).
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

pdf = pdfium.PdfDocument(out)
placements = []
for number in range(len(pdf)):
    page = pdf[number]
    page_h = page.get_size()[1]
    for obj in page.get_objects(filter=[pdfium_raw.FPDF_PAGEOBJ_IMAGE], max_depth=15):
        left, bottom, right, top = obj.get_bounds()
        meta = obj.get_metadata()
        placements.append((number, (left, page_h - top, right, page_h - bottom), meta.width, meta.height))
if len(placements) != 1:
    fail.append(f"expected the survey plan exactly once, found {len(placements)} image placements: "
                f"{[(n + 1, [round(c) for c in b], f'{pw}x{ph}px') for n, b, pw, ph in placements]}")
else:
    number, (x0, y0, x1, y1), pw, ph = placements[0]
    w, h = x1 - x0, y1 - y0
    if w < 150 or not .8 < w / max(h, 1) < 1.25:
        fail.append(f"survey plan not intact: displayed {w:.0f} x {h:.0f} pt (source 350 x 350 pt, square)")
    if "young farmers" not in pages_text[number] and "lych gate" not in pages_text[number]:
        fail.append(f"survey plan on output page {number + 1}, away from the churchyard text")
    if pw * ph > 100_000_000:
        fail.append(f"output picture is {pw}x{ph} px ({pw * ph / 1e6:.0f} Mpx) for {w:.0f} x {h:.0f} pt: "
                    f"PDF viewers fail on it (expected <= 100 Mpx)")
    # Ink check on the PDFium-rendered region, per horizontal fifth: a line
    # drawing, neither blank nor covered by a black band.
    page = pdf[number]
    scale = 1.5
    image = page.render(scale=scale).to_pil().convert("L")
    region = image.crop((round(x0 * scale), round(y0 * scale), round(x1 * scale), round(y1 * scale)))
    def dark_share(im):
        hist = im.histogram()
        return sum(hist[:128]) / max(1, im.width * im.height)
    dark = dark_share(region)
    bands = [dark_share(region.crop((0, k * region.height // 5, region.width, (k + 1) * region.height // 5)))
             for k in range(5)]
    if not .002 < dark < .3 or max(bands) > .5:
        fail.append(f"survey plan renders wrongly in PDFium (Edge): {dark:.1%} dark overall, per fifth "
                    f"{[f'{b:.0%}' for b in bands]} (expected thin lines on white, no black band)")

size = Path(out).stat().st_size
if size > 60_000_000:
    fail.append(f"output PDF is {size / 1e6:.0f} MB for a 3-page booklet (expected <= 60 MB)")
if (report.get("elapsed_s") or 0) > 240:
    fail.append(f"run took {report['elapsed_s']:.0f} s (expected <= 240 s)")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print(f"OK: {len(EXPECT)} items in order, survey plan once and intact, output {size / 1e6:.1f} MB")
