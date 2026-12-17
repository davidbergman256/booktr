"""Oracle for 45-portfolio-attachments (run: toolsvenv/bin/python check.py report.json).

Input: a PDF whose visible page(s) are only a wrapper (interlibrary-loan cover
sheet / Acrobat "open this PDF portfolio" placeholder / blank portfolio page)
while the real book, a 4-page digital English PDF, is an embedded file
attachment (see make_pdf.py, truth.json). Judged as the end user, a correct
app either
  (a) translates the embedded book: success, and the output contains the
      book title, the three chapter headings and every one of the 12 body
      paragraphs translated (pseudo mock: "CZ: " + words suffixed "š"); the
      wrapper text may or may not also be printed; no invented OCR text; or
  (b) refuses cleanly: BookTrError with a specific code (not unknown /
      typeset / validation), and the job is not left 'running' (a refusal that
      no retry can fix must not be re-offered on every app start).
Producing a "successful" Czech PDF of just the cover sheet is a false success.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BAD_CODES = {"unknown", "typeset", "validation", "auth", "quota", "config", "cancelled", None}


def norm(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("š", "")
    text = re.sub(r"CZ:\s*", " ", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,:;!?'])", r"\1", text)
    return text.strip().lower()


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    truth = json.loads((HERE / "truth.json").read_text("utf-8"))
    status = (report.get("job_status") or {}).get("status")
    if not report.get("success"):
        exc = report.get("exception") or {}
        if exc.get("type") != "BookTrError" or exc.get("code") in BAD_CODES:
            print(f"FAIL: unclean refusal: {exc.get('type')} {exc.get('code')} {exc.get('message', '')[:300]}")
            return 1
        if status == "running":
            print(f"FAIL: refused ({exc.get('code')}: {exc.get('detail', '')[:200]}) but job left status 'running' "
                  "so the app re-offers this unprocessable book on every start")
            return 1
        print(f"OK: clean refusal {exc.get('code')}: {exc.get('detail', '')[:200]} (job status {status})")
        return 0

    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    raw = "\n".join(page.get_text() for page in doc)
    text = norm(raw)
    problems: list[str] = []
    if "recovered by ocr" in text or "scanned paragraph" in text:
        problems.append("invented OCR text printed")
    missing = []
    for para in truth["paragraphs"]:
        words = norm(para).split()
        head, tail = " ".join(words[:6]), " ".join(words[-6:])
        if head not in text or tail not in text:
            missing.append(para[:60])
    if missing:
        problems.append(f"{len(missing)}/{len(truth['paragraphs'])} body paragraphs of the attached book missing "
                        f"from the output, e.g. {missing[:2]}")
    for heading in [truth["title"], *truth["chapters"]]:
        if norm(heading) not in text:
            problems.append(f"heading {heading!r} of the attached book missing")
    translated = len(re.findall(r"CZ:", raw))
    if translated < len(truth["paragraphs"]):
        problems.append(f"only {translated} translated entries for {len(truth['paragraphs'])} book paragraphs")
    if problems:
        print(f"FAIL: false success ({doc.page_count}-page output; output text starts "
              f"{raw[:160]!r}; api_calls={report.get('api_calls')}):")
        for p in problems:
            print("  -", p)
        return 1
    print(f"OK: attached book translated ({doc.page_count} pages, {translated} CZ entries)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
