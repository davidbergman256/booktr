"""Oracle for 35-overprint-fake-bold.

Input (var_c.pdf, see make_pdf.py): a 4-page English booklet ("The Lighthouse
Keeper's Garden", exported by a DTP tool) that fakes emphasis by drawing the
same glyphs more than once:
  * the title and every chapter heading are "fake bold" (a second copy of the
    text object 0.3 pt to the right) AND carry a grey drop shadow (a third copy
    2.2 pt right/down);
  * bold lead-in phrases ("Arrival.", "First lesson.", ...) are re-drawn 0.3 pt
    to the right inside an otherwise normal body line;
  * a centred pull quote has a grey drop shadow.
In Acrobat / Edge the reader sees every word exactly once (PDFium / MuPDF text
extraction de-duplicates these overprints). var_a / var_b are sibling variants
(fake-bold headings only / every line double-struck); this check works for all.

A correct app translates what the reader sees. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word suffixed with "š"):
  1. the run succeeds (ordinary readable book, nothing to refuse);
  2. every visible heading / paragraph / pull quote is one contiguous unit of
     the manuscript (job_dir/book.json) and of the output PDF text, ignoring
     the mock's "CZ:" / "š" marks -- no "CChhaapptteerr" doubled-letter salad;
  3. no unit is printed more than once (a drop shadow is not a second copy);
  4. >= 95 % of the output's words are words of the visible source.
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
units: list[str] = truth["units"]
front = set(units[:2])  # title + subtitle may legitimately also appear on a generated cover
problems: list[str] = []


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")


def judge(where: str, stream: str, sample: list[str]) -> None:
    missing = [u for u in units if norm(u) not in stream]
    if missing:
        problems.append(f"{where}: {len(missing)}/{len(units)} visible headings/paragraphs are not intact "
                        f"(overprinted glyphs doubled/tripled or lost), e.g. {missing[0][:60]!r}; "
                        f"first lines read {[s[:60] for s in sample[:3]]!r}")
    dup = [u for u in units if stream.count(norm(u)) > (2 if u in front else 1)]
    if dup:
        problems.append(f"{where}: {len(dup)} units printed more than once (shadow copy kept), "
                        f"e.g. {dup[0][:60]!r}")


job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    got = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            got.append(ch["heading"])
        got += [p["text"] for p in ch.get("paragraphs", [])]
    judge("manuscript", "".join(norm(u) for u in got), got)
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        with pymupdf.open(out) as doc:
            text = "\n".join(page.get_text() for page in doc)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        judge("output PDF", norm(text), lines)
        vocab = {w.casefold() for u in units for w in re.findall(r"[^\W\d_]+", u)}
        vocab |= {w.casefold() for w in re.findall(r"[^\W\d_]+", Path(str(report.get("pdf") or "")).stem)}
        words = [w.casefold() for w in re.findall(r"[^\W\d_]+", clean(text).replace("-\n", ""))]
        stray = [w for w in words if w not in vocab]
        if words and len(stray) / len(words) > .05:
            problems.append(f"output PDF: {len(stray)}/{len(words)} words are not words of the source "
                            f"(doubled-letter garbage), e.g. {sorted(set(stray))[:10]!r}")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: fake-bold and drop-shadow overprints read once; every unit translated intact")
