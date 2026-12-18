"""Oracle for OB02-pdfjs-xfa-forms (issue14130.pdf from mozilla/pdf.js test/pdfs).

Source: a dynamic XFA form saved by Adobe LiveCycle Designer 11.0 (Creator/Producer
"Adobe LiveCycle Designer 11.0", AcroForm /XFA packet array, /NeedsRendering true, PDFium
FORMTYPE_XFA_FULL). Its single static page is Adobe's OTHER stock placeholder (not the
"Please wait... eventually replaced" one): "The document you are trying to load requires
Adobe Reader 8 or higher. You may not have the Adobe Reader installed or your viewing
environment may not be properly configured to use Adobe Reader. For information on how to
install Adobe Reader and configure your viewing environment please see
http://www.adobe.com/go/pdf_forms_configure." The real document lives only in the XFA
template (one draw "nomin - You should not see this" inside a subform with occur min=0,
so Adobe Reader shows essentially nothing).

Correct behaviour, judged as the end user, is ONE of:
 (a) a clean refusal: BookTrError with an input-related code (ideally the dedicated
     'xfa_form' code, bad_pdf also acceptable) so the Czech message tells her to pick or
     print another file; never an unhandled exception, never a generic/retry-type code; or
 (b) success with the XFA content rendered and translated, which must contain NONE of the
     viewer-placeholder text (and must contain translated template text, pseudo mock -> "š").
Translating the "requires Adobe Reader 8 or higher" placeholder and reporting a finished
Czech book is a false success. Run with --mock pseudo.
"""
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))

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
              f"(detail={str(exc.get('detail'))[:200]}); expected xfa_form or bad_pdf")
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
    "'requires Adobe Reader 8 or higher'": r"requires\S*\s+adobe\S*\s+reader",
    "'Adobe Reader installed'": r"reader\S*\s+installed",
    "'viewing environment'": r"viewing\S*\s+environment",
    "'properly configured'": r"properly\S*\s+configured",
    "Adobe forms-configure URL": r"pdf_forms_configure|adobe\S*\.com",
}
problems = []
leaked = [label for label, pattern in PLACEHOLDER.items() if re.search(pattern, text)]
if leaked:
    problems.append("Adobe viewer placeholder text was translated as the book: " + ", ".join(leaked))
if not re.search(r"\b(should|see)š", text):
    problems.append("no translated XFA template text in the book")
if problems:
    print("FAIL: false success on a dynamic-XFA 'requires Adobe Reader 8' shell: " + " | ".join(problems))
    print("  output text head:", flat[:300])
    sys.exit(1)
print("OK: XFA content translated, no placeholder text")
sys.exit(0)
