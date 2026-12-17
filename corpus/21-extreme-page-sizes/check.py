"""Oracle for 21-extreme-page-sizes (extreme-sizes-D.pdf = make_pdfs.py D, 7 source pages).

A garden-club bulletin assembled from several sources, every page processable:
  p1 A4 Word page (title + 3 paragraphs)
  p2 business card, 3.5 x 2 in (252 x 144 pt), native 6.5-9 pt text (4 lines)
  p3 A4 Word page (heading + 3 paragraphs)
  p4 A0 poster (2384 x 3370 pt) scanned in colour at 120 dpi on a large-format scanner:
     image-only page (paper grain), needs OCR
  p5 200 x 14 in banner (14400 x 1008 pt, the PDF maximum width): native heading +
     one line, plus 48 small vector bunting pennants along the top edge (decoration)
  p6 A0 poster with native text (title 150 pt, prose 56 pt) and one vector flower group
  p7 A4 Word page (heading + 3 paragraphs)

Correct behaviour = success with a complete readable Czech PDF:
  * every source paragraph/line represented, in source page order (substring match on
    distinctive words; the pseudo mock appends "š" to words, stripped before matching),
  * the OCR page's text present (mock OCR string),
  * illustrations: the flower group once; the banner's bunting at most once as one intact
    picture (or dropped as decoration) -- NOT dozens of separate pennant pictures stacked
    down the page (garbage pages). Total image placements in the output <= 4, and no
    output page carries more than 2 image placements,
  * every OCR request image must be acceptable to the real OpenAI API, which the mock
    does not enforce: api.py sends job_dir/ocr-pages/<page>.png verbatim as a base64 data
    URL, and the API caps a request at 50 MB (base64) -- and vision models downscale to
    <= 2048 px anyway. We require each saved OCR image <= 20 MB. (If a fix downsizes at
    request time instead of when saving, keep the saved file in step or adapt this check.)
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
    print(f"FAIL: app did not succeed: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail'))[:300]}")
    sys.exit(1)

import pymupdf

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but output PDF missing:", out)
    sys.exit(1)
doc = pymupdf.open(out)
raw = "\n".join(page.get_text() for page in doc)
text = re.sub(r"\xad\s*\n?|-\n", "", raw).replace("š", "").replace("\n", " ")
text = re.sub(r"\s+", " ", text).casefold()

# In source page order.
EXPECT = [
    ("p1 title", ["riverside garden club annual bulletin"]),
    ("p1 para1", ["dear members", "harvest supper"]),
    ("p1 para2", ["one hundred and twelve", "compliment"]),
    ("p1 para3", ["parish council", "baler twine"]),
    ("p2 card name", ["margaret holloway"]),
    ("p2 card role", ["membership secretary"]),
    ("p2 card line", ["plot rentals", "seed library"]),
    ("p2 card phone", ["01632 960 418"]),
    ("p3 heading", ["notes from the allotments"]),
    ("p3 para1", ["broad beans", "netting"]),
    ("p3 para2", ["pemberton", "april"]),
    ("p3 para3", ["copper tape", "hedgehogs"]),
    ("p4 A0 scan (OCR)", ["recovered by ocr"]),
    ("p5 banner heading", ["welcome to the riverside garden club spring show"]),
    ("p5 banner line", ["gravel paths", "judging tables"]),
    ("p6 poster title", ["spring flower show"]),
    ("p6 poster para1", ["twelfth of april", "doors open"]),
    ("p6 poster para2", ["daffodils", "seed tray"]),
    ("p6 poster para3", ["homemade cakes", "plant stall"]),
    ("p7 heading", ["looking ahead"]),
    ("p7 para1", ["somerset apple", "february workshop"]),
    ("p7 para2", ["seed library in the porch", "pollinated"]),
    ("p7 para3", ["subscriptions", "enclosed card"]),
]
missing = [name for name, words in EXPECT if not all(w in text for w in words)]
if missing:
    fail.append(f"source paragraphs missing from output: {missing}")
else:
    positions = [(name, text.find(words[0])) for name, words in EXPECT]
    # Headings/paragraphs on one page may legitimately be reordered slightly; demand page order.
    page_of = lambda name: name.split()[0]
    first = {}
    for name, pos in positions:
        first.setdefault(page_of(name), []).append(pos)
    order = sorted(first, key=lambda p: int(p[1:]))
    for a, b in zip(order, order[1:]):
        if max(first[a]) > min(first[b]):
            fail.append(f"page order broken: text of source {a} appears after text of source {b}")
if raw.count("CZ") < 22:
    fail.append(f"only {raw.count('CZ')} translated ('CZ') entries in output, expected >= 22")

placements = [(page.number + 1, len(page.get_image_info())) for page in doc]
total = sum(n for _, n in placements)
crowded = [(p, n) for p, n in placements if n > 2]
if total > 4 or crowded:
    fail.append(f"picture fragments: {total} image placements in output (expected <= 4: flower group "
                f"+ at most one intact bunting picture); pages with >2 images: {crowded}")

job_dir = Path(report.get("job_dir") or "")
ocr_dir = job_dir / "ocr-pages"
if ocr_dir.is_dir():
    for image in sorted(ocr_dir.iterdir()):
        size = image.stat().st_size
        if size > 20_000_000:
            try:
                from PIL import Image
                with Image.open(image) as im:
                    dims = f"{im.width}x{im.height}px"
            except Exception:
                dims = "?"
            fail.append(f"OCR request image {image.name} is {size / 1e6:.1f} MB ({dims}, "
                        f"~{size * 4 / 3 / 1e6:.0f} MB base64): the real API rejects it (50 MB request cap)")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print(f"OK: {len(EXPECT)} source items in order, {total} image placements, OCR images within limits")
