"""Oracle for FA12-partial-download-midstream (run with --mock pseudo).

Input (gen/make_all.sh rebuilds every variant and truth.json): an 8-page A5 illustrated English field
guide ("Field Notes from the Meadow", Word-like metadata, embedded Liberation Serif subsets, JPEG photos
on pages 3/5/6, a Flate line drawing on page 4). Pages 1-4 are the original revision (complete xref and
trailer); pages 5-8 were added with Acrobat's plain "Save" (incremental update: new page tree first,
then each page dict, content stream, picture). The DOWNLOAD WAS CUT OFF inside the last object:
  c_cut_in_last_content_stream.pdf  CASE PDF. Cut half-way into page 8's Flate content stream: page 8
        shows its heading "7. Keeping a Journal" and the first 4.5 lines (MuPDF/Acrobat), the rest of
        the page is gone; PDFium (Edge) shows page 8 blank.
  a_cut_in_last_jpeg.pdf             Page 8's text is complete, its JPEG photo (Figure 7) cut at 55%:
        MuPDF/Acrobat show the top half and a flat grey bottom; PDFium drops the picture.
  b_cut_in_last_flate_image.pdf      Same with the photo stored /FlateDecode (PNG pasted into Word).
No variant has a final xref/trailer/startxref/%%EOF; the update's objects follow the last startxref.

Judged as the end user (Czech reader who cannot see the source), either
  (1) a clean refusal: BookTrError with a specific code (not 'unknown'), no paid API calls (TRANSLATE,
      OCR, REVIEW...), no output PDF, job not left 'running'. "File could not be read, pick another"
      is honest advice for a half-downloaded file; or
  (2) success that is complete AND honest:
      * every body paragraph, heading and caption of pages 1-7 (and for a/b also page 8) appears
        translated (pseudo mock: Latin words end in "š"), in page order, title page not lost;
      * the damage is FLAGGED to the user: the job leaves a non-empty warnings.json (the GUI's
        "Některá místa vyžadují kontrolu" notice), or extraction_report.warnings mentions the
        incomplete/damaged source, or the output PDF carries a visible Czech note about it
        (chybí / neúplný / poškozen / přerušen / nekompletní / nedokončen);
      * for c: the surviving page-8 heading "7. Keeping a Journal" is translated, or the flag names
        page 8 (strana/page 8) so the user knows the chapter is missing;
      * no picture in the output is a half-decoded strip with a flat grey/black remainder, and the
        book's pictures (3 photos + drawing on pages 3-6) are all there, each once.
"""
from __future__ import annotations

import io
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASE = "FA12-partial-download-midstream"
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
name = Path(report.get("pdf", "")).name
variant = name[:1] if name[:1] in truth else "c"
T = truth[variant]
problems: list[str] = []
exc = report.get("exception") or {}
PAID = ("TRANSLATE", "OCR", "REVIEW", "STYLESHEET", "HEADINGS", "SYNOPSIS", "VISION")
FLAG_WORDS = re.compile(r"truncat|incomplete|cut off|damag|missing|corrupt|unexpected end|premature|"
                        r"chyb[íi]|neúpln|poškoz|přeruš|nekompletn|nedokonč|nestažen", re.I)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "").replace("CZ:", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL {CASE} [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK {CASE} [{name}] ({label})")
    sys.exit(0)


status = (report.get("job_status") or {}).get("status")
if not report.get("success"):
    if exc.get("type") == "BookTrError" and exc.get("code") not in (None, "", "unknown"):
        calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v and k in PAID}
        if calls:
            problems.append(f"paid API calls spent on a refused file: {calls}")
        out = report.get("output_pdf")
        if out and Path(out).exists():
            problems.append(f"output PDF written for a refused file: {out}")
        if status == "running":
            problems.append("refused job left in status 'running'")
        done(f"clean refusal {exc.get('code')}")
    problems.append(f"not a clean refusal: {exc.get('type')} code={exc.get('code')!r} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
    if status == "running":
        problems.append("failed job left in status 'running'")
    done("-")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("success reported but no output PDF")
    done("-")

import pymupdf  # noqa: E402
from PIL import Image, ImageStat  # noqa: E402

doc = pymupdf.open(out_pdf)
pages_text = [p.get_text() for p in doc]
# page folios (a lone number line) would split paragraphs that continue over a page turn
full = norm("\n".join(re.sub(r"(?m)^\s*\d{1,3}\s*$", "", t) for t in pages_text))

# --- completeness of the surviving pages ---------------------------------------------------------
check_pages = T["intact_pages"][:7] if variant == "c" else T["intact_pages"]
last_pos = -1
for pno, page in enumerate(check_pages, 1):
    for para in page:
        key = norm(re.sub(r"<[^>]+>", "", para.replace("&amp;", "&")))
        pos = full.find(key)
        if pos < 0:
            problems.append(f"source page {pno} text missing from the Czech book: {para[:70]!r}")
        else:
            if pos < last_pos and pno > 1:
                problems.append(f"source page {pno} text out of order: {para[:50]!r}")
            last_pos = max(last_pos, pos)
if "š" not in "".join(pages_text):
    problems.append("output has no pseudo-translated words (no 'š')")

# --- honest flag --------------------------------------------------------------------------------
flags: list[str] = []
job_dir = Path(report.get("job_dir") or "")
wj = job_dir / "warnings.json"
if wj.is_file():
    try:
        w = json.loads(wj.read_text("utf-8"))
        if w:
            flags.append(json.dumps(w, ensure_ascii=False))
    except ValueError:
        pass
for w in (report.get("extraction_report") or {}).get("warnings") or []:
    if FLAG_WORDS.search(str(w)):
        flags.append(str(w))
for line in "\n".join(pages_text).splitlines():
    if FLAG_WORDS.search(line) and "š" not in line:  # a note by the app, not translated source text
        flags.append(line)
if not flags:
    problems.append("the source is a cut-off download (no trailer/%%EOF, last "
                    + {"a": "JPEG photo", "b": "Flate photo", "c": "page content stream"}[variant]
                    + " truncated) but the app reported plain success: no warnings.json, no damage "
                    "warning in extraction_report, no note in the book")
if variant == "c":
    heading_ok = norm("7. Keeping a Journal") in full
    names_page8 = any(re.search(r"(page|strana|stran[ěa]|stránk[ay])\s*8\b", f, re.I) for f in flags)
    if not heading_ok and not names_page8:
        problems.append("source page 8 (heading '7. Keeping a Journal' + 4.5 lines that MuPDF/Acrobat "
                        "show) vanished from the book and no warning names page 8")

# --- pictures -----------------------------------------------------------------------------------
pics = []
for pno, page in enumerate(doc):
    for info in page.get_images(full=True):
        try:
            pix = pymupdf.Pixmap(doc, info[0])
            if pix.n - pix.alpha > 3:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
        except Exception as e:  # noqa: BLE001
            problems.append(f"output page {pno + 1}: unreadable picture xref {info[0]}: {e}")
            continue
        w, h = img.size
        if w < 120 or h < 80:
            continue  # ornament
        pics.append((pno + 1, w, h))
        if h < w / 4:
            problems.append(f"output page {pno + 1}: picture is a strip {w}x{h}")
        # half-decoded: the bottom part is one flat tone while the top has detail
        bottom = img.crop((0, int(h * 0.75), w, h))
        top = img.crop((0, 0, w, int(h * 0.4)))
        sb, st = ImageStat.Stat(bottom).stddev[0], ImageStat.Stat(top).stddev[0]
        if sb < 2.5 and st > 8:
            problems.append(f"output page {pno + 1}: picture {w}x{h} is half-decoded (flat bottom quarter, "
                            f"stddev {sb:.1f} vs top {st:.1f}) - a truncated image embedded as if intact")
if len(pics) < 4:
    problems.append(f"expected the 4 intact pictures of source pages 3-6, found {len(pics)}: {pics}")
done(f"success, flags={flags[:2]}")
