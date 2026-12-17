"""Oracle for FA14-xfa-please-wait-shell (primary: xfa-shell-heating-guide.pdf, make_pdf.py variant b).

Source: a dynamic XFA form saved by Adobe LiveCycle Designer (AcroForm /XFA packet array,
/NeedsRendering true, no AcroForm fields; PDFium reports FORMTYPE_XFA_FULL). Its one static
page holds only Adobe's placeholder "Please wait... If this message is not eventually
replaced by the proper contents of the document, your PDF viewer may not be able to display
this type of document ... Adobe Reader ... Linus Torvalds". The real document (a 4-page
"Winter Heating Assistance" guidance booklet with an application form; variant a: an
interlibrary-loan request form) exists only in the XFA template packet (draw <text> and
<exData text/html> rich text), with the filled answers in the datasets packet.

Correct behaviour, judged as the end user, is ONE of:
 (a) success with the real XFA content translated: every prose paragraph and heading of the
     template and every filled datasets value is present translated (pseudo mock -> Latin
     words end in "š"), and NONE of the viewer-placeholder text is in the book; or
 (b) a clean refusal: BookTrError with a non-generic, input-related code (e.g. bad_pdf or a
     dedicated XFA/unsupported code) so the Czech message tells her to pick another file;
     never an unhandled exception, never 'unknown' or a retry/network-type code.
Translating the "Please wait..." placeholder and reporting success is a false success.
Works for all variants (a, b, c). Run with --mock pseudo.
"""
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
source = Path(str(report.get("pdf") or (report.get("source") or {}).get("path") or "")).name

BAD_CODES = {"unknown", "network", "model", "request", "truncated", "validation", "cancelled", "auth",
             "quota", "config", "disk_full", "output_locked", "typeset", "encrypted",
             "audio_config", "audio_payment", "audio_uncertain", "audio_incomplete"}

if not report.get("success"):
    exc = report.get("exception") or {}
    if exc.get("type") != "BookTrError":
        print(f"FAIL: unhandled exception instead of a clean refusal: {exc.get('type')} "
              f"{str(exc.get('message'))[:200]} {str(exc.get('traceback_tail'))[-400:]}")
        sys.exit(1)
    if exc.get("code") in BAD_CODES:
        print(f"FAIL: refusal with an unhelpful category {exc.get('code')!r} "
              f"(detail={str(exc.get('detail'))[:200]}); expected bad_pdf or a dedicated XFA code")
        sys.exit(1)
    print(f"OK: clean refusal of a dynamic-XFA shell: code={exc.get('code')} detail={str(exc.get('detail'))[:200]}")
    sys.exit(0)

import pymupdf

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but output PDF missing:", out)
    sys.exit(1)
doc = pymupdf.open(out)
raw = "\n".join(page.get_text() for page in doc)
flat = re.sub(r"\xad\s*\n?|-\n", "", raw).replace("\n", " ")
text = flat.casefold()

PLACEHOLDER = {
    "'Please wait...'": r"please\S*\s+wait",
    "'eventually replaced'": r"eventually\S*\s+replaced",
    "'Adobe Reader'": r"adobe\S*\s+reader",
    "Adobe download URL": r"reader_download|acrreader",
    "trademark notice": r"torvalds",
}

if "ill-request" in source:
    CONTENT = {
        "title": ["interlibrary", "riverside"],
        "intro para1": ["journal", "microfilm", "catalogue"],
        "intro para2": ["telephone", "pickup"],
        "intro para3": ["postage", "cancel"],
        "privacy para1": ["ninety", "partner"],
        "privacy para2": ["librarian", "desk"],
        "value PatronName": ["ellison"],
        "value ItemTitle": ["lighthouses", "pacific"],
        "value ItemAuthor": ["whitcombe"],
        "value Notes": ["hardcover", "photocopy", "arena"],
    }
else:  # heating guide (variants b and c)
    CONTENT = {
        "title": ["winter", "heating", "assistance"],
        "subtitle": ["caregivers", "volunteers"],
        "p1 para1": ["booklet", "regional"],
        "p1 para2": ["november", "credit"],
        "p1 para3": ["coal", "receipts"],
        "heading 'Who may apply'": ["who", "apply"],
        "p2 para1": ["lodgers", "landlord"],
        "p2 para2": ["pensions", "grants"],
        "p2 para3": ["seventy", "medical"],
        "heading 'What happens'": ["happens"],
        "p3 para1": ["caseworker", "thirty"],
        "p3 para2": ["refused", "sixty"],
        "p3 para3": ["maple", "confidential"],
        "declaration": ["declare", "supplier"],
        "value ApplicantName": ["pemberton"],
        "value Address": ["orchard", "millbrook"],
        "value Statement": ["oxygen", "concentrator", "boiler"],
    }

problems = []
leaked = [label for label, pattern in PLACEHOLDER.items() if re.search(pattern, text)]
if leaked:
    problems.append("viewer placeholder text was translated as the book: " + ", ".join(leaked))
missing = [label for label, words in CONTENT.items()
           if not all(re.search(rf"\b{re.escape(w)}š", text) for w in words)]
if missing:
    problems.append(f"{len(missing)}/{len(CONTENT)} pieces of the real XFA content missing/untranslated: "
                    + ", ".join(missing))

if problems:
    print("FAIL: false success on a dynamic-XFA 'Please wait' shell: " + " | ".join(problems))
    print("  output text head:", flat[:300])
    sys.exit(1)
print(f"OK: XFA content translated ({len(CONTENT)} pieces), no placeholder text")
sys.exit(0)
