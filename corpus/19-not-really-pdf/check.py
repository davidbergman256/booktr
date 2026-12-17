"""Oracle for 19-not-really-pdf (run with --mock pseudo).

Files a Windows user picks as "book.pdf" that are not (only) a PDF. See make_pdfs.py.

Recoverable variants - the complete, valid book PDF is inside, after a junk prefix:
  a_php_warning_prefix.pdf (case PDF): ~2 KB of PHP "<b>Deprecated</b>/<b>Warning</b>" HTML that a
      library website's download script printed before streaming the file. %PDF starts at byte 2076,
      past PDFium's 1024-byte header window, so PDFium says "Data format error"; pdfplumber/pdfminer
      (already used by BookTr), qpdf/pikepdf, MuPDF/SumatraPDF and pdf.js all open the 3-page book.
  b_mime_prefix.pdf: ~280 bytes of MIME part headers before %PDF (within 1 KB).
  For these a correct app strips the junk and produces the whole Czech book: success, every body
  paragraph translated (pseudo mock: "CZ: ..." with "š"-suffixed words) in all three chapters, the
  title and chapter headings, the one illustration exactly once and intact, and none of the HTML/PHP
  junk printed in the book.

Genuinely unprocessable variants - no PDF inside at all:
  c_html_download_page.pdf (Google-Drive-style "download anyway" HTML page), d_docx_renamed.pdf
  (a Word .docx), e_zero_bytes.pdf (empty file). A correct app refuses cleanly: BookTrError with a
  real code (not 'unknown'), a Czech message, no output PDF, no paid API calls, and the job is not
  left 'running' (would be re-offered as "Pokračovat" on every start).
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

PARAS = [
    "The house at the end of Willow Lane had been empty for eleven winters before the Hartley family arrived with their two trunks and a cat that refused to leave its basket.",
    "Margaret walked through the cold rooms slowly, touching the faded wallpaper as if it could tell her who had lived there before and why they had gone away so suddenly.",
    "Her husband, Thomas, was more practical. He counted the broken windows, measured the chimney, and wrote long lists of repairs in a small notebook he kept in his coat pocket.",
    "By the first evening they had lit a fire in the kitchen stove, and the smell of wood smoke filled the narrow hallway like a promise that the house might yet become a home.",
    "In the morning the children discovered the garden, which was wild and overgrown, with apple trees bent low under the weight of fruit that nobody had picked for years.",
]
HEADINGS = ["The House on Willow Lane", "Chapter One", "Chapter Two", "Chapter Three"]
JUNK = ("Deprecated", "Warning", "Streamer", "download.php", "<br", "Content-Type", "Content-Disposition",
        "X-Attachment", "_Part_", "headers already sent", "/var/www")
REFUSE = ("c_", "d_", "e_")


def squash(text):
    """Pseudo-mock output -> comparable source text: drop the 'š' marks, CZ: prefixes, spaces, hyphens."""
    text = text.replace("š", "").replace("CZ:", "")
    return re.sub(r"[\s\u00ad\-‐]+", "", text)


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


def check_refusal(report):
    problems = []
    if report.get("success"):
        return [f"reported success for a file with no PDF inside (false success): {report.get('output_pdf')}"]
    out = report.get("output_pdf")
    if out and Path(out).exists():
        problems.append(f"an output PDF was written for a non-PDF source: {out}")
    calls = {k: v for k, v in (report.get("api_calls") or {}).items() if v}
    if calls:
        problems.append(f"paid API calls were made for a non-PDF file: {calls}")
    exc = report.get("exception") or {}
    if exc.get("type") != "BookTrError":
        return problems + [f"not a clean refusal: exception {exc.get('type')!r} ({exc.get('message')!r})"]
    code = exc.get("code")
    if code in (None, "unknown"):
        problems.append(f"refusal code {code!r} gives the generic 'something went wrong' screen")
    else:
        text = czech_message(report, code)
        if text is not None and not text.strip():
            problems.append(f"error code {code!r} has no Czech message")
    status = (report.get("job_status") or {}).get("status")
    if status == "running":
        problems.append("refused job left 'running': it would be re-offered as resumable on every app start")
    return problems


def check_book(report):
    exc = report.get("exception") or {}
    if not report.get("success"):
        return [f"refused a complete, intact book PDF that only has junk bytes before its %PDF header: "
                f"{exc.get('type')} code={exc.get('code')!r} detail={exc.get('detail')!r} "
                f"(pdfplumber/pikepdf/MuPDF read all 3 pages; the user only sees 'Tento soubor se "
                f"nepodařilo přečíst' for her book)"]
    problems = []
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        return [f"success reported but no output PDF at {out!r}"]
    import pymupdf
    doc = pymupdf.open(out)
    texts = [page.get_text() for page in doc]
    full = "\n".join(texts)
    flat = squash(full)
    for i, para in enumerate(PARAS):
        n = flat.count(squash(para))
        if n != 3:
            problems.append(f"source paragraph {i + 1} ({para[:40]!r}...) appears {n}x in the output, expected 3x "
                            f"(once per chapter)")
    for head in HEADINGS:
        if squash(head) not in flat:
            problems.append(f"heading {head!r} missing from the output")
    cz = len(re.findall(r"CZ:", full))
    if cz < 3 * len(PARAS):
        problems.append(f"only {cz} translated ('CZ:') blocks in the output, expected >= {3 * len(PARAS)}")
    # The title page may print the title BookTr derives from the file name (here
    # "a php warning prefix"); that is the user's own name for the book, not junk.
    stem = squash(Path(report.get("pdf") or "").stem.replace("_", " ")).lower()
    body = "\n".join(line for line in full.splitlines() if squash(line).lower() != stem)
    for junk in JUNK:
        if junk.lower() in body.lower():
            problems.append(f"junk from before the %PDF header ({junk!r}) was printed in the Czech book")
    images = []
    for pno, page in enumerate(doc):
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if (x1 - x0) > 20 and (y1 - y0) > 20:
                images.append((pno, x1 - x0, y1 - y0))
    if len(images) != 1:
        problems.append(f"expected the illustration exactly once, found {len(images)} images: {images}")
    else:
        _, w, h = images[0]
        if not 1.3 < w / h < 1.9:
            problems.append(f"illustration distorted/cropped: displayed {w:.0f}x{h:.0f} (source aspect 1.6)")
    return problems


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    name = Path(report.get("pdf") or "").name
    refuse = name.startswith(REFUSE)
    problems = check_refusal(report) if refuse else check_book(report)
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print(f"OK ({name}): " + ("clean refusal" if refuse else "complete Czech book from the PDF behind the junk"))


if __name__ == "__main__":
    main()
