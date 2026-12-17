"""Oracle for 53-mock-http400.

Input (var_b.pdf, see make_pdf.py): a 2-page English academic article
(two columns, captioned figure, Greek/Hebrew/Arabic glosses) re-printed through
"Microsoft Print to PDF" as an image-only scan of 24 JPEG tiles per page: the
issue #2 input class.  The harness runs with --mock http400: EVERY API call
fails with openai.BadRequestError, HTTP 400, body
{"error": {"code": "invalid_value", "message": "Invalid request"}} and response
header x-request-id: req_mock400.  (var_a = digital text version, fails at the
first TRANSLATE call; var_c = page 1 digital + page 2 scan.)

Nothing can be translated, so success is impossible.  Issue #2 ("Track the
separately reported HTTP 400 ... Capture endpoint/stage, HTTP status, provider
error code and request ID where available, without logging API keys or source
content") sets the bar.  A correct Windows app, judged as the end user and as
the helper who reads the diagnostics:
  * clean refusal: BookTrError, no PDF written, job not "done", no final.json;
  * the code blames the translation service's refusal (e.g. "request"), has a
    Czech message, and is not the catch-all "unknown" (whose Czech text tells
    the user to restart the program and offers only "Zavřít") nor a wrong
    cause (bad_pdf / network / auth / quota / ...);
  * the diagnostics the app keeps (BookTrError.detail/message, or a diagnostics
    / error file in the job folder) name the stage, HTTP status 400, provider
    error code "invalid_value" and request id "req_mock400";
  * those diagnostics contain no API key/Authorization header and no source
    content (article text, prompts, base64 page images);
  * HTTP 400 is not retryable: few requests, fast stop (no backoff storm).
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
job_status = report.get("job_status") or {}
problems: list[str] = []

MAX_CALLS = 12          # 2 pages in flight; a 400 must not be retried with backoff
MAX_ELAPSED_S = 90
WRONG_BLAME = {"unknown", "bad_pdf", "encrypted", "network", "auth", "quota", "disk_full", "output_locked",
               "typeset", "cancelled", "truncated", "validation", "config", "model",
               "audio_config", "audio_payment", "audio_uncertain", "audio_incomplete"}
SOURCE_SNIPPETS = ["Levantine", "Aleppo", "Iskenderun", "Famagusta", "Hartwell", "periplus", "περίπλους",
                   "Transcribe source page", "PARAGRAPHS_JSON", "data:image", "base64,"]
SECRET_PATTERNS = [r"\bsk-[A-Za-z0-9_-]{6,}", r"(?i)\bBearer\s+\S", r"(?i)authorization\s*[:=]",
                   r"(?i)api_key\s*[:=]"]

# ---- 1. no success, nothing left behind -------------------------------------------------------
if report.get("success"):
    problems.append(f"FALSE SUCCESS although every API call returned HTTP 400: output={report.get('output_pdf')!r}")
if job_status.get("status") == "done":
    problems.append("job is marked done although every API call failed")
if report.get("final_entries"):
    problems.append(f"final.json written with {report['final_entries']} entries")
out_dir = report_path.parent / "output"
pdfs = sorted(p.name for p in out_dir.glob("*.pdf")) if out_dir.is_dir() else []
if pdfs:
    problems.append(f"a PDF was left in the output folder: {pdfs}")

# ---- 2. clean, correctly blamed, Czech refusal --------------------------------------------------
code = exc.get("code")
if not report.get("success"):
    if exc.get("type") != "BookTrError":
        problems.append(f"unhandled exception instead of a clean refusal: {exc.get('type')}: "
                        f"{str(exc.get('message'))[:200]!r}")
    if "TimeoutError" in str(exc.get("traceback_tail")) or "harness timeout" in str(exc.get("message")):
        problems.append("run hung until the harness timeout")
    if code in WRONG_BLAME:
        problems.append(f"refusal uses the wrong category code={code!r} (HTTP 400 is a request the service "
                        f"refused; 'unknown' shows 'restart the program' + only 'Zavřít')")
    mod = report.get("booktr_module")
    if mod:
        strings = Path(mod).resolve().parent.parent / "strings_cs.py"
        try:
            m = re.search(r'^\s*"' + re.escape(str(code)) + r'":\s*"([^"]*)"', strings.read_text("utf-8"), re.M)
            if not m:
                problems.append(f"error code {code!r} has no Czech message in strings_cs.ERRORS")
            elif not re.search(r"[áčďéěíňóřšťúůýž]", m.group(1)):
                problems.append(f"message for {code!r} is not Czech: {m.group(1)[:120]!r}")
        except OSError as e:
            problems.append(f"cannot read {strings}: {e!r}")

# ---- 3. diagnostics: stage, status, provider code, request id; no key/content -----------------
diag_parts = [str(exc.get("detail") or ""), str(exc.get("message") or "")]
diag_files = []
job_dir = report.get("job_dir")
if job_dir and Path(job_dir).is_dir():
    for p in sorted(Path(job_dir).rglob("*")):
        if p.is_file() and re.search(r"(?i)diag|error|failure|incident", p.name) and p.stat().st_size < 1_000_000:
            try:
                diag_parts.append(p.read_text("utf-8", errors="replace"))
                diag_files.append(p.name)
            except OSError:
                pass
diag = "\n".join(diag_parts)
if not report.get("success"):
    missing = []
    if not re.search(r"\b400\b", diag):
        missing.append("HTTP status 400")
    if "invalid_value" not in diag:
        missing.append("provider error code 'invalid_value'")
    if "req_mock400" not in diag:
        missing.append("request id 'req_mock400'")
    stage_tokens = {str(job_status.get("stage") or "").lower()} | {t.lower() for t in calls}
    stage_tokens.discard("")
    if not any(re.search(r"(?i)\b" + re.escape(t) + r"\b", diag) for t in stage_tokens):
        missing.append(f"stage (one of {sorted(stage_tokens)})")
    if missing:
        problems.append(f"diagnostics lack {', '.join(missing)}: detail={str(exc.get('detail'))[:200]!r} "
                        f"diag_files={diag_files}")
    leaked = [s for s in SOURCE_SNIPPETS if s in diag]
    if leaked:
        problems.append(f"diagnostics contain source content/prompt: {leaked}")
    secrets = [pat for pat in SECRET_PATTERNS if re.search(pat, diag)]
    if secrets:
        problems.append(f"diagnostics contain credential-like text: {secrets}")
    if len(exc.get("detail") or "") > 2000:
        problems.append(f"error detail is {len(exc['detail'])} chars (content dump?)")

# ---- 4. no retry storm --------------------------------------------------------------------------
n = sum(int(v) for v in calls.values())
if n > MAX_CALLS:
    problems.append(f"{n} API requests ({calls}) despite non-retryable HTTP 400")
if n == 0 and not report.get("success"):
    problems.append(f"refused before any API call (code={code})")
if float(report.get("elapsed_s") or 0) > MAX_ELAPSED_S:
    problems.append(f"took {report.get('elapsed_s')} s (backoff on a non-retryable 400?)")

if problems:
    print("FAIL: " + " | ".join(problems))
    sys.exit(1)
print(f"OK: clean refusal code={code} after {n} API calls in {report.get('elapsed_s')} s; "
      f"detail={str(exc.get('detail'))[:200]!r}")
