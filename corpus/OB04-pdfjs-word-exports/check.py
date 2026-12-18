"""Oracle for OB04-pdfjs-word-exports (pdkids.pdf from mozilla/pdf.js test/pdfs).

Source: "PD KIDS - Public domain texts for young people", a real 55-page anthology made in
OpenOffice.org 3.1 Writer (Producer "OpenOffice.org 3.1", Creator "Writer"): fairy tales,
poems and essays pasted from Project Gutenberg (hard line breaks, every story right- or
left-aligned in turn, blank-line gaps between paragraphs), 10 photographs/engravings, and
decorative separators typed as letters in dingbat fonts (CelticElementsIV, DesignerStuff,
Butterflies: "kikikikik...", "HBCEAK", "xyxyx...", which render as ornaments, not words).
The last page is an "Image sources:" credit list of Wikimedia/Gutenberg URLs whose file
names contain English words ("Dodger_introduces_Oliver_to_Fagin_by_Cruikshank").

A correct Windows app must translate this book (run with --mock pseudo, which appends "š"
to every Latin word it translates):
  1. success - no refusal. A list of URLs is correctly left verbatim by any translator, so
     it can never justify refusing the whole book (and the "validation" Czech message tells
     the user to retry, which fails the same way forever).
  2. >= 90% of the source body words (3+ letters; URL lines and dingbat ornaments excluded)
     appear translated ("š"-suffixed) in the output.
  3. the first page's content ("Public domain texts for young people", "The Buried Moon")
     is present and translated.
  4. the 10 illustrations appear (10 or 11 image placements; at most one extra, e.g. cover).
  5. paragraphs are not cut at every wrapped line: in the source, paragraphs are separated
     by blank-line gaps; a paragraph starting with a lowercase letter is a wrapped line torn
     off its sentence. Allowed: <= 5% of translated paragraphs ("CZ: " + lowercase).
  6. dingbat ornament strings do not become chapter headings / table-of-contents entries.
     (Dropping them or keeping them as pictures are both fine.)
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
failures = []

if not report.get("success"):
    exc = report.get("exception") or {}
    print(f"FAIL: book refused/crashed instead of translated: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail') or exc.get('message'))[:300]}")
    sys.exit(1)

ORNAMENTS = ["kikikikik", "gtgtgtgtg", "tttt", "HBCEAK", "KLDSC", "AASLS", "CSLAHC",
             "OIASDAAPDSO", "AJOIE", "xyxyxyxyx", "dfjlsjfsjs"]
URLISH = re.compile(r"https?:|\.jpg|\.gif|\.png|wiki|upload\.|_[A-Za-z]")

src_pages = report["source"]["pages"]
out_pages = report["output"]["pages"]
out_text = "\n".join(p.get("text", "") for p in out_pages)

# 2. body word coverage
src_words = Counter()
for page in src_pages:
    for line in page.get("text", "").splitlines():
        if URLISH.search(line) or any(o.lower() in line.lower().replace("'", "").replace(" ", "")
                                      for o in ORNAMENTS):
            continue
        src_words.update(w.lower() for w in re.findall(r"[A-Za-z]{3,}", line))
out_words = Counter(w.lower() for w in re.findall(r"([A-Za-z]{3,})š", out_text))
total = sum(src_words.values())
missing = sum(max(0, n - out_words[w]) for w, n in src_words.items())
coverage = 1 - missing / total if total else 0
if coverage < .90:
    failures.append(f"only {coverage:.1%} of {total} source body words translated in output (need >= 90%)")

# 3. first page
head = "\n".join(p.get("text", "") for p in out_pages[:4])
for needle in ("Publicš domainš", "Buriedš Moonš", "Grannyš"):
    if needle not in head and needle not in out_text[:6000]:
        failures.append(f"first source page content missing from start of output: {needle!r}")

# 4. illustrations
# Source: 10 illustrations on pages 1-54 plus the honeybee on page 55 (11 in all). Up to ~12
# dingbat ornament lines may legitimately be kept as pictures (point 6), so allow up to 24.
images = sum(p.get("images", 0) for p in out_pages)
if not 10 <= images <= 24:
    failures.append(f"output has {images} image placements, source has 10-11 illustrations")

# 5. paragraphs torn at wrapped lines
# Bylines ("by Edmund Dulac") and the file-name title page legitimately start lowercase.
paras = re.findall(r"CZ: (\S+)", out_text)
torn = [m for m in paras if m[:1].islower() and not re.match(r"(byš?|ob04|pdkids)", m)]
if paras and len(torn) > .05 * len(paras):
    examples = [e for e in re.findall(r"CZ: [a-z][^\n]{0,40}", out_text)
                if not re.match(r"CZ: (byš?|ob04|pdkids)", e)][:3]
    failures.append(f"{len(torn)} of {len(paras)} translated paragraphs start mid-sentence (lowercase) - "
                    f"paragraphs split at wrapped lines, e.g. {examples}")

# 6. ornaments as headings / TOC
toc = []
try:
    import pymupdf
    toc = pymupdf.open(report["output_pdf"]).get_toc()
except Exception as exc:  # noqa: BLE001
    failures.append(f"cannot read output outline: {exc}")
bad = [t for _, t, _ in toc if any(o.lower() in t.lower().replace("'", "").replace("š", "") for o in ORNAMENTS)]
if bad:
    failures.append(f"dingbat ornaments turned into chapter headings/TOC entries: {bad[:6]}")
# Ornaments must not be sent to translation either (the pseudo mock marks translated words
# with "š"); keeping them as untranslated text in their dingbat font, or as pictures, is fine.
translated_orn = sorted({t for t in re.findall(r"[A-Za-z';]+š", out_text)
                         if any(o.lower() in t.lower().replace("'", "") for o in ORNAMENTS)})
if translated_orn:
    failures.append(f"dingbat ornaments extracted as text and translated: {translated_orn[:6]}")

if failures:
    for f in failures:
        print("FAIL:", f)
    sys.exit(1)
print(f"OK: coverage {coverage:.1%}, {images} images, {len(torn)}/{len(paras)} torn paragraphs, toc {len(toc)}")
