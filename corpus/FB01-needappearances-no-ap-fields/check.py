"""Oracle for FB01-needappearances-no-ap-fields (primary: journal-needapp-xfa.pdf, make_pdf.py variant c).

Source: a 5-page digital English "guided reading journal" (native text layer) whose
answer boxes are AcroForm text fields filled by the reader. The AcroForm says
/NeedAppearances true and NO widget has an /AP stream, so the answers are not in any
content stream: they exist only as field values. In variant c the AcroForm also carries
a static XFA packet; its datasets hold all seven answers, and three widgets have an empty
/V (value only in the XFA datasets, as XFA data-merge tools write them). Answers contain
typographic punctuation, a Czech name (Dvořák) and a polytonic Greek word (ἀγάπη).
Adobe Reader shows every answer inside its printed frame.

Correct behaviour: success, with every native paragraph AND every filled answer
translated (pseudo mock -> Latin words end in "š"), each answer once, mixed-script
characters preserved, and no pictures: the source has no illustrations, so the printed
field frames (with or without the English answer drawn inside) must not be reprinted
as images. A clean refusal is NOT acceptable: the answers are plain text in the file.
Works for variants a/b too (mixed-script check only where the source has it).
Run with --mock pseudo.
"""
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
source = Path(str(report.get("pdf") or "")).name

if not report.get("success"):
    exc = report.get("exception") or {}
    print(f"FAIL: app did not succeed on a processable PDF: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail') or exc.get('message'))[:300]}")
    sys.exit(1)

import pymupdf

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but output PDF missing:", out)
    sys.exit(1)
doc = pymupdf.open(out)
raw = "\n".join(page.get_text() for page in doc)
flat = re.sub(r"\xad\s*\n?|-\n", "", raw).replace("\n", " ")
text = flat.casefold()

NATIVE = {
    "title page": ["lighthouse", "companion", "evenings"],
    "prepared-for label": ["prepared"],
    "ch1 heading": ["keeper"],
    "ch1 para1": ["cottage", "breakfast", "headland"],
    "ch1 para2": ["weather", "quarrels"],
    "question 1": ["garden", "start"],
    "question 2": ["description", "stayed"],
    "ch2 heading": ["mainland"],
    "ch2 para1": ["supply", "hesitation"],
    "ch2 para2": ["enamel", "almanac"],
    "question 3": ["letters", "opened"],
    "question 4": ["object", "keep"],
    "ch3 heading": ["storm"],
    "ch3 para1": ["lantern", "shingle", "kelp"],
    "ch3 para2": ["grief", "hope"],
    "question 5": ["relationship"],
    "closing heading": ["closing", "reflections"],
    "closing para": ["wrong", "answers"],
    "notes label": ["notes"],
}
# Filled answers: value only in /V (and/or XFA datasets); one unique keyword counted once.
ANSWERS = {
    "reader_name (/V)": (["holloway", "brigid"], "holloway"),
    "q1_answer": (["rosemary", "chaos"], "rosemary"),
    "q2_answer (/V)": (["grandmother", "shawl"], "grandmother"),
    "q3_answer": (["curtains", "envelopes", "bread"], "envelopes"),
    "q4_answer (/V)": (["pantry", "chain"], "pantry"),
    "q5_answer (/V)": (["tarpaulin", "harbour"], "tarpaulin"),
    "final_notes": (["lavender", "marigolds", "fence"], "marigolds"),
}


def present(words):
    return all(re.search(rf"\b{re.escape(w)}š", text) for w in words)


fail = []
missing_native = [label for label, words in NATIVE.items() if not present(words)]
if missing_native:
    fail.append(f"native paragraphs missing/untranslated: {missing_native}")
missing_answers = [label for label, (words, _) in ANSWERS.items() if not present(words)]
if missing_answers:
    fail.append(f"filled form answers missing/untranslated (field value never reached the book): {missing_answers}")
twice = [label for label, (_, key) in ANSWERS.items() if len(re.findall(rf"\b{key}", text)) > 1]
if twice:
    fail.append(f"answers printed more than once: {twice}")

if "kids" in source or "xfa" in source:
    for token in ("ἀγάπη", "Dvořák"):
        if token not in flat:
            near = re.search(r"\S*γάπη\S*", flat)
            fail.append(f"mixed-script word {token!r} not preserved"
                        + (f" (output has {near.group(0)!r})" if near else ""))

images = sum(len(page.get_images()) for page in doc)
if images:
    per_page = [len(page.get_images()) for page in doc]
    fail.append(f"output contains {images} raster images {per_page}; the source has no illustrations "
                "(form-field frames / English answer text reprinted as pictures)")
if len(doc) > 12:
    fail.append(f"output has {len(doc)} pages for a 5-page source")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print("OK: native prose and every filled form answer translated once, scripts preserved, no pictures")
