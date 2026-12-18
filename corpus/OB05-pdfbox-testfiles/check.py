"""Oracle for OB05-pdfbox-testfiles (PDFBOX-3044-010197-p5-ligatures.pdf, apache/pdfbox test input).

Source: page 4 ("1 Overview") of a real US CMS heavy-ion funding proposal, set in Times
(LaTeX/dvips -> Distiller style output). The body fonts are embedded Type1C (CFF, /FontFile3)
subsets with NO /Encoding and NO /ToUnicode: the font's built-in CFF encoding places the
ligature glyphs /fi and /fl at codes 2 and 3 (both listed in the descriptor's /CharSet).
Every viewer (Acrobat, MuPDF, pdfium, PDFBox after PDFBOX-3044) shows and copies
"field", "significant", "confirm", "first", "five", "fluid", "offline", "profiled",
"identification". The literal "XXXX" / "X" placeholders are really printed that way.

A correct Windows app must translate this page (run with --mock pseudo, which appends "š"
to every Latin word it translates):
  1. success - no refusal, no crash.
  2. no glyph-code garbage in the Czech book: no "(cid:N)" placeholder, no U+FFFD or control
     characters in the output text (the reader sees "signiš(cidš:2)cantš" today).
  3. the words spelled with fi/fl ligatures reach the translator whole and come back
     translated ("fieldš", "significantš", ...): at least 8 of the 9 distinct ones.
  4. >= 95% of the source body words (3+ letters, ligatures expanded, page number dropped)
     appear translated ("š"-suffixed) in the output.
  5. the page's opening (heading "Overview", first sentence) is present and translated.
  6. no invented illustrations: the source has no images, the output must have none.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
failures = []

if not report.get("success"):
    exc = report.get("exception") or {}
    print(f"FAIL: page refused/crashed instead of translated: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail') or exc.get('message'))[:300]}")
    sys.exit(1)

LIGS = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


def unlig(text):
    for k, v in LIGS.items():
        text = text.replace(k, v)
    return text


# Source words as every viewer reads them (MuPDF decodes the CFF built-in encoding).
import pymupdf  # noqa: E402

case = json.loads((HERE / "case.json").read_text("utf-8"))
src_text = unlig("\n".join(p.get_text() for p in pymupdf.open(HERE / case["pdf"])))
src_text = re.sub(r"-\n(?=[a-z])", "", src_text)                 # join hyphenated line ends
src_text = re.sub(r"(?m)^\s*\d+\s*$", "", src_text)               # page number
src_words = Counter(w.lower() for w in re.findall(r"[A-Za-z]{3,}", src_text))

out_pages = report["output"]["pages"]
out_raw = "\n".join(p.get("text", "") for p in out_pages)
out_text = unlig(re.sub(r"-\n(?=[a-zA-Z])", "", out_raw))        # Typst hyphenation

# 2. glyph-code garbage
cids = re.findall(r"\(cidš?:\d+\)", out_raw)
bad_chars = [c for c in out_raw if c == "\ufffd" or (ord(c) < 32 and c not in "\n\t\r")]
if cids or "(cid" in out_raw:
    ctx = re.findall(r"\S*\(cid[^\s]*\S*", out_raw)[:6]
    failures.append(f"output shows {out_raw.count('(cid')} raw glyph-code placeholders "
                    f"instead of the fi/fl ligature letters, e.g. {ctx}")
if bad_chars:
    failures.append(f"output contains {len(bad_chars)} replacement/control characters")

# 3. ligature words translated whole
out_words = Counter(w.lower() for w in re.findall(r"([A-Za-z]{3,})š", out_text))
lig_words = ["field", "significant", "confirm", "first", "five", "fluid", "offline", "profiled",
             "identification"]
missing_lig = [w for w in lig_words if not out_words[w]]
if len(missing_lig) > 1:
    failures.append(f"{len(missing_lig)} of {len(lig_words)} fi/fl words never reach the reader as words: "
                    f"{missing_lig}")

# 4. body coverage
total = sum(src_words.values())
missing = sum(max(0, n - out_words[w]) for w, n in src_words.items())
coverage = 1 - missing / total if total else 0
if coverage < .95:
    lost = [w for w, n in src_words.items() if out_words[w] < n][:12]
    failures.append(f"only {coverage:.1%} of {total} source body words translated (need >= 95%); "
                    f"missing e.g. {lost}")

# 5. opening
head = out_text[:3000]
for needle in ("Overviewš", "Heavyš ionš collisionsš"):
    if needle not in head:
        failures.append(f"page opening missing/untranslated in output: {needle!r}")

# 6. images
images = sum(p.get("images", 0) for p in out_pages)
if images:
    failures.append(f"output has {images} image placements, source page has none")

if failures:
    for f in failures:
        print("FAIL:", f)
    sys.exit(1)
print(f"OK: coverage {coverage:.1%} of {total} words, ligature words all translated, no cid placeholders")
