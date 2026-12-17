"""Oracle for FB17-annot-reference-cycles.

Input (see make_pdf.py): a 4-page Letter essay "Reading the Tide Line"
(Liberation Serif 11 pt, one section per page, 12 body paragraphs) printed by
reportlab, then saved by a buggy review/annotation app: no annotation has
/Type /Annot, so /Parent is an ordinary reference for resolvers.
  * every page: sticky note <-> its /Popup (/Parent back-pointer) cycle, a
    reply whose /IRT points at the note while the note's /IRT points at the
    reply, a link whose /Dest and GoTo /D are outline items (cyclic outline,
    action /Next -> itself), a text-field widget whose field /Kids it and
    whose field /Parent points back at the widget;
  * var_b.pdf additionally: page 1 starts with a 40-reply comment thread where
    reply k reaches reply k-1 through /IRT and through the reused popup's
    /Parent, closed by a /Popup<->/Parent cycle at the newest reply. A naive
    recursive resolver does ~2**40 work before it meets the cycle.
Every viewer (Acrobat, Edge, PDF-XChange, MuPDF, PDFium) shows the essay
normally with comment icons.

What a correct app does, judged as the end user (digital English ->
--mock pseudo, which appends "š" to Latin words of 2+ letters):
  * success within the harness timeout (annotation metadata is not book
    content: neither a refusal such as bad_pdf "maximum recursion depth
    exceeded" nor a hang/timeout is acceptable);
  * both title lines on the first output pages; every section heading and
    body paragraph translated (pseudo form) in source order;
  * the hidden sticky-note/reply texts are review comments, not printed prose:
    they must not show up as book paragraphs;
  * at most 3x the source page count + 4 output pages.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
problems: list[str] = []


def pseudo(text: str) -> str:
    return re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\u00ad", "")
    text = re.sub(r"\bCZ:\s*", "", text)
    return "".join(ch for ch in text.casefold() if ch.isalnum())


exc = report.get("exception") or {}
if not report.get("success"):
    kind = "hung (harness timeout)" if "timeout" in str(exc.get("type", "")).lower() + str(exc.get("message", "")).lower() \
        else "refused"
    print(f"FAIL: ordinary 4-page essay {kind} because of cyclic comment/link annotations: {exc.get('type')} "
          f"code={exc.get('code')} message={str(exc.get('message'))[:300]!r}")
    sys.exit(1)
out = report.get("output_pdf")
if not out or not Path(out).is_file():
    print(f"FAIL: success reported but no output PDF ({out!r})")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
pages = [norm("\n".join(line for line in page.get_text().splitlines()
                        if not re.fullmatch(r"\s*\d{1,4}\s*", line))) for page in doc]
whole = "".join(pages)

front = "".join(pages[:3])
for line in truth["title"]:
    if norm(pseudo(line)) not in front:
        problems.append(f"title line missing from the first output pages: {line!r}")

position, missing = 0, []
for kind, text in truth["units"]:
    key = norm(pseudo(text))
    found = whole.find(key, position)
    if found < 0:
        if whole.find(key) >= 0:
            missing.append(f"{kind} out of order: {text[:60]!r}")
        elif norm(text) in whole:
            missing.append(f"{kind} untranslated: {text[:60]!r}")
        else:
            missing.append(f"{kind} missing: {text[:60]!r}")
        continue
    position = found + len(key)
if missing:
    problems.append(f"{len(missing)} of {len(truth['units'])} source units missing/out of order, e.g. {missing[:4]}")

for comment in ("Agreed, will fix", "Can we name the village here", "Opening paragraph is too long", "Reply 12"):
    if norm(comment) in whole or norm(pseudo(comment)) in whole:
        problems.append(f"hidden review comment printed as book text: {comment!r}")

source_pages = (report.get("source") or {}).get("page_count") or 4
if len(doc) > 3 * source_pages + 4:
    problems.append(f"output has {len(doc)} pages for a {source_pages}-page source")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print(f"OK: {len(truth['units'])} units translated in order, {len(doc)} output pages")
