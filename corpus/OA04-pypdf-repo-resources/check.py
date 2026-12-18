"""Oracle for OA04-pypdf-repo-resources (pypdf resources/AutoCad_Diagram.pdf).

Input: a real one-page AutoCAD plot (producer "pdfplot10.hdi"), landscape via
/Rotate 270: a cable-gland assembly instruction sheet. Left half: four numbered
steps ("1. Strip the cable" ... "4. Tighten the gland nut ...") under vector
line drawings. Right half: a "Note:" panel (dashed vector frame round two
embedded raster strips: the note text "Tighten the domed cap nut ..." and the
A/B gland photos), then "REMARKS:", a "Gland sizes / torque" table and a
closing paragraph. Text is ArialMT (WinAnsi), each line one Tj whose word
spaces are written as the legal escape "\\ " (PDF 32000 7.3.4.2: an unknown
escape drops the backslash and keeps the character).

A correct app (run with --mock pseudo) must:
  1. succeed (an ordinary digital document; a refusal is wrong here);
  2. translate every instruction/body paragraph, i.e. the output's translated
     ("š"-suffixed) words contain each source paragraph's words in order
     (>= 90% per paragraph, words of 2+ letters). Step 1 is a numbered
     instruction exactly like steps 2-4 and must be translated too;
  3. not glue words together: no output word of 21+ letters (the longest
     English word on the page has 11), which is what happens when the
     escaped word spaces are lost;
  4. show each picture once and intact: the "A" gland photo appears exactly
     once (template match of the "A" photo row - letter, photo, sketch,
     "Optical inspection", "A = correct" - on pages rendered at 60 dpi,
     multi-scale NCC >= 0.9; the look-alike "B" row scores <= 0.85).
Labels inside drawings ("Screen", "Align", "27 mm", the raster note text)
may stay in English; running page numbers are ignored.
"""
from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
problems: list[str] = []

PARAS = {
    "step 1": "1. Strip the cable",
    "step 2": "2. Tape the screens before inserting the cable",
    "step 3": "3. If cable outside diameter is too big, remove the inner ring of the gland gasket. "
              "Insert the cable until the outer mantle is aligned with the inner edge of the gland. "
              "Remove the tape.",
    "step 4": "4. Tighten the gland nut so the gasket is tight, see note. Fold the cable screens back "
              "distributed evenly over the gland inner surface, and fasten the screen clamp.",
    "remarks": "REMARKS: Gland sizes / torque",
    "table head": "Thread (M) Range (mm) Torque (NM)",
    "closing": "The above torques for the compression nuts are maximum values in the case of the largest "
               "cable in a normal environment. In order to ensure correct mounting under conditions "
               "differing from this, mounting should be terminated if the sealing insert forms a bead "
               "projecting slightly above the cap nut, even if the torque shown in the table has not "
               "yet been reached.",
}


def src_words(s: str) -> list[str]:
    return [w.casefold() for w in re.findall(r"[A-Za-z]+", s) if len(w) >= 2]


exc = report.get("exception") or {}
if not report.get("success"):
    print(f"FAIL: run did not succeed: {exc.get('type')} code={exc.get('code')} "
          f"{(exc.get('detail') or exc.get('message') or '')[:300]}")
    sys.exit(1)

out_pages = (report.get("output") or {}).get("pages") or []
text = "\n".join(p.get("text") or "" for p in out_pages)
text = unicodedata.normalize("NFC", text).replace("\u00ad\n", "").replace("\u00ad", "")
text = re.sub(r"(?<=[A-Za-z])-\n(?=[a-z])", "", text)
tokens = re.findall(r"[A-Za-z]+š?", text)
translated = [t[:-1].casefold() for t in tokens if t.endswith("š")]

# 2. every paragraph translated, words in order
for name, para in PARAS.items():
    want = src_words(para)
    sm = difflib.SequenceMatcher(None, want, translated, autojunk=False)
    got = sum(b.size for b in sm.get_matching_blocks())
    ratio = got / len(want)
    if ratio < 0.90:
        problems.append(f"{name} not translated as separate words ({got}/{len(want)} = {ratio:.0%}): {para[:60]!r}")

# 3. glued words
glued = sorted({t for t in tokens if len(t.rstrip("š")) >= 21}, key=len, reverse=True)
if glued:
    problems.append(f"{len(glued)} run-together words in output (word spaces lost), e.g. {glued[:3]}")

# 4. pictures once and intact
try:
    import numpy as np
    import pymupdf
    from PIL import Image

    DPI = 60
    out_pdf = report.get("output_pdf")

    def gray(pix) -> "np.ndarray":
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
        return np.asarray(img, dtype=np.float64)

    src = pymupdf.open(HERE / case["pdf"])[0]
    templates = {  # display-space rectangles on the (rotated) source page, in points
        "A gland photo row": ((760, 240, 1048, 368), 1, 1),
    }
    tmpl = {k: (gray(src.get_pixmap(dpi=DPI, clip=pymupdf.Rect(r), colorspace=pymupdf.csRGB)), lo, hi)
            for k, (r, lo, hi) in templates.items()}
    doc = pymupdf.open(out_pdf)
    pages = [gray(p.get_pixmap(dpi=DPI, colorspace=pymupdf.csRGB)) for p in doc]

    def ncc_peaks(img: "np.ndarray", t: "np.ndarray", thr: float) -> list[tuple[float, int, int]]:
        th, tw = t.shape
        H, W = img.shape
        if th >= H or tw >= W or th < 6 or tw < 6:
            return []
        t = t - t.mean()
        tn = np.sqrt((t * t).sum())
        if tn == 0:
            return []
        fh, fw = H + th, W + tw
        F = np.fft.rfft2(img, (fh, fw)) * np.conj(np.fft.rfft2(t, (fh, fw)))
        corr = np.fft.irfft2(F, (fh, fw))[: H - th + 1, : W - tw + 1]
        ii = np.pad(img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        ii2 = np.pad(img * img, ((1, 0), (1, 0))).cumsum(0).cumsum(1)

        def box(a):
            return a[th:, tw:] - a[:-th, tw:] - a[th:, :-tw] + a[:-th, :-tw]
        n = th * tw
        s, s2 = box(ii), box(ii2)
        var = np.maximum(s2 - s * s / n, 1e-9)
        ncc = corr / (np.sqrt(var) * tn)
        ncc[var < 1e-3 * n] = 0  # flat background
        found = []
        work = ncc.copy()
        while True:
            y, x = np.unravel_index(np.argmax(work), work.shape)
            v = work[y, x]
            if v < thr:
                break
            found.append((float(v), int(y), int(x)))
            work[max(0, y - th // 2): y + th // 2 + 1, max(0, x - tw // 2): x + tw // 2 + 1] = -1
        return found

    THR = 0.9  # true copies score 0.95-0.98; the similar B row scores <= 0.85

    def overlap(a, b) -> float:
        iy = max(0, min(a[2], b[2]) - max(a[0], b[0]))
        ix = max(0, min(a[3], b[3]) - max(a[1], b[1]))
        small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
        return iy * ix / small if small else 0.0

    for name, (t0, lo, hi) in tmpl.items():
        hits: list[tuple[int, tuple[int, int, int, int]]] = []  # page, (y0, x0, y1, x1)
        for pi, img in enumerate(pages):
            for s in np.arange(0.6, 1.501, 0.025):
                h, w = int(round(t0.shape[0] * s)), int(round(t0.shape[1] * s))
                t = np.asarray(Image.fromarray(t0).resize((w, h), Image.BILINEAR), dtype=np.float64)
                for v, y, x in ncc_peaks(img, t, THR):
                    box = (y, x, y + h, x + w)
                    if not any(p == pi and overlap(box, b) > 0.3 for p, b in hits):
                        hits.append((pi, box))
        where = [f"p{p + 1}" for p, *_ in hits]
        if len(hits) < lo:
            problems.append(f"illustration missing: {name} not found in the output")
        elif len(hits) > hi:
            problems.append(f"illustration duplicated: {name} appears {len(hits)}x in the output ({', '.join(where)})")
except Exception as e:  # pragma: no cover - oracle infrastructure
    problems.append(f"picture check could not run: {type(e).__name__}: {e}")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print("OK: all paragraphs translated as separate words, pictures once and intact")
