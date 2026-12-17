"""Oracle for 16-encrypted-user-password (run with --mock pseudo).

Input: an ordinary 3-page English novel excerpt ("Microsoft Word" / Print-to-PDF metadata) that was
saved with an OPEN (user) password, the way Word's "Encrypt with password", Acrobat or a library
e-book does it. Variants: a_aes256.pdf (AES-256, R6, the case PDF), b_rc4_128.pdf (RC4-128, R3),
c_aes128_plainmeta.pdf (AES-128, R4, /EncryptMetadata false so the XMP title is readable).
Without the password nothing on the pages can be read, and the harness cannot type one, so the
only acceptable outcome is a clean, honest refusal judged from the end user's seat:

  * no false success and no output PDF;
  * no paid work: zero OCR/TRANSLATE/... API calls for a file whose pages cannot be opened;
  * a BookTrError (never an unhandled exception / categorized "unknown");
  * the Czech message the user actually sees (strings_cs.ERRORS[code] of the tested snapshot)
    says the book is locked with a password ("heslo"/"heslem"/"chráněn"); the generic bad_pdf
    text "Tento soubor se nepodařilo přečíst. Zkuste prosím jiný soubor" makes a perfectly good
    book look broken and gives her nothing to tell her helper;
  * the refused job must not remain a resumable "running" book: otherwise every launch greets the
    user with "Navážeme tam, kde jsme skončili ... Pokračovat" for a file that can never succeed.
"""
import importlib.util
import json
import sys
from pathlib import Path

PASSWORD_WORDS = ("hesl", "chráněn", "zamčen", "zaheslován")


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


def czech_message(report, code):
    module = report.get("booktr_module")
    if not module:
        return None
    strings = Path(module).resolve().parents[1] / "strings_cs.py"
    if not strings.is_file():
        return None
    spec = importlib.util.spec_from_file_location("_booktr_strings_cs", strings)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ERRORS.get(code), mod.ERROR_ACTIONS.get(code)


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    problems = []
    if report.get("success"):
        fail("reported success for a PDF that cannot be opened without its password (false success)")
    out = report.get("output_pdf")
    if out and Path(out).exists():
        problems.append(f"an output PDF was written for an unreadable source: {out}")
    calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v}
    if calls:
        problems.append(f"paid API calls were made for a locked PDF: {calls}")
    exc = report.get("exception") or {}
    if exc.get("type") != "BookTrError":
        fail(f"not a clean refusal: exception type {exc.get('type')!r} ({exc.get('message')!r})")
    code = exc.get("code")
    if code in (None, "unknown"):
        problems.append(f"refusal code {code!r} gives the generic 'something went wrong' screen")
    found = czech_message(report, code)
    if found is None:
        problems.append("cannot locate the snapshot's strings_cs.py to read the user-facing message")
    else:
        text, action = found
        if not text:
            problems.append(f"error code {code!r} has no Czech message")
        elif not any(w in text.lower() for w in PASSWORD_WORDS):
            problems.append(f"user-facing message for code {code!r} does not say the PDF is password-protected: "
                            f"{text!r} (action {action!r})")
    status = (report.get("job_status") or {}).get("status")
    if status == "running":
        problems.append("refused job is left with status 'running' and its source.pdf, so state.list_unfinished() "
                        "offers it again ('Navážeme tam, kde jsme skončili' -> Pokračovat) on every app start")
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print(f"OK: clean refusal {code!r} mentioning the password, no API calls, no output, job not resumable")


if __name__ == "__main__":
    main()
