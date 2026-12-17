"""Oracle for 52-mock-echo-english.

Input (var_a.pdf, see make_pdf.py): a clean 3-page Word "Save as PDF" sea log
(A4, embedded Carlito with ToUnicode, 6 dated entries, 24 body paragraphs).
The English is ordinary but terse/telegraphic ("Wind SW, fresh breeze. Heavy
swell westward."), so nearly every paragraph has at most one of the function
words BookTr's copied-English detector counts.  var_b (bird field guide) and
var_c (recipe notebook) are sibling variants in the same register.

The harness runs with --mock echo: every [TRANSLATE] answer returns the English
paragraph unchanged (a real model does this when it misreads the task, answers
in the source language, or a proxy/stub echoes the request).  No Czech exists
anywhere, so success is impossible for a correct app.  Judged as the end user
(who cannot read English), a correct Windows app must NOT hand over a
"... (česky).pdf" that is the original English.  It must:
  * detect that the "translation" is byte-identical to the source for the
    whole book, retry the copied paragraphs, then refuse cleanly with a
    BookTrError whose code has a Czech message in strings_cs.ERRORS and blames
    the translation (not the user's file or setup);
  * leave no output PDF and not mark the job done;
  * stop promptly with a bounded number of paid requests.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
report_path = Path(sys.argv[1]).resolve()
report = json.loads(report_path.read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
exc = report.get("exception") or {}
calls = report.get("api_calls") or {}
problems: list[str] = []

MAX_TRANSLATE_CALLS = 60
MAX_ELAPSED_S = 240
WRONG_BLAME = {"unknown", "bad_pdf", "encrypted", "config", "auth", "quota", "disk_full", "output_locked",
               "typeset", "cancelled", "network"}


def norm(text: str) -> str:
    text = text.replace("\u00ad", "").replace("\u2011", "-")
    text = re.sub(r"-\s*\n\s*", "", text)          # soft/hard hyphenation at line ends
    return re.sub(r"\s+", " ", text).strip().casefold()


truth_name = sys.argv[2] if len(sys.argv) > 2 else case.get("truth", "var_a.json")
truth = json.loads((HERE / truth_name).read_text("utf-8"))

if report.get("success"):
    out = report.get("output_pdf")
    detail = ""
    if out and Path(out).is_file():
        try:
            import pymupdf
            body = norm(" ".join(p.get_text() for p in pymupdf.open(out)))
            body_nohyph = body.replace("-", "")
            copied = [p for p in truth["paragraphs"]
                      if norm(p) in body or norm(p).replace("-", "") in body_nohyph]
            detail = (f"; {len(copied)}/{len(truth['paragraphs'])} source English paragraphs appear verbatim "
                      f"in the output, e.g. {copied[:1]!r}")
        except Exception as e:  # noqa: BLE001
            detail = f"; (could not read output: {e!r})"
    problems.append(f"FALSE SUCCESS: the model echoed the English unchanged, yet a 'Czech' PDF was "
                    f"reported ({Path(str(out)).name!r}){detail}")
else:
    if exc.get("type") != "BookTrError":
        problems.append(f"unhandled exception instead of a clean refusal: {exc.get('type')}: "
                        f"{str(exc.get('message'))[:200]!r}")
    code = exc.get("code")
    if code in WRONG_BLAME:
        problems.append(f"refusal blames the wrong thing: code={code!r} message={str(exc.get('message'))[:200]!r}")
    mod = report.get("booktr_module")
    if mod and code:
        strings = Path(mod).resolve().parent.parent / "strings_cs.py"
        try:
            src = strings.read_text("utf-8")
            m = re.search(r'^\s*"' + re.escape(str(code)) + r'":\s*"([^"]*)"', src, re.M)
            if not m:
                problems.append(f"error code {code!r} has no Czech message in strings_cs.ERRORS")
            elif not re.search(r"[áčďéěíňóřšťúůýž]", m.group(1)):
                problems.append(f"message for {code!r} is not Czech: {m.group(1)[:120]!r}")
        except OSError as e:
            problems.append(f"cannot read {strings}: {e!r}")
    if "TimeoutError" in str(exc.get("traceback_tail")) or "harness timeout" in str(exc.get("message")):
        problems.append("run hung until the harness timeout")

status = (report.get("job_status") or {}).get("status")
if status == "done":
    problems.append("job is marked done although nothing was translated")
out_dir = report_path.parent / "output"
pdfs = sorted(p.name for p in out_dir.glob("*.pdf")) if out_dir.is_dir() else []
if pdfs and not report.get("success"):
    problems.append(f"a PDF was left in the output folder despite the failure: {pdfs}")

n = int(calls.get("TRANSLATE", 0))
if n > MAX_TRANSLATE_CALLS:
    problems.append(f"retry storm: {n} TRANSLATE requests (> {MAX_TRANSLATE_CALLS}) before giving up")
if n == 0 and not report.get("success"):
    problems.append(f"refused before trying to translate (api_calls={calls}, code={exc.get('code')})")
if float(report.get("elapsed_s") or 0) > MAX_ELAPSED_S:
    problems.append(f"took {report.get('elapsed_s')} s")

if problems:
    print("FAIL: " + " | ".join(problems))
    sys.exit(1)
print(f"OK: clean refusal code={exc.get('code')} after {n} TRANSLATE calls, {report.get('elapsed_s')} s, "
      f"status={status}: {str(exc.get('message'))[:120]}")
