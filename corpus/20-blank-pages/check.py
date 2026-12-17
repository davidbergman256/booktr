"""Oracle for 20-blank-pages (run with --mock pseudo --ocr-truth ocr_blank_truth.json).

Every variant is a PDF with nothing to translate (see make_pdfs.py):
  a_zero_content.pdf        Print-to-PDF of an empty document: pages without /Contents or with an empty stream.
  b_word_page_numbers.pdf   Word export of 6 empty pages: only a centred footer page number "1".."6".
  c_scanner_noise.pdf       5 scanned blank sheets (paper grain, dust, binding shadow, a lone handwritten
                            "17"); the scanner OCR left an invisible layer of stray ". ' , ~ -" specks.
                            ocr_blank_truth.json makes the OCR mock answer like a real model on a blank
                            page: {"blocks": [], ...} (the prompt says "An empty page has empty arrays").
  d_word_page_x_of_y.pdf    Word export of an empty 2-page document with the "Page X of Y" footer.
  e_thesis_roman_mirror.pdf (case PDF) Word thesis front matter, 4 empty pages, lowercase roman folios
                            i/ii/iii/iv in alternating outside footer corners.

A correct Windows app refuses every one cleanly, judged as the end user:
  - no success and no output PDF (a "Czech book" of page numbers / footers / specks is a false success);
  - BookTrError with a real code (not 'unknown') that has a Czech message;
  - no paid translation of nothing (no TRANSLATE/REVIEW calls; OCR of the scanned pages and a language
    probe are tolerated);
  - the job is not left 'running': a blank PDF cannot become readable, and a 'running' job is re-offered
    as "Minule jsme nedokončili překlad knihy ... Pokračovat?" on every app start, failing again each time.
"""
import importlib.util
import json
import sys
from pathlib import Path

ALLOWED_CALLS = {"OCR", "LANG"}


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
    return mod.ERRORS.get(code)


def output_text(path):
    try:
        import pymupdf
        doc = pymupdf.open(path)
        return " | ".join(page.get_text().strip().replace("\n", " / ") for page in doc)[:300], len(doc)
    except Exception as exc:  # pragma: no cover - diagnostics only
        return f"<unreadable: {exc}>", 0


def check(report):
    problems = []
    out = report.get("output_pdf")
    if report.get("success"):
        text, pages = output_text(out) if out and Path(out).is_file() else ("<missing>", 0)
        book = report.get("book") or {}
        return [f"false success on a PDF with no text to translate: wrote a {pages}-page 'Czech book' "
                f"({book.get('chapters')} chapters, {book.get('paragraphs')} paragraphs) whose whole content is "
                f"page furniture: {text!r}"]
    if out and Path(out).exists():
        problems.append(f"an output PDF was written although the job failed: {out}")
    calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v and k not in ALLOWED_CALLS}
    if calls:
        problems.append(f"paid API calls translating nothing: {calls}")
    exc = report.get("exception") or {}
    if exc.get("type") != "BookTrError":
        return problems + [f"not a clean refusal: exception {exc.get('type')!r} ({exc.get('message')!r}) "
                           f"{(exc.get('traceback_tail') or '')[-300:]}"]
    code = exc.get("code")
    if code in (None, "unknown"):
        problems.append(f"refusal code {code!r} gives the generic 'something went wrong' screen")
    else:
        text = czech_message(report, code)
        if text is not None and not text.strip():
            problems.append(f"error code {code!r} has no Czech message")
    status = (report.get("job_status") or {}).get("status")
    if status == "running":
        problems.append(f"refused job left 'running' (code {code!r}, detail {exc.get('detail')!r}): a PDF with no "
                        f"text is offered for resuming on every app start and fails the same way each time")
    return problems


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    name = Path(report.get("pdf") or "").name
    problems = check(report)
    if problems:
        for p in problems:
            print(f"FAIL ({name}):", p)
        sys.exit(1)
    print(f"OK ({name}): clean refusal of a PDF with nothing to translate")


if __name__ == "__main__":
    main()
