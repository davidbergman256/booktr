"""Oracle for 18-corrupt-xref (run with --mock pseudo).

Input: a 6-page English memoir excerpt (A5, Caladea, "Microsoft Word for Microsoft 365"
metadata; title page, three chapters, one JPEG illustration with a caption on page 3) whose
cross-reference data is damaged the way real files get damaged. gen/make_all.sh rebuilds all.
  base.pdf                  undamaged control (must succeed; proves the oracle is fair)
  f_info_grown_startxref    CASE PDF. A metadata tool rewrote the /Info dictionary in place with a
                            longer /Title and patched startxref, but left the xref table: every
                            object after Info (the /Pages tree and all page content streams) is 18
                            bytes later than the table says. PDFium (Edge/Chrome), MuPDF, qpdf and
                            Acrobat repair it silently and show all 6 pages.
  g_incremental_insert      A PDF editor inserted a "Foreword" page after the title page and saved
                            incrementally (new page, content stream and /Pages appended after the
                            first %%EOF) but wrote a startxref that misses the new xref section.
                            Viewers rebuild the xref, the last definition of each object wins (PDF
                            spec), and they show 7 pages with the Foreword as page 2.
  a_objstm_truncated        PDF 1.5 with object + xref streams, download cut just before the xref
                            stream (no trailer at all). MuPDF/Acrobat reconstruct it; PDFium (Edge)
                            refuses it. Either a complete success or a clean refusal is accepted.

Judged as the end user (Czech reader of the output PDF):
  * f/g/base: success, and the output PDF contains every printed text of every page the viewer shows
    (title page lines, headings, 15 body paragraphs, the caption, and for g the Foreword), each
    translated (pseudo mock adds "š" to Latin words; "CZ:" per entry), in the viewer's page order;
    the illustration appears exactly once and intact (not a strip); no paid calls wasted on refusal.
  * a: success meeting the same bar, OR a clean refusal: BookTrError with a specific code (not
    'unknown'), no API calls, no output PDF, job not left 'running' (resumable forever).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
name = Path(report.get("pdf", "")).name
variant = name.split("_")[0].split(".")[0]          # base / a / f / g
problems: list[str] = []
exc = report.get("exception") or {}


def norm(s: str) -> str:
    """Reader-equivalent letters only: pseudo-mock 'š' suffixes, soft hyphens, punctuation dropped."""
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL 18-corrupt-xref [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK 18-corrupt-xref [{name}] ({label})")
    sys.exit(0)


pages = [list(p) for p in truth["pages"]]
if variant == "g":
    ins = truth["g_inserted_page"]
    pages.insert(ins["after_page"], list(ins["texts"]))

if variant == "a" and not report.get("success"):
    # Clean refusal is acceptable: PDFium (Edge) cannot open this file either.
    if exc.get("type") != "BookTrError":
        problems.append(f"not a clean refusal: {exc.get('type')} {str(exc.get('message'))[:200]!r}")
    elif exc.get("code") in (None, "", "unknown"):
        problems.append(f"refusal is uncategorised (code={exc.get('code')!r}: {str(exc.get('detail'))[:160]!r}); "
                        "the user gets a generic 'unknown error' instead of 'this file is damaged'")
    calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v}
    if calls:
        problems.append(f"paid API calls for a refused file: {calls}")
    out = report.get("output_pdf")
    if out and Path(out).exists():
        problems.append(f"output PDF written for a refused file: {out}")
    status = (report.get("job_status") or {}).get("status")
    if status == "running":
        problems.append("refused job left in status 'running' (offered for resume on every launch)")
    done("clean refusal")

if not report.get("success"):
    tb = (exc.get("traceback_tail") or "").strip().splitlines()
    frames = [ln.strip() for ln in tb if ln.strip().startswith("File ") and "booktr" in ln]
    where = next((f for f in frames if "__init__.py" not in f), frames[-1] if frames else "")
    problems.append(f"run did not succeed on a file every viewer opens: {exc.get('type')} code={exc.get('code')!r} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:160]!r} {where[:160]}")
    status = (report.get("job_status") or {}).get("status")
    if status == "running":
        problems.append("failed job left in status 'running'")
    done("-")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("success reported but no output PDF")
    done("-")

import pymupdf  # noqa: E402

doc = pymupdf.open(out_pdf)
raw_pages = [p.get_text() for p in doc]
# drop folio lines so entries crossing an output page still match
raw = "\n".join(ln for t in raw_pages for ln in t.splitlines() if not re.fullmatch(r"\s*\d{1,4}\s*", ln))
flat = norm(raw)

# 1. every printed text of every page, in the viewer's page order
missing, positions = [], []
for pno, texts in enumerate(pages, start=1):
    for t in texts:
        at = flat.find(norm(t))
        if at < 0:
            missing.append(f"p{pno}:{t[:48]!r}")
        else:
            positions.append((pno, at, t))
if missing:
    lost_pages = sorted({m.split(":")[0] for m in missing})
    problems.append(f"{len(missing)} of {sum(map(len, pages))} source texts missing from the output "
                    f"(source pages {', '.join(lost_pages)} silently lost): {missing[:8]}")
order = [p for p, _, _ in sorted(positions, key=lambda x: x[1])]
if order != sorted(order):
    problems.append(f"source pages appear out of the viewer's order in the output: {order}")

# 2. translated, not copied English
cz = raw.count("CZ:")
need = sum(map(len, pages))
if cz < need:
    problems.append(f"output has {cz} translated entries ('CZ:'), expected >= {need}")
latin = re.findall(r"\b[A-Za-z]{4,}\b", raw.replace("CZ:", ""))
untranslated = [w for w in latin if not w.endswith("š")]
if len(untranslated) > 5:
    problems.append(f"{len(untranslated)} untranslated English words in output, e.g. {untranslated[:8]}")

# 3. illustration once and intact
imgs = []
for p in doc:
    for info in p.get_images(full=True):
        for r in p.get_image_rects(info[0]):
            imgs.append((p.number + 1, info[2], info[3], r.width, r.height))
if len(imgs) != 1:
    problems.append(f"expected exactly one illustration in the output, found {len(imgs)}: {imgs[:6]}")
else:
    _, w, h, rw, rh = imgs[0]
    if w < 600 or not (1.45 < w / max(h, 1) < 1.75) or rw < 120:
        problems.append(f"illustration damaged/cropped: pixels {w}x{h}, placed {rw:.0f}x{rh:.0f} pt "
                        "(source 900x560 orchard drawing)")
if "Foreword" in raw and variant != "g":
    problems.append("output contains a Foreword that the viewer does not show")

done("success")
