"""Oracle for FB03-covered-fake-redaction.

Input (var_d.pdf, see make_pdf.py): a 5-page Word-made English family memoir
("The Orchard Letters") that a relative "redacted" the way ordinary Windows
users do -- by drawing over the text, not removing it. Every viewer (Edge,
Acrobat, PDFium, MuPDF) shows:
  * page 2: a name blacked out with a thick Edge "Draw" pen stroke (/Ink
    annotation with an appearance stream);
  * page 3: a name under a black Word "Rectangle: Rounded Corners" shape
    (Bezier path) and a whole paragraph under a yellow rounded "sticky note"
    shape whose own live text reads "Paragraph withheld at the family's
    request.";
  * page 4: a name under a black picture pasted in front of the text;
  * page 5: a full-page scan (an "Afterword") pasted over the page's old
    draft text layer.
The text layer still contains the covered names, the covered paragraph and
the old draft.

A correct app translates what the reader sees. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word suffixed "š"; OCR returns
"Scanned paragraph number N recovered by OCR."):
  1. the run succeeds (it is an ordinary readable book) with job status done;
  2. no covered string (names, withheld paragraph, old draft) reaches the
     manuscript (job_dir/book.json) or the output PDF;
  3. every visible text run (paragraph pieces between the black bars,
     headings, title page) is present contiguously and in reading order;
  4. >= 97 % of output words are words the reader can see (visible source,
     the sticky note's own text, OCR mock text) -- no letter salad from the
     note text interleaved with the covered paragraph;
  5. the scanned Afterword page is OCR'd (mock OCR text present), not lost;
  6. covers are not reprinted as pictures: no output image is mostly black
     (a floating redaction bar) or mostly sticky-note yellow (the Word note
     shape cropped with its English text left untranslated). The note's text
     may be translated as text or dropped.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
truth = json.loads((HERE / case["truth"]).read_text("utf-8"))
problems: list[str] = []

OCR_MOCK = "Scanned paragraph number recovered by OCR Second scanned paragraph"
HIDDEN_WORDS = ["Quillfeather", "Vanterpool", "Abernathy", "Cornelius", "Thaddeus", "Ambrose",
                "zeppelin", "Kesterwick", "Brindlecombe", "quartermaster", "fortune",
                "Pettigrew", "Grimsditch", "Ollerenshaw", "probate", "Rosalind"]


def clean(s: str) -> str:
    s = re.sub(r"\[\[(?:FN|REF):[\w.-]+\]\]", "", s)
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    s = re.sub(r"[\u00ad-]\s*\n\s*", "", s)  # line-end hyphenation
    return unicodedata.normalize("NFKC", s.replace("\u00ad", ""))


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[a-z]+", clean(s).casefold())


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")
elif (report.get("job_status") or {}).get("status") != "done":
    problems.append(f"job status is {(report.get('job_status') or {}).get('status')!r}, not done")

out_pdf = report.get("output_pdf")
out_text = ""
images: list[tuple[int, float, float]] = []  # page, black share, yellow share
if report.get("success") and out_pdf and Path(out_pdf).is_file():
    import pymupdf

    doc = pymupdf.open(out_pdf)
    out_text = "\n".join(page.get_text() for page in doc)
    for pno, page in enumerate(doc):
        for info in page.get_images(full=True):
            try:
                pix = pymupdf.Pixmap(doc, info[0])
                if pix.n - pix.alpha < 3:
                    pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
                if pix.alpha:
                    pix = pymupdf.Pixmap(pix, 0)
            except Exception as e:  # noqa: BLE001
                problems.append(f"output image on page {pno + 1} unreadable: {e}")
                continue
            data, n, total = pix.samples, pix.n, pix.width * pix.height
            step = max(1, total // 40000)
            black = yellow = seen = 0
            for i in range(0, total, step):
                r, g, b = data[i * n], data[i * n + 1], data[i * n + 2]
                seen += 1
                black += r < 50 and g < 50 and b < 50
                yellow += r > 220 and 200 < g < 250 and 90 < b < 170
            images.append((pno + 1, black / seen, yellow / seen))
elif report.get("success"):
    problems.append(f"output PDF missing: {out_pdf!r}")

book_text = ""
job_dir = report.get("job_dir")
if job_dir and (Path(job_dir) / "book.json").is_file():
    book = json.loads((Path(job_dir) / "book.json").read_text("utf-8"))
    parts = [book.get("title") or ""]
    for chapter in book.get("chapters", []):
        parts.append(chapter.get("heading") or "")
        for para in chapter.get("paragraphs", []):
            parts.append(para.get("text") or "")
    book_text = "\n".join(parts)

if report.get("success"):
    # 2. covered text never becomes content
    for where, text in (("output PDF", out_text), ("manuscript book.json", book_text)):
        low = norm(text)
        leaked = [w for w in HIDDEN_WORDS if w.casefold() in low]
        if leaked:
            problems.append(f"covered text leaked into the {where}: {leaked}")

    # 3. visible runs present, contiguous, in order
    flat = norm(out_text)
    pos = 0
    visible_units = [truth["title"], truth["subtitle"], truth["author"]] + [u for p in truth["pages"] for u in p]
    hidden_names = ["Thaddeus Quillfeather,", "Ambrose Vanterpool", "Dr. Cornelius Abernathy-Pryce,"]
    missing, disorder = [], []
    for unit in visible_units:
        for piece in re.split(r"\s{2,}|\x00", unit):
            # the truth joins visible words with single spaces; covered runs were
            # removed, so split each unit at the place a name was covered
            for seg in re.split(r"(?<=was) (?=a retired)|(?<=called) (?=during)|(?<=with) (?=who had)", piece):
                key = norm(seg)
                if not key:
                    continue
                found = flat.find(key, pos)
                if found >= 0:
                    pos = found + len(key)
                elif key in flat:
                    disorder.append(seg[:60])
                else:
                    missing.append(seg[:60])
    if missing:
        problems.append(f"{len(missing)} visible text run(s) missing or broken in output: {missing[:4]}")
    if disorder:
        problems.append(f"{len(disorder)} visible text run(s) out of reading order: {disorder[:4]}")

    # 4. output words are words the reader can see
    allowed = set(words(" ".join(visible_units) + " " + truth["note"] + " " + OCR_MOCK))
    allowed |= set(words(Path(report.get("pdf") or case["pdf"]).stem.replace("_", " ")))
    allowed |= {"var", "d", "s"}
    out_words = words(out_text)
    foreign = [w for w in out_words if w not in allowed]
    if out_words and len(foreign) > .03 * len(out_words):
        problems.append(f"{len(foreign)}/{len(out_words)} output words are not visible source words "
                        f"(letter salad / hidden text): {sorted(set(foreign))[:12]}")

    # 5. the full-page scan is OCR'd, not dropped
    if truth.get("scan_page"):
        if (report.get("api_calls") or {}).get("OCR", 0) < 1:
            problems.append(f"scanned page {truth['scan_page']} was never OCR'd")
        if "scannedparagraphnumber" not in flat:
            problems.append(f"OCR text of scanned page {truth['scan_page']} missing from output")

    # 6. covers are not reprinted as pictures
    for pno, black, yellow in images:
        if black >= .8:
            problems.append(f"output page {pno}: a redaction bar was reprinted as a picture "
                            f"({black:.0%} black)")
        if yellow >= .5:
            problems.append(f"output page {pno}: the Word sticky-note shape was reprinted as a picture "
                            f"with its English text ({yellow:.0%} note yellow)")

if problems:
    print("FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK: covered text stays hidden, visible text translated, scan OCR'd, no reprinted covers")
