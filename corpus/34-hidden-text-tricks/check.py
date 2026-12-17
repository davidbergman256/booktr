"""Oracle for 34-hidden-text-tricks.

Input (var_c.pdf, see make_pdf.py): a 4-page Word/InDesign-style English book
("Keeping Bees in a Small Garden"). What a reader sees in Acrobat / Edge is a
plain single-column book. The file also carries text nobody sees:
  * a German translation in an Optional Content group "Deutsch" that is /OFF
    in the default configuration, set on the SAME baselines as the English;
  * a 0.1 pt licence watermark ("Licensed to M. Novakova, order ...") placed at
    a fixed spot that falls inside a body line on every page;
  * white-on-white SEO keywords under the last paragraph of page 1;
  * a printer slug line ("Bees_SmallGarden_FINAL.indd ...") 30 pt outside
    the media box;
  * an overset "Typesetter note" clipped to an empty rectangle.

A correct app translates what the reader sees and nothing else. Judged with
--mock pseudo (TRANSLATE returns "CZ: " + every Latin word suffixed with "š"):
  1. the run succeeds (this is a perfectly ordinary, readable book);
  2. every visible heading/paragraph is one contiguous unit of the extracted
     manuscript (job_dir/book.json) and of the output PDF text (ignoring the
     mock's "CZ:" / "š" marks) -- no letter salad from overlapping layers,
     no watermark spliced into words;
  3. none of the hidden strings (German layer, watermark, SEO keywords, slug,
     clipped note) becomes book content;
  4. >= 95 % of the output's words are words of the visible English source
     (no garbage or foreign-layer pages).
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


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "").replace("\u00ad", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


visible = [u for page in truth["pages"] for u in page]
if truth["title"] not in visible:
    visible.insert(0, truth["title"])
hidden = truth["hidden"]

exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")


def judge(where: str, stream: str, units: list[str]) -> None:
    missing = [u for u in visible if norm(u) not in stream]
    if missing:
        problems.append(f"{where}: {len(missing)}/{len(visible)} visible headings/paragraphs are not "
                        f"contiguous (hidden text interleaved or lost), e.g. {missing[0][:70]!r}; "
                        f"first unit reads {units[0][:90] if units else ''!r}")
    leaked = [h for h in hidden if norm(h)[:36] in stream]
    if leaked:
        problems.append(f"{where}: {len(leaked)}/{len(hidden)} hidden strings became book content, "
                        f"e.g. {[h[:50] for h in leaked[:4]]!r}")


job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    units = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            units.append(ch["heading"])
        units += [p["text"] for p in ch.get("paragraphs", [])]
    judge("manuscript", "".join(norm(u) for u in units), units)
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
        vocab = {w.casefold() for u in visible for w in re.findall(r"[^\W\d_]+", u)}
        words = [w.casefold() for w in re.findall(r"[^\W\d_]+", clean(text).replace("-\n", ""))]
        stray = [w for w in words if w not in vocab]
        if words and len(stray) / len(words) > .05:
            problems.append(f"output PDF: {len(stray)}/{len(words)} words are not in the visible source "
                            f"(hidden layer/garbage text printed), e.g. {sorted(set(stray))[:12]!r}")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: only the visible English text was translated; hidden layers, watermark, slug, "
      "white and clipped text stayed out")
