"""Oracle for 24-exotic-image-formats (moth-handbook-A.pdf = make_pdf.py A; B and C also apply).

A 6-page natural-history society handbook with a native Liberation Serif text
layer on every page. Its 8 figures use the image encodings that prepress,
camera and office workflows leave in PDFs (see make_pdf.py): a CMYK JPEG
(Adobe-inverted, /Decode [1 0 ..]) in an ICCBased N=4 space, a camera JPEG
whose APP2 segment carries an Adobe RGB ICC profile placed raw as /DeviceRGB
(PDF semantics: the image's own colour space wins, so viewers show the raw
values and ignore the embedded profile), a 16-bit RGB image with a 16-bit
soft mask, an inline BI/ID/EI Indexed image, a stencil /ImageMask painted
sepia, a JPEG 2000 photo, an Indexed-over-ICCBased map and a /Lab chart.
Variant B: every figure is a raw /DeviceRGB camera JPEG with an embedded
wide-gamut profile (Adobe RGB / ProPhoto / Display P3); variant C: all Display P3.
Nothing is wrong with these files: every viewer shows them correctly.

Correct behaviour = success with a complete readable Czech PDF:
  * job finished ('done'), no exception (in particular no 'typeset'
    "Unexpected illustration" abort after the translation was paid for),
  * all 27 source items (title lines, headings, paragraphs, captions)
    translated (pseudo mock: "CZ:" prefix, "š" appended; stripped) in order,
  * every figure reproduced exactly once, intact (aspect within 3%, >= 100 pt
    wide) and LOOKING THE SAME as in the source: rendered with colour
    management on (pymupdf ICC), the output picture's mean per-channel
    difference from the source picture (32x32 previews) is <= 8 levels
    (resampling/JPEG noise is ~0-5; a re-tagged colour profile shifts 10-46),
  * each figure's caption on the figure's output page or the next one,
  * run reasonably fast (<= 240 s).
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
    print(f"FAIL: app did not succeed on a valid digital PDF with exotic image encodings: {exc.get('type')} "
          f"code={exc.get('code')} detail={str(exc.get('detail'))[:300]} "
          f"job_status={(report.get('job_status') or {}).get('status')}")
    sys.exit(1)

import pymupdf
from PIL import Image, ImageChops, ImageStat

pymupdf.TOOLS.set_icc(True)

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
    ("p1 title", ["moths of the mendip hedgerows"]),
    ("p1 subtitle", ["a field recorder", "handbook"]),
    ("p1 byline", ["somerset moth group", "recording committee"]),
    ("p1 cover caption", ["large emerald", "priddy"]),
    ("p2 heading", ["why we record moths at night"]),
    ("p2 para1", ["two hundred species", "old woodland species"]),
    ("p2 para2", ["four things", "garden in wells"]),
    ("p2 fig1 caption", ["burnished brass", "midnight"]),
    ("p2 para3", ["end of november", "county recorder can check"]),
    ("p3 heading", ["building and running a light trap"]),
    ("p3 para1", ["box of egg-trays", "before the sun reaches it"]),
    ("p3 fig2 caption", ["robinson-pattern trap", "collecting box"]),
    ("p3 para2", ["mercury vapour", "recording sheet"]),
    ("p3 fig3 caption", ["average nightly catch", "chewton mendip"]),
    ("p4 heading", ["identifying the common species"]),
    ("p4 para1", ["forty species", "larger cousin"]),
    ("p4 fig4 caption", ["lesser yellow underwing", "hilda marchant"]),
    ("p4 para2", ["dark mark", "recorder replies"]),
    ("p5 heading", ["recording sheets and distribution maps"]),
    ("p5 para1", ["six-figure grid reference", "returned to the sender"]),
    ("p5 fig5 caption", ["ebbor gorge", "september evening"]),
    ("p5 para2", ["one-kilometre square", "recorded last year"]),
    ("p5 fig6 caption", ["scarlet tiger", "2000 to 2023"]),
    ("p6 heading", ["colour forms and wing wear"]),
    ("p6 para1", ["valley to the next", "unusual form"]),
    ("p6 fig7 caption", ["standard colour references", "top left"]),
    ("p6 para2", ["season of recording", "every record you send"]),
]
CAPTIONS = ["large emerald", "burnished brass", "robinson-pattern trap", "average nightly catch",
            "lesser yellow underwing", "ebbor gorge", "scarlet tiger", "standard colour references"]

missing = [name for name, words in EXPECT if not all(w in text for w in words)]
if missing:
    fail.append(f"source items missing from output: {missing}")
else:
    pos = [text.find(words[0]) for _, words in EXPECT]
    if pos != sorted(pos):
        fail.append("source items out of order in output")
if text.count("cz:") < len(EXPECT):
    fail.append(f"only {text.count('cz:')} translated ('CZ:') entries in output, expected >= {len(EXPECT)}")


def figures(d):
    found = []
    for page in d:
        for info in page.get_image_info():
            r = pymupdf.Rect(info["bbox"]) & page.rect
            if r.width > 20 and r.height > 20:
                found.append((page.number, r))
    return sorted(found, key=lambda f: (f[0], f[1].y0, f[1].x0))


def preview(d, number, rect):
    pix = d[number].get_pixmap(clip=rect, dpi=72, colorspace=pymupdf.csRGB, alpha=False)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples).resize((32, 32), Image.BILINEAR)


src = pymupdf.open(report["pdf"])
want, got = figures(src), figures(doc)
if len(got) != len(want):
    fail.append(f"expected {len(want)} figures once each, found {len(got)} image placements: "
                f"{[(n + 1, [round(c) for c in r]) for n, r in got]}")
else:
    for k, ((sn, sr), (on, orr)) in enumerate(zip(want, got)):
        label = f"figure {k} (source p{sn + 1}, output p{on + 1})"
        if orr.width < 100 or abs((orr.width / orr.height) / (sr.width / sr.height) - 1) > .03:
            fail.append(f"{label} not intact: {orr.width:.0f} x {orr.height:.0f} pt "
                        f"(source {sr.width:.0f} x {sr.height:.0f} pt)")
            continue
        a, b = preview(src, sn, sr), preview(doc, on, orr)
        diff = ImageStat.Stat(ImageChops.difference(a, b)).mean
        if max(diff) > 8:
            fail.append(f"{label} looks different from the source (mean RGB difference "
                        f"{[round(v, 1) for v in diff]} > 8): colours re-interpreted or picture damaged")
        if max(ImageStat.Stat(b).stddev) < 8:
            fail.append(f"{label} is a flat/blank area in the output")
        if k < len(CAPTIONS) and not any(CAPTIONS[k] in pages_text[n] for n in (on, on + 1) if n < len(pages_text)):
            fail.append(f"{label}: its caption '{CAPTIONS[k]}' is not on the figure's output page or the next")

if (report.get("elapsed_s") or 0) > 240:
    fail.append(f"run took {report['elapsed_s']:.0f} s (expected <= 240 s)")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print(f"OK: {len(EXPECT)} items in order, {len(want)} figures once, intact and true to the source colours")
