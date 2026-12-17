"""Oracle for 51-mock-empty-translation.

Input (var_c.pdf, see make_pdf.py): a clean 7-page Word "Save as PDF" booklet
(A4, embedded Carlito with ToUnicode, 6 chapters, 54 body paragraphs).  Nothing
about the PDF is hard.  The harness runs with --mock empty: every [TRANSLATE]
answer maps each requested ID to "" (a real model does this after a content
filter, a refusal or an exhausted reasoning budget).  Other tags (LANG,
STYLESHEET, REVIEW, HEADINGS) behave normally.

There is no Czech text anywhere, so success is impossible for a correct app:
any reported success (an output PDF with English, blank or missing paragraphs)
is a FALSE SUCCESS.  What a correct Windows app does, judged as the end user:
  * a clean refusal: BookTrError whose code has a Czech message in
    strings_cs.ERRORS and blames the translation, not the user's file or setup
    (not unknown / bad_pdf / encrypted / config / auth / disk_full / ...);
  * no output PDF written, no final.json, job not marked "done";
  * a bounded number of paid [TRANSLATE] requests before giving up (the
    bisecting retry may cost ~10 calls per in-flight chunk, but not an
    unbounded storm) and a prompt stop (no hang).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

report_path = Path(sys.argv[1]).resolve()
report = json.loads(report_path.read_text("utf-8"))
exc = report.get("exception") or {}
calls = report.get("api_calls") or {}
problems: list[str] = []

MAX_TRANSLATE_CALLS = 150      # observed 82 with 12 workers; anything far beyond is a retry storm
MAX_ELAPSED_S = 240
WRONG_BLAME = {"unknown", "bad_pdf", "encrypted", "config", "auth", "quota", "disk_full", "output_locked",
               "typeset", "cancelled", "network"}

if report.get("success"):
    problems.append(f"FALSE SUCCESS: the model returned only empty strings, yet an output PDF was reported "
                    f"({report.get('output_pdf')!r}); final_entries={report.get('final_entries')}")
    out = report.get("output_pdf")
    if out and Path(out).is_file():
        try:
            import pymupdf
            text = "".join(p.get_text() for p in pymupdf.open(out))
            problems.append(f"output text sample: {text[:200]!r}")
        except Exception as e:  # noqa: BLE001
            problems.append(f"(could not read output: {e!r})")
else:
    if exc.get("type") != "BookTrError":
        problems.append(f"unhandled exception instead of a clean refusal: {exc.get('type')}: "
                        f"{str(exc.get('message'))[:200]!r}")
    code = exc.get("code")
    if code in WRONG_BLAME:
        problems.append(f"refusal blames the wrong thing: code={code!r} message={str(exc.get('message'))[:200]!r}")
    # The code must have a Czech-facing message in the snapshot's strings_cs.ERRORS.
    mod = report.get("booktr_module")
    if mod:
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
if report.get("final_entries"):
    problems.append(f"final.json written with {report['final_entries']} entries from an all-empty model")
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
