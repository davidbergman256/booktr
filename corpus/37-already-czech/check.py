"""Oracle for 37-already-czech.

Input (var_a.pdf, see make_pdf.py): a 4-page Czech short-story booklet as Word
"Save as PDF" makes it (A4, embedded Liberation Serif with ToUnicode, Czech
typography: „…“ quotes, NBSP after one-letter prepositions, a footnote). The
book is ALREADY in Czech -- e.g. the user picked a Czech e-book or BookTr's own
earlier output instead of the English original.

What a correct app does, judged as the end user:
  * success with a complete, readable Czech PDF: every heading, paragraph and the
    footnote of the source is present intact (diacritics preserved, no U+FFFD),
    each body paragraph printed once.  Copy-through (source_lang "cs", plain
    Czech) and "translated" output (stock mock: "CZ: " + the unchanged Czech) are
    both acceptable -- a real translator returns Czech prose essentially
    unchanged, which is exactly what the mock does;
  * OR a clean, explicit refusal that the book is already Czech (BookTrError whose
    code/message says so).  A generic "validation: Untranslated or incomplete
    prose" refusal is NOT acceptable: it is deterministic for this input, the
    Czech UI tells the user "Zkuste prosím pokračovat" (retry), and every retry
    re-bills the repair translation forever.

Run with the stock mock (--mock normal).  Note: its [LANG] always answers "en";
production reaches the same "en" label for Czech text WITHOUT any model call
for a Czech/English parallel edition (var_b.pdf, local _clearly_english), see
hybrid_run.py.  (--mock pseudo is unusable here: it rewrites [[FN:id]] markers.)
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
front = set(units[:2])  # title + subtitle may also appear on a generated title page
problems: list[str] = []
CZ_LETTERS = set("áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"\bCZ:\s*", "", s)
    return "".join(ch for ch in s.casefold() if ch.isalnum())


exc = report.get("exception") or {}
if not report.get("success"):
    text = f"{exc.get('code')} {exc.get('message')} {exc.get('detail')}".casefold()
    explicit = exc.get("type") == "BookTrError" and any(
        k in text for k in ("already czech", "already in czech", "už je", "češtin", "already_czech", "source_is_czech"))
    if explicit:
        print(f"OK: clean refusal of an already-Czech book: {exc.get('code')}: {str(exc.get('message'))[:160]}")
        sys.exit(0)
    print(f"FAIL: already-Czech book not delivered: {exc.get('type')} code={exc.get('code')} "
          f"message={str(exc.get('message'))[:300]!r} (source_lang={report.get('book', {}).get('source_lang')}, "
          f"api_calls={report.get('api_calls')})")
    sys.exit(1)

out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print(f"FAIL: success reported but no output PDF ({out!r})")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
raw = "\n".join(page.get_text() for page in doc)
raw = raw.replace("\u00ad\n", "").replace("\u00ad", "")
stream = norm(raw)
if "\ufffd" in raw:
    problems.append("output contains U+FFFD replacement characters")
missing = [u for u in units if norm(u) not in stream]
if missing:
    problems.append(f"{len(missing)}/{len(units)} Czech headings/paragraphs/footnote missing or garbled in output, "
                    f"e.g. {missing[0][:70]!r}")
dups = [u for u in units if u not in front and stream.count(norm(u)) > 1]
if dups:
    problems.append(f"{len(dups)} paragraphs printed more than once, e.g. {dups[0][:60]!r}")
src_cz = sum(ch in CZ_LETTERS for u in units for ch in unicodedata.normalize("NFC", u))
out_cz = sum(ch in CZ_LETTERS for ch in unicodedata.normalize("NFC", raw))
if out_cz < src_cz:
    problems.append(f"Czech diacritics lost: source has {src_cz} accented letters, output {out_cz}")

if problems:
    print("FAIL: " + "; ".join(problems))
    sys.exit(1)
print(f"OK: already-Czech book delivered intact ({len(units)} units, {doc.page_count} pages, "
      f"source_lang={report.get('book', {}).get('source_lang')})")
