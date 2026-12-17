"""Oracle for FB04-duplicated-fake-bold-text.

Input (var_a.pdf, see make_pdf.py): a 4-page A5 English booklet ("The
Saturday Market Cookbook", Publisher-style export) whose text effects are
written as extra copies of the same text:
  * title and chapter headings carry an Office "Offset: Right" hard shadow:
    a grey copy 3-4 pt straight to the right on the same baseline;
  * each tinted "Market tip" panel (9 pt sans) uses "Offset: Bottom" with a
    3.5 pt distance: a light-grey copy of every line 3.5 pt straight down;
  * body prose is plain.
A reader (Acrobat, Edge) sees every word once. var_b (Canva "Echo" headings
at 1x/2x a 0.17 em offset, "Splice" tip text) is a sibling variant; this
check works for both (case.json names the variant and its truth file).

A correct app, judged with --mock pseudo ("CZ: " + "š" after Latin words):
  1. the run succeeds (an ordinary readable booklet, nothing to refuse);
  2. every visible title / heading / paragraph / tip is one intact unit of
     the manuscript (job_dir/book.json) and of the output PDF text, ignoring
     the mock's "CZ:"/"š" marks: no "Spriing Sallads" doubled letters, no
     shadow lines interleaved with their originals;
  3. no unit appears more than once (a shadow or echo is not a second copy;
     title/subtitle may repeat once on a generated cover);
  4. each unit is its own manuscript paragraph (shadow copies must not shift
     the column margin so that indented paragraphs merge);
  5. >= 97 % of the output's words are words of the visible source;
  6. no English text is reprinted as a picture: the source has no pictures,
     only tinted panels behind live text; any image in the output must be
     text-free decoration (dark-pixel share < 0.5 %).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
truth = json.loads((HERE / case["truth"]).read_text("utf-8"))
units: list[str] = truth["units"]
front = set(units[:2])
problems: list[str] = []


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")


def judge(where: str, stream: str, sample: list[str]) -> None:
    missing = [u for u in units if norm(u) not in stream]
    if missing:
        bad = [s for s in sample if norm(s) not in {norm(u) for u in units}]
        problems.append(f"{where}: {len(missing)}/{len(units)} visible units are not intact "
                        f"(shadow/echo copies doubled letters or interleaved lines), e.g. "
                        f"{missing[0][:50]!r}; got e.g. {[s[:90] for s in bad[:3]]!r}")
    dup = [u for u in units if stream.count(norm(u)) > (2 if u in front else 1)]
    if dup:
        problems.append(f"{where}: {len(dup)} units printed more than once (shadow/echo copy kept), "
                        f"e.g. {[d[:40] for d in dup[:3]]!r}")


job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    got = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            got.append(ch["heading"])
        got += [p["text"] for p in ch.get("paragraphs", []) if p.get("text")]
    judge("manuscript", "".join(norm(u) for u in got), got)
    got_norm = [norm(g) for g in got]
    merged = [g for g in got if sum(norm(u) in norm(g) for u in units) > 1]
    if merged:
        problems.append(f"manuscript: {len(merged)} paragraphs swallow other source paragraphs "
                        f"(paragraph breaks lost), e.g. {merged[0][:120]!r}")
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        with pymupdf.open(out) as doc:
            text = "\n".join(page.get_text() for page in doc)
            pictures = []
            for pno, page in enumerate(doc):
                for info in page.get_images(full=True):
                    pix = pymupdf.Pixmap(doc, info[0])
                    if pix.alpha:
                        pix = pymupdf.Pixmap(pix, 0)
                    if pix.n != 1:
                        pix = pymupdf.Pixmap(pymupdf.csGRAY, pix)
                    samples = pix.samples
                    dark = sum(1 for b in samples if b < 110) / max(len(samples), 1)
                    if dark >= .005:
                        pictures.append((pno + 1, pix.width, pix.height, round(dark, 3)))
        if pictures:
            problems.append(f"output PDF: {len(pictures)} images with printed content although the source has "
                            f"no pictures (the tinted tip panels were cropped WITH their English text and "
                            f"reprinted next to the translation): (page, w, h, dark share) {pictures[:3]}")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        judge("output PDF", norm(text), lines)
        vocab = {w.casefold() for u in units for w in re.findall(r"[^\W\d_]+", u)}
        vocab |= {w.casefold() for w in re.findall(r"[^\W\d_]+", Path(str(report.get("pdf") or "")).stem)}
        words = [w.casefold() for w in re.findall(r"[^\W\d_]+", clean(text).replace("-\n", ""))]
        stray = [w for w in words if w not in vocab]
        if words and len(stray) / len(words) > .03:
            problems.append(f"output PDF: {len(stray)}/{len(words)} words are not words of the source "
                            f"(doubled-letter garbage), e.g. {sorted(set(stray))[:10]!r}")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: shadow/echo copies read once; every unit translated intact; no English reprinted as pictures")
