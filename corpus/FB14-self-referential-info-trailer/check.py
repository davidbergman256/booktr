"""Oracle for FB14-self-referential-info-trailer (run with --mock pseudo).

Input: a 4-page English novella excerpt (A5, Liberation Serif, Word metadata; title page + three
chapters of 3 paragraphs) saved again with an incremental metadata update whose trailer is damaged.
gen/make.py rebuilds every file.
  base.pdf                      undamaged control (must succeed; proves the oracle is fair)
  a_info_selfref.pdf            CASE PDF. Update trailer /Info 22 0 R where object 22 is just "22 0 R"
                                (a reference to itself). PDFium (Edge/Chrome), MuPDF and qpdf/pikepdf
                                open all 4 pages and simply show no document properties. pdfminer's
                                resolve1 loops forever on it inside PDFDocument.__init__.
  b_prev_selfloop.pdf           Update with a complete xref table whose /Prev points at its own xref
                                section. PDFium, MuPDF, pikepdf open all 4 pages with the new title.
                                pdfminer's read_xref_from recurses until RecursionError.
  c_info_cycle_prev_stream.pdf  Two updates: the older one's /Prev points at a page content stream,
                                the newer one's /Info is a two-object cycle (23 -> 24 -> 23).
                                PDFium and MuPDF show all 4 pages.

Judged as the end user: every viewer opens these books, so BookTr must translate them - a broken
document-properties dictionary or xref chain is not a reason to refuse a whole book, and never to
hang. Required: success, finished in time (no hang), every title-page line, heading and body
paragraph present in the output in page order and translated (pseudo mock: "CZ:" entry prefix,
"š" on Latin words), no extra garbage pages, job status 'done'.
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
exc = report.get("exception") or {}
problems: list[str] = []


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("š", "").replace("\u00ad", "")
    return "".join(c for c in s.casefold() if c.isalnum())


def done(label: str):
    if problems:
        print(f"FAIL FB14-self-referential-info-trailer [{name}]:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print(f"OK FB14-self-referential-info-trailer [{name}] ({label})")
    sys.exit(0)


if not report.get("success"):
    blob = f"{exc.get('type')} {exc.get('detail')} {exc.get('message')} {exc.get('traceback_tail', '')[-3000:]}"
    if "harness timeout" in blob or exc.get("type") == "TimeoutError":
        where = []
        for path, line, func in re.findall(r'File "([^"]*(?:pdfminer|pdfplumber|booktr)[^"]*)", line (\d+), in (\w+)', blob):
            tag = f"{'/'.join(Path(path).parts[-2:])}:{line} {func}"
            if tag not in where:
                where.append(tag)
        problems.append("app hung opening a PDF every viewer opens (no progress, killed by the harness alarm); "
                        f"stack: {where[:8] if where else '?'}")
    else:
        tb = (exc.get("traceback_tail") or "").splitlines()
        frames = [ln.strip() for ln in tb if ln.strip().startswith("File ") and "booktr" in ln]
        problems.append(f"refused a book every viewer opens: {exc.get('type')} code={exc.get('code')!r} "
                        f"detail={str(exc.get('detail') or exc.get('message'))[:160]!r} {frames[-1][:160] if frames else ''}")
    if (report.get("job_status") or {}).get("status") == "running":
        problems.append("job left in status 'running' (no stage, no progress) - offered for resume forever")
    done("-")

out_pdf = report.get("output_pdf")
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("success reported but no output PDF")
    done("-")
if (report.get("job_status") or {}).get("status") != "done":
    problems.append(f"job status {(report.get('job_status') or {}).get('status')!r} after success")
if (report.get("elapsed_s") or 0) > 280:
    problems.append(f"took {report.get('elapsed_s')} s for a 4-page book")

import pymupdf  # noqa: E402

doc = pymupdf.open(out_pdf)
raw = "\n".join(ln for p in doc for ln in p.get_text().splitlines() if not re.fullmatch(r"\s*\d{1,4}\s*", ln))
flat = norm(raw)
pages = truth["pages"]
missing, positions = [], []
for pno, texts in enumerate(pages, start=1):
    for t in texts:
        at = flat.find(norm(t))
        if at < 0:
            missing.append(f"p{pno}:{t[:48]!r}")
        else:
            positions.append((at, pno))
if missing:
    problems.append(f"{len(missing)} of {sum(map(len, pages))} source texts missing from output: {missing[:8]}")
order = [p for _, p in sorted(positions)]
if order != sorted(order):
    problems.append(f"source pages out of order in output: {order}")
need = sum(map(len, pages))
cz = raw.count("CZ:")
if cz < need:
    problems.append(f"output has {cz} translated entries ('CZ:'), expected >= {need}")
latin = re.findall(r"\b[A-Za-z]{4,}\b", raw.replace("CZ:", ""))
untranslated = [w for w in latin if not w.endswith("š")]
if len(untranslated) > 5:
    problems.append(f"{len(untranslated)} untranslated English words in output, e.g. {untranslated[:8]}")
# title page (job title from file name) + 4 content pages; allow a little reflow, no garbage pages
if doc.page_count > 8:
    problems.append(f"output has {doc.page_count} pages for a 4-page A5 source")
for i, p in enumerate(doc):
    if not p.get_text().strip() and not p.get_images():
        problems.append(f"output page {i + 1} is blank")
done("success")
