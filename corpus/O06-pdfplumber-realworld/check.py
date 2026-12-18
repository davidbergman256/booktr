"""Oracle for O06-pdfplumber-realworld (Federal Register 2020-17221, 15 pages).

A correct app translates this born-digital government document. Offline it may
stop only at the mock-limit validation of --mock normal ("Untranslated") or,
with --mock pseudo, "footnote markers changed" (the stock pseudo mock rewrites
[[FN:..]] tokens). Never bad_pdf: every page has a clean text layer and every
printed note has a printed marker, so no honest vision model is needed to
"place" notes that do not exist.

The manuscript (job_dir/book.json) must keep body prose out of the notes:
  * page 3: footnote 13 is ONE note, "More than 10 degrees difference for more
    than 10 seconds." (its wrapped line "10 seconds." is not a new note "10");
  * page 6: the 8 pt bold section heading "\u00a739.13 [Amended]" and the
    amendatory paragraph "\u25a0 2. The FAA amends \u00a739.13 by removing ..."
    are body text, not a footnote labelled "\u00a7";
  * page 15: the next document's heading "14 CFR Part 39" and its docket line
    are body text, not a footnote labelled "14";
  * footnotes 1-15 of pages 2-3 are present, nothing else is a note;
  * >= 90% of the words of the native (not OCR'd) pages survive in the book.
Running headers, folios and printer's slug lines may be dropped.
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
problems: list[str] = []


def norm(s: str) -> str:
    s = re.sub(r"\[\[(?:FN|REF):[^\]]*\]\]", " ", s or "")
    return re.sub(r"\s+", " ", s.replace("\u00ad", "").replace("\u00a7 ", "\u00a7")).strip()


exc = report.get("exception") or {}
detail = str(exc.get("detail") or exc.get("message") or "")
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError" and exc.get("code") == "validation"
              and ("Untranslated" in detail
                   or (report.get("mock") == "pseudo" and "footnote markers changed" in detail)))
if not report.get("success") and not mock_limit:
    why = ""
    if exc.get("code") == "bad_pdf" and "footnote" in detail:
        why = (" -- the extracted page lists 'footnotes' the vision anchor repair must reference although the "
               "page prints no marker for them (body text misread as notes); an honest model cannot, so the "
               "whole document is refused")
    print(f"FAIL: outcome {exc.get('type')}/{exc.get('code')}: {detail[:300]}{why}")
    calls = report.get("api_calls") or {}
    if calls.get("OCR_ANCHORS"):
        print(f"  note: OCR_ANCHORS was called {calls['OCR_ANCHORS']}x on a born-digital page whose markers "
              f"are all printed raised digits")
    sys.exit(1)

job = Path(report.get("job_dir", ""))
book_path = job / "book.json"
if not book_path.is_file():
    print("FAIL: no book.json (extraction never finished)")
    sys.exit(1)
book = json.loads(book_path.read_text("utf-8"))
paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
headings = [ch.get("heading") or "" for ch in book["chapters"]]
notes = list(book.get("footnotes", []))
body = norm(" ".join(headings + paragraphs))
note_texts = [norm(n.get("text", "")) for n in notes]

for needle, what in (("\u00a739.13 [Amended]", "page 6 section heading"),
                     ("The FAA amends \u00a739.13 by removing Airworthiness Directive", "page 6 amendatory paragraph"),
                     ("[Docket No. FAA\u20132020\u20130746; Product Identifier 2019\u2013CE\u2013012\u2013AD]",
                      "page 15 docket line of the next document")):
    if needle not in body:
        where = next((n for n in notes if needle[:14] in norm(n.get("text", ""))), None)
        problems.append(f"{what} {needle!r} missing from body prose"
                        + (f"; it became footnote {where['id']} label {where.get('label')!r}: "
                           f"{norm(where['text'])[:120]!r}" if where else ""))

if body.count("14 CFR Part 39") < 2:
    problems.append("page 15 heading '14 CFR Part 39' of the next document is not body text "
                    f"(found {body.count('14 CFR Part 39')}x in body; page 1 and page 15 both print it)")

for n, text in zip(notes, note_texts):
    if (text.startswith("39.13") or "The FAA amends" in text or text.startswith("CFR Part 39")
            or re.fullmatch(r"seconds\.?", text)):
        problems.append(f"body text stored as footnote {n['id']} (label {n.get('label')!r}): {text[:100]!r}")

thirteen = [t for t in note_texts if t.startswith("More than 10 degrees")]
if not thirteen or "for more than 10 seconds" not in thirteen[0]:
    problems.append(f"footnote 13 incomplete: {thirteen[:1]!r} (expected '... for more than 10 seconds.')")

expected_starts = ["Preliminary KNKT", "The flight control system for 737 MAX", "An airplane\u2019s nose-up",
                   "The angle of attack (or AOA)", "Stall warning indication", "Flight data recorder (FDR)",
                   "Ethiopian Aircraft Accident", "MCAS is a function", "An AOA disagree alert",
                   "A flight control law generates", "The calculated threshold", "The magnitude of the command",
                   "More than 10 degrees", "The AFM is an FAA-approved", "All of the checklists"]
for start in expected_starts:
    if not any(t.startswith(start) for t in note_texts):
        problems.append(f"footnote starting {start!r} missing")
extra = [n for n, t in zip(notes, note_texts) if not any(t.startswith(s) for s in expected_starts)]
for n in extra:
    msg = f"extra note {n['id']} label {n.get('label')!r}: {norm(n['text'])[:100]!r}"
    if not any(msg.split(":")[0] in p for p in problems):
        problems.append(msg)

# Word coverage on the pages the app read from the text layer.
pages_path = job / "pages.json"
if pages_path.is_file():
    pages = json.loads(pages_path.read_text("utf-8"))
    native = {i for i, p in enumerate(pages) if not p.get("ocr_image") or "anchor_repair" in p}
    for must in (2, 5, 14):
        if must not in native:
            problems.append(f"born-digital page {must + 1} (no images) was not read from its text layer")
    src = " ".join(report["source"]["pages"][i]["text"] for i in sorted(native))
    words = lambda t: collections.Counter(w.lower() for w in re.findall(r"[A-Za-z]{3,}", t))
    sw = words(src)
    bw = words(" ".join(headings + paragraphs) + " " + " ".join(n.get("text", "") for n in notes))
    total = sum(sw.values())
    kept = sum(min(c, bw[w]) for w, c in sw.items())
    if total and kept / total < 0.90:
        problems.append(f"only {kept}/{total} ({kept / total:.0%}) words of native pages survive")

if report.get("success"):
    out = " ".join(p.get("text", "") for p in (report.get("output") or {}).get("pages", []))
    # "[Amended]" is translated by a real model; the section number survives.
    if "39.13" not in out:
        problems.append("output PDF lacks the '\u00a739.13 [Amended]' section")

if problems:
    print("FAIL:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print("OK")
