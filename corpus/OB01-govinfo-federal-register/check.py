"""Oracle for OB01-govinfo-federal-register (IRS Instructions for Form 1040NR, 2007).

A clean, digital, 50-page US government publication (three columns, run-in
bold headings, boxed worksheets with numbered line items, CAUTION/TIP icons,
a tax table, an index).  Nothing about it is unprocessable, so a refusal is a
failure.  Judged with --mock pseudo (every Latin word of the translation gets
a trailing "š"); a correct Windows app must:
  1. succeed (no BookTrError such as bad_pdf "Cannot confidently locate source
     footnotes" or a typeset audit refusal, no traceback);
  2. represent the body: >= 92% of the source's alphabetic words (>= 3
     letters, running header/footer bands excluded, multiset match) appear in
     the output, and no source page with >= 40 such words drops below 75%;
  3. translate it: >= 95% of the output's Latin words carry the mock "š";
  4. not invent footnotes: the booklet has no numbered footnotes at all (only
     a few '*' table notes), so worksheet line items, tax-table rows and the
     neighbouring column's prose must not become notes -- at most 8% of the
     output's text lines may be set in the (smaller) note size.
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
fail: list[str] = []

if not report.get("success"):
    exc = report.get("exception") or {}
    print(f"FAIL: no output for a clean digital government booklet: {exc.get('type')} "
          f"code={exc.get('code')}: {str(exc.get('message'))[:300]}")
    sys.exit(1)

import pymupdf  # noqa: E402

src = pymupdf.open(HERE / case["pdf"])
out = pymupdf.open(report["output_pdf"])


def body_words(page) -> list[str]:
    h = page.rect.height
    words = [w[4] for w in page.get_text("words") if w[1] > 0.04 * h and w[3] < 0.955 * h]
    return [m.lower() for t in words for m in re.findall(r"[A-Za-z]{3,}", t)]


out_text = "\n".join(p.get_text() for p in out)
joined = re.sub(r"-\s*\n\s*", "", out_text.lower())  # undo the output's own hyphenation
have = collections.Counter(w.rstrip("š") for w in re.findall(r"[a-zš]{3,}", joined))

total = hit = 0
for index, page in enumerate(src):
    need = collections.Counter(body_words(page))
    n = sum(need.values())
    got = sum(min(c, have[w]) for w, c in need.items())
    total += n
    hit += got
    if n >= 40 and got / n < 0.75:
        missing = [w for w, c in need.items() if have[w] < c][:12]
        fail.append(f"source page {index + 1}: only {got}/{n} body words in output; missing e.g. {missing}")
if total and hit / total < 0.92:
    fail.append(f"only {hit}/{total} ({hit / total:.1%}) source body words represented")

latin = re.findall(r"(?<![\w\[:-])([A-Za-z]{3,}š?)(?![\w\]])", re.sub(r"-\s*\n\s*", "", out_text))
plain = [w for w in latin if not w.endswith("š")]
if latin and len(plain) / len(latin) > 0.05:
    fail.append(f"{len(plain)}/{len(latin)} output words untranslated, e.g. {plain[:15]}")

sizes: collections.Counter = collections.Counter()
lines = []
for number, page in enumerate(out, 1):
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            spans = [span for span in line["spans"] if span["text"].strip()]
            if spans:
                sizes[round(spans[0]["size"], 1)] += 1
                lines.append((number, spans[0]["size"], "".join(span["text"] for span in spans)))
body_size = sizes.most_common(1)[0][0] if sizes else 0
notes = [(n, t) for n, size, t in lines if size < 0.85 * body_size]
if lines and len(notes) / len(lines) > 0.08:
    fail.append(f"{len(notes)}/{len(lines)} output lines are set in note size (< 0.85 x {body_size} pt); the "
                f"source has no numbered footnotes, so body prose / worksheet lines / tax-table rows were "
                f"turned into notes, e.g. {notes[:3]}")

if fail:
    print("FAIL:\n  " + "\n  ".join(fail))
    sys.exit(1)
print(f"OK: {hit}/{total} body words, {len(latin)} Latin words translated, {len(notes)} note-size lines")
