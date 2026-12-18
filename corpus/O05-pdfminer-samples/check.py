"""Oracle for O05-pdfminer-samples: naacl06-shinyama.pdf (born-digital 8-page LaTeX paper).

Run: toolsvenv/bin/python check.py report.json   (harness --mock pseudo)

A correct Windows app translates this clean, born-digital paper: success with a
readable Czech PDF. Every page has a perfect text layer; its only footnotes are
three short notes whose markers are superscript text (p5 "1","2", p6 "3"), and
p8's table notes have their "(1)(2)(3)" markers in the table cells, so nothing
here needs vision anchoring. Section headings "4 Experiment and Evaluation"
and "5 Conclusion" are body text, not footnotes; Table 6's starred rows and
the figure/table material following a footnote are not note bodies.
Pseudo mock: Latin words of translated prose end in "š".

The stock --mock pseudo also appends "š" to the "FN"/"fn" inside the
[[FN:fn-p0005-001]] note tokens, so BookTr (rightly) stops a correctly
anchored footnoted digital book at validation "footnote markers changed"
(same limitation as cases 27 and 42). That outcome is accepted only when no
page went to vision; then the manuscript (book.json) is judged and the
output-PDF checks are skipped. local_run.py (stock harness with a pseudo
mock keeping note tokens) runs the whole pipeline for the full check.
"""
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
problems = []


def done():
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print("OK")
    sys.exit(0)


exc = report.get("exception") or {}
calls = report.get("api_calls") or {}
mock_limit = (not report.get("success") and report.get("mock") == "pseudo" and exc.get("code") == "validation"
              and "footnote markers changed" in str(exc.get("detail") or exc.get("message") or "")
              and not calls.get("OCR_ANCHORS") and not calls.get("OCR"))
if not report.get("success") and not mock_limit:
    problems.append(f"outcome {exc.get('type')}/{exc.get('code')}: {(exc.get('detail') or exc.get('message') or '')[:300]}"
                    " -- a clean born-digital paper must translate, not be refused")
    if calls.get("OCR_ANCHORS") or calls.get("OCR"):
        problems.append(f"born-digital pages sent to vision: {calls} (numbered section headings / table rows "
                        "taken for footnotes without anchors)")
    done()

job = Path(report.get("job_dir", ""))
book = json.loads((job / "book.json").read_text("utf-8"))
paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
headings = [ch.get("heading") or "" for ch in book["chapters"]]
body = "\n".join(headings + paragraphs)
notes = book.get("footnotes") or []

# 1. Section headings / tables are not footnotes.
for note in notes:
    text = note.get("text", "")
    words = len(text.split())
    if words > 60:
        problems.append(f"footnote {note.get('label')!r} on p{note.get('source_page')} has {words} words "
                        f"(swallowed body/table text): {text[:120]!r}")
    for bad in ("Experiment and Evaluation", "Conclusion", "Consistent tables", "for each cluster pair",
                "Rita Sep 17", "Table 5:", "Table 6:"):
        if bad in text:
            problems.append(f"body text {bad!r} sits inside footnote {note.get('label')!r}")
for need in ("Experiment and Evaluation", "Conclusion", "In this paper we proposed Preemptive"):
    if need not in body:
        problems.append(f"body text {need!r} missing from the book body")
if mock_limit:
    if "(cid:" in body + "".join(n.get("text", "") for n in notes):
        problems.append("unmapped glyph placeholders '(cid:N)' in the manuscript")
    if len(notes) != 3:
        problems.append(f"expected the paper's 3 footnotes, found {[(n.get('label'), n.get('text', '')[:40]) for n in notes]}")
    done()

# 2. Output PDF: complete, translated, no glyph placeholders.
out = report.get("output_pdf")
if not out or not Path(out).is_file():
    problems.append("no output PDF")
    done()
import pdfplumber
with pdfplumber.open(out) as pdf:
    pages = [page.extract_text() or "" for page in pdf.pages]
text = "\n".join(pages)
if "(cid:" in text:
    problems.append(f"unmapped glyph placeholders printed: {sorted(set(re.findall(r'[(]cid:[0-9]+[)]', text)))}")
if "Preemptiveš" not in "\n".join(pages[:2]):
    problems.append("title 'Preemptive Information Extraction ...' not on the first output pages")

# Source words from MuPDF with line-end hyphenation joined (pdfplumber glues
# this paper's words together); the app's own extraction covers ~98% of them.
import pymupdf
HYPHEN = re.compile(r"(?<=[a-z])-\n(?=[a-z])")
src_pdf = Path(report.get("pdf") or Path(__file__).with_name("naacl06-shinyama.pdf"))
with pymupdf.open(str(src_pdf)) as doc:
    src = HYPHEN.sub("", "\n".join(page.get_text() for page in doc))
src_words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", src)}
out_words = {w[:-1].lower() for w in re.findall(r"[A-Za-z]{2,}š", HYPHEN.sub("", text))}
latin = re.findall(r"[A-Za-z]{4,}š?", text)
if src_words:
    covered = len(src_words & out_words) / len(src_words)
    if covered < 0.9:
        missing = sorted(src_words - out_words)[:25]
        problems.append(f"only {covered:.0%} of source words translated in output (missing e.g. {missing})")
if latin:
    marked = sum(w.endswith("š") for w in latin) / len(latin)
    if marked < 0.85:
        problems.append(f"only {marked:.0%} of Latin words translated")
done()
