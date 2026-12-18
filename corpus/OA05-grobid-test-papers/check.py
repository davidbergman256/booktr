"""Oracle for OA05-grobid-test-papers: MullenJSSv18i03.pdf (GROBID test resource).

Run: toolsvenv/bin/python check.py report.json   (harness --mock pseudo)

Input: Mullen & van Stokkum, "TIMP: An R Package for Modeling Multi-way
Spectroscopic Measurements", Journal of Statistical Software 18(3), 2007.
A clean 46-page born-digital pdfeTeX paper: Computer Modern text and math,
R code listings in typewriter type (continuation lines start with "+ "),
16 raster figures (R plots, several drawn with a 90-degree rotation matrix,
Figure 1 an image inside a Form XObject placed beside a wrapped paragraph),
one footnote, alternating running headers "N TIMP: Modeling ..." /
"Journal of Statistical Software N".

Every page has a perfect text layer, so a correct Windows app translates it
from that layer: success with a complete Czech PDF, no page sent to vision,
every figure reprinted once and upright, the side caption of Figure 1 not
woven into the paragraph beside it, running headers not spliced into
sentences, plot labels / equation numbers not promoted to chapter headings,
no "(cid:N)" glyph placeholders.

Pseudo mock: Latin words of translated prose end in "š". The stock
--mock pseudo also appends "š" to the FN/fn inside [[FN:fn-p0001-001]], so
BookTr (rightly) stops this footnoted book at validation "footnote markers
changed". On that outcome the manuscript (book.json) is judged and the
pipeline is then re-run with local_run.py (same snapshot, same mock except
that note tokens are left intact) to judge typesetting and the output PDF.
Set OA05_NO_RERUN=1 to skip the re-run (manuscript checks only).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
problems: list[str] = []


def done():
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print("OK")
    sys.exit(0)


def norm(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = unicodedata.normalize("NFKC", s).replace("š", "").casefold()
    return "".join(ch for ch in s if ch.isalnum())


def is_mock_limit(r: dict) -> bool:
    exc = r.get("exception") or {}
    return (not r.get("success") and r.get("mock") == "pseudo" and exc.get("code") == "validation"
            and "footnote markers changed" in str(exc.get("detail") or exc.get("message") or ""))


SRC_PDF = Path(report.get("pdf") or HERE / "MullenJSSv18i03.pdf")
if not SRC_PDF.is_file():
    SRC_PDF = HERE / "MullenJSSv18i03.pdf"


# ---------------------------------------------------------------- manuscript
def judge_manuscript(r: dict, label: str) -> None:
    calls = r.get("api_calls") or {}
    if calls.get("OCR") or calls.get("OCR_ANCHORS"):
        problems.append(f"[{label}] born-digital pages sent to vision: {calls} -- every page of this paper "
                        "has a perfect text layer (R plots with axis labels were taken for scanned prose)")
    job = Path(r.get("job_dir") or "")
    if not (job / "book.json").is_file():
        problems.append(f"[{label}] no book.json: extraction never completed")
        return
    book = json.loads((job / "book.json").read_text("utf-8"))
    paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
    headings = [ch.get("heading") or "" for ch in book["chapters"]]
    notes = [n.get("text", "") for n in book.get("footnotes") or []]
    stream = "".join(norm(t) for t in headings + paragraphs)

    dropped = [a["id"] for a in book.get("images", []) if a.get("role") == "scan_background"]
    if dropped:
        problems.append(f"[{label}] figures demoted to 'scan_background' (never reprinted): {dropped}")
    cids = sorted(set(re.findall(r"\(cid:\d+\)", "".join(paragraphs + headings + notes))))
    if cids:
        problems.append(f"[{label}] unmapped TeX math glyphs read as placeholders {cids} "
                        "(CMMI 'epsilon1', CMEX 'parenleftbigg' with /Differences encoding)")
    # Figure 1 sits beside a wrapped paragraph: the paragraph and its caption
    # must each read as one contiguous run.
    para = norm("than the starting estimates provided during postulation of the candidate model. Validation "
                "considers whether the fitted parameter values are precise and likely to be correct according "
                "to physico-chemical theory, whether the residuals are sufficiently small and unstructured")
    caption = norm("Figure 1: Scientific model discovery is often an iterative process of model "
                   "specification, parameter estimation and validation.")
    if para not in stream:
        problems.append(f"[{label}] p2 paragraph beside Figure 1 is interleaved with the figure's side caption "
                        "line by line ('can-Figure 1: Scientific model discov- didate model...')")
    if caption not in stream:
        problems.append(f"[{label}] Figure 1 caption is not one contiguous run of text")
    # Running headers: dropping them is fine; printing them inside the text is not.
    header = re.compile(r"^\s*(\d+\s+TIMP: Modeling Multi-way Spectroscopic Measurements in R"
                        r"|Journal of Statistical Software\s+\d+)\s*$")
    kept = [t for t in paragraphs + headings if header.match(t)]
    if len(kept) > 2:
        problems.append(f"[{label}] {len(kept)} running headers/folios kept as body paragraphs, several "
                        f"inside sentences (e.g. 'In the case that the instantaneous | Journal of Statistical "
                        f"Software 21 | response...'): {kept[:4]}")
    for need in ("includesadescriptionofthepartitionedvariableprojectionalgorithm",
                 "inthecasethattheinstantaneousresponseoftheexcitingpulse"):
        if need not in stream:
            problems.append(f"[{label}] sentence broken by a page-break artefact: {need[:50]!r}...")
    bogus = [h for h in headings if h.strip() and (
             h.strip().casefold() in {"time", "wavenumber", "wavelength"}
             or not re.search(r"[A-Za-z]{3,}", h) or re.search(r"\(\d+\)\s*$", h))]
    if bogus:
        problems.append(f"[{label}] plot labels / equation fragments promoted to chapter headings: {bogus}")
    for need in ("TIMP: An R Package for Modeling Multi-way Spectroscopic Measurements",
                 "TIMP is an R package for modeling multiway spectroscopic measurements",
                 "The name of the package references its origins"):
        if norm(need) not in stream and norm(need) not in "".join(norm(n) for n in notes):
            problems.append(f"[{label}] text {need[:50]!r} missing from the manuscript")


# ---------------------------------------------------------------- output PDF
def thumbs_of(pdf_path: Path, rects_by_page):
    import pymupdf
    out = []
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, rect in rects_by_page:
            r = pymupdf.Rect(rect)
            if r.width < 2 or r.height < 2:
                continue
            pix = doc[pno].get_pixmap(clip=r, dpi=72, colorspace=pymupdf.csGRAY)
            from PIL import Image
            img = Image.frombytes("L", (pix.width, pix.height), pix.samples).resize((40, 40))
            out.append((pno, r.width / r.height, list(img.tobytes())))
    return out


def images_of(pdf_path: Path, min_side: float = 0):
    import pymupdf
    rects = []
    with pymupdf.open(str(pdf_path)) as doc:
        for pno, page in enumerate(doc):
            for info in page.get_image_info():
                b = info["bbox"]
                if b[2] - b[0] > min_side and b[3] - b[1] > min_side:
                    rects.append((pno, tuple(b)))
    return rects


def judge_output(r: dict, label: str) -> None:
    out = r.get("output_pdf")
    if not out or not Path(out).is_file():
        problems.append(f"[{label}] no output PDF")
        return
    import pdfplumber
    with pdfplumber.open(out) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    text = "\n".join(pages)
    if "(cid" in text:
        problems.append(f"[{label}] glyph placeholders printed in the Czech PDF: "
                        f"{sorted(set(re.findall(r'[(]cidš?:[0-9]+[)]', text)))}")
    if re.search(r"(?m)^\s*\d+\.\s*\)\)", text):
        problems.append(f"[{label}] R continuation line '+ ))' printed as a numbered list item '1. ))'")
    if "scannedparagraph" in norm(text):
        problems.append(f"[{label}] OCR text replaced native text of born-digital pages")
    if "TIMPš" not in "\n".join(pages[:3]) or "Packageš" not in "\n".join(pages[:3]):
        problems.append(f"[{label}] title page 'TIMP: An R Package ...' not among the first output pages")
    # Coverage of the source's words (MuPDF, line-end hyphens joined).
    import pymupdf
    hyphen = re.compile(r"(?<=[a-z])[-\u00ad]\n(?=[a-z])")
    with pymupdf.open(str(SRC_PDF)) as doc:
        src = hyphen.sub("", "\n".join(page.get_text() for page in doc))
    outj = hyphen.sub("", text.replace("\u00ad\n", "").replace("-\n", ""))
    src_words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", src)}
    out_words = {w[:-1].lower() for w in re.findall(r"[A-Za-z]{2,}š", outj)}
    covered = len(src_words & out_words) / max(1, len(src_words))
    if covered < 0.9:
        problems.append(f"[{label}] only {covered:.0%} of source words translated in the output "
                        f"(missing e.g. {sorted(src_words - out_words)[:20]})")
    # Every raster figure reprinted once, upright, with its own proportions:
    # match source figure thumbnails (as displayed, 40x40 grey) to output
    # images. Measured: true pairs differ by <= 3.1 grey levels on average,
    # other plots of similar proportions by >= 11.
    src_figs = thumbs_of(SRC_PDF, images_of(SRC_PDF, 30))
    out_figs = thumbs_of(Path(out), images_of(Path(out), 20))
    used, missing = set(), []
    for spno, saspect, sthumb in src_figs:
        best = None
        for k, (opno, oaspect, othumb) in enumerate(out_figs):
            if k in used or abs(oaspect / saspect - 1) > 0.12:
                continue
            mad = sum(abs(a - b) for a, b in zip(sthumb, othumb)) / len(sthumb)
            if mad <= 6 and (best is None or mad < best[0]):
                best = (mad, k)
        if best is None:
            missing.append(f"p{spno + 1} (aspect {saspect:.2f})")
        else:
            used.add(best[1])
    if missing:
        problems.append(f"[{label}] source figures not reprinted intact/upright in the output: {missing}")


# ---------------------------------------------------------------- main
if not report.get("success") and not is_mock_limit(report):
    exc = report.get("exception") or {}
    problems.append(f"outcome {exc.get('type')}/{exc.get('code')}: "
                    f"{(exc.get('detail') or exc.get('message') or '')[:300]!r} -- a clean born-digital "
                    "paper must translate, not be refused")
    judge_manuscript(report, "run")
    done()

judge_manuscript(report, "run")
if report.get("success"):
    judge_output(report, "run")
    done()

# Stock pseudo mock stopped at the note tokens: re-run with them kept.
if os.environ.get("OA05_NO_RERUN"):
    print("note: mock limit (footnote markers); output checks skipped (OA05_NO_RERUN)")
    done()
src_dir = Path(report.get("booktr_module", "")).resolve().parents[2]
out_dir = HERE / "runs" / "check-local"
shutil.rmtree(out_dir, ignore_errors=True)
env = {**os.environ, "PYTHONPATH": f"{src_dir}:{src_dir.parent / 'tests'}"}
py = os.environ.get("BOOKTR_PY", "/home/user/harden/appvenv/bin/python")
try:
    subprocess.run([py, str(HERE / "local_run.py"), str(SRC_PDF), "--out", str(out_dir), "--mock", "pseudo",
                    "--timeout", "600"], env=env, cwd=str(HERE), timeout=700,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except subprocess.TimeoutExpired:
    problems.append("[local re-run] timed out after 700 s")
    done()
local = out_dir / "report.json"
if not local.is_file():
    problems.append("[local re-run] produced no report.json")
    done()
lr = json.loads(local.read_text("utf-8"))
if not lr.get("success"):
    exc = lr.get("exception") or {}
    problems.append(f"[local re-run] outcome {exc.get('type')}/{exc.get('code')}: "
                    f"{(exc.get('detail') or exc.get('message') or '')[:200]!r} -- the paper is refused "
                    "(R continuation paragraphs '+ ))' reach Typst unescaped and print as '1. ))')")
    done()
judge_output(lr, "local re-run")
done()
