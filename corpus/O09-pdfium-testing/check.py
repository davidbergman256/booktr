"""Oracle for O09-pdfium-testing (PDFium testing/resources/bug_650.pdf).

One Word-exported e-book page: heading "DAY 16", a sentence, a CAD drawing
that Word sliced into three full-width JPEG bands placed edge to edge, a
closing sentence, and a footer (rule, title line, dark-red page-number badge).

A correct app prints the translated heading and both sentences, and the
drawing once, whole: either as one picture or as bands that still meet
edge to edge (no visible gap), in the same place between the two sentences.
It must not reprint page furniture (the "26" badge) as an illustration.
The footer line itself may be kept or dropped (a one-page excerpt gives no
repetition to recognise it).
"""
import json
import re
import sys

import pymupdf

DRAWING_ASPECT = 396.0 / 353.04          # union of the three source bands (w / h)
BODY = ("You will need tips and tricks learned on DAY here "
        "All information to help you accomplish this project can be found at")


def fail(reasons):
    for r in reasons:
        print("FAIL:", r)
    sys.exit(1)


def main():
    report = json.load(open(sys.argv[1], encoding="utf-8"))
    reasons = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        fail([f"job failed on a readable one-page book: {exc.get('type')} {exc.get('code')} {exc.get('message')}"])
    out = report.get("output") or {}
    text = "\n".join(p.get("text", "") for p in out.get("pages", []))

    # 1. Text: every body word translated (pseudo mock suffixes Latin words with "š").
    translated = {w[:-1].lower() for w in re.findall(r"[A-Za-z]+š", text)}
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", BODY)]
    missing = [w for w in words if w not in translated]
    if len(missing) > 0.1 * len(words):
        reasons.append(f"body words missing from output: {missing}")
    if not re.search(r"DAYš\s*16", text):
        reasons.append("heading 'DAY 16' not translated in output")

    # 2. Pictures in the output PDF.
    doc = pymupdf.open(report["output_pdf"])
    big, small = [], []
    for pno, page in enumerate(doc):
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            entry = (pno, x0, y0, x1, y1, info["width"], info["height"])
            (big if x1 - x0 >= 150 else small).append(entry)
    if small:
        reasons.append(f"{len(small)} small picture(s) printed that are not artwork "
                       f"(footer page-number badge '26' cropped as an illustration): "
                       + "; ".join(f"page {p + 1} {x1 - x0:.0f}x{y1 - y0:.0f}pt ({w}x{h}px)"
                                   for p, x0, y0, x1, y1, w, h in small))
    if not big:
        reasons.append("the CAD drawing is missing from the output")
    else:
        pages = {b[0] for b in big}
        if len(pages) != 1:
            reasons.append(f"the drawing is split across output pages {sorted(p + 1 for p in pages)}")
        else:
            bands = sorted(big, key=lambda b: b[2])
            lefts = [b[1] for b in bands]
            rights = [b[3] for b in bands]
            if max(lefts) - min(lefts) > 1.5 or max(rights) - min(rights) > 1.5:
                reasons.append("the drawing's slices are not aligned: "
                               + ", ".join(f"x {b[1]:.1f}-{b[3]:.1f}" for b in bands))
            gaps = [round(bands[i + 1][2] - bands[i][4], 1) for i in range(len(bands) - 1)]
            if any(abs(g) > 1.0 for g in gaps):
                reasons.append(f"the drawing is printed as {len(bands)} separate slices with gaps of "
                               f"{gaps} pt between them (source bands abut exactly), cutting its curves "
                               "and dimension lines")
            ux0, uy0 = min(lefts), bands[0][2]
            ux1, uy1 = max(rights), max(b[4] for b in bands)
            aspect = (ux1 - ux0) / max(1e-6, uy1 - uy0)
            if abs(aspect / DRAWING_ASPECT - 1) > 0.08:
                reasons.append(f"drawing printed with aspect {aspect:.3f}, source {DRAWING_ASPECT:.3f}")
            page = doc[bands[0][0]]
            before = page.search_for("needš")
            after = page.search_for("informationš")
            if before and before[0].y1 > uy0 + 1:
                reasons.append("the drawing is not placed after the first sentence")
            if after and after[0].y0 < uy1 - 1:
                reasons.append("the drawing is not placed before the closing sentence")
    if reasons:
        fail(reasons)
    print("OK")


if __name__ == "__main__":
    main()
