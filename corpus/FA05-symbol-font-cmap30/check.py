"""Oracle for FA05-symbol-font-cmap30.

Input: vE.pdf, 3 A5 pages of an English novel ("The Ledger of Reed Marsh").
The body face is a real TrueType (Liberation Serif rebuilt as a *symbol*
font: only a (3,0) cmap at U+F020-U+F0FF, OS/2 symbol code page, /Flags 4
Symbolic) embedded as Type0 / Identity-H CIDFontType2 with codes = glyph ids,
XeTeX-style (no space glyphs; word gaps are TJ offsets), and an *identity*
/ToUnicode (each glyph id mapped to the same number). Pages render as normal
English, but every extractor returns glyph ids read as Unicode: the classic
Caesar-shifted "7KH WLGH KDG JRQH" with C0 controls for ',', '.', digits and
NKo letters (U+07E8 ...) for curly quotes and dashes. Header/folio are
readable Helvetica.

A correct Windows app must not translate this glyph-id text layer. It should
either remap it through the embedded font's cmap (glyph id -> U+F0xx -> byte)
or OCR the rendered pages (mock OCR here returns the true page text from
truth.json), then translate (mock "pseudo": "CZ: " + "š" after Latin words)
and succeed with every body paragraph present. Translating the Caesar salad
and reporting success is a false success.

Run with: --mock pseudo --ocr-truth truth.json
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
exc = rep.get("exception") or {}
calls = rep.get("api_calls") or {}

if not rep.get("success"):
    print(f"FAIL: app did not succeed on a visually normal English book (symbol-cmap font with identity "
          f"ToUnicode; should remap or OCR it): {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail'))[:200]!r} api_calls={calls}")
    sys.exit(1)

out = rep.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but no output PDF")
    sys.exit(1)

import pymupdf  # noqa: E402

doc = pymupdf.open(out)
text = "\n".join(p.get_text() for p in doc)
flat = re.sub(r"\xad\s*", "", text)        # Typst soft hyphens at line ends
flat = re.sub(r"-\n(?=[a-zš])", "", flat)
fail = []

truth = json.loads((HERE / "truth.json").read_text("utf-8"))
pages = [p.split("\n\n") for p in truth]
heading = pages[0][0]
paras = [p for page in pages for p in page if p != heading]

# 1. The glyph-id text layer must not reach the book.
def caesar(word):
    return "".join(chr(ord(c) - 29) if c.isalpha() else c for c in word)

truth_words = {w for p in paras for w in re.findall(r"[A-Za-z]{4,}", p)}
salad = {caesar(w) for w in truth_words}
out_tokens = set(re.findall(r"[!-~]{4,}", flat.replace("š", "")))
leaked = sorted(salad & out_tokens)
if len(leaked) >= 3:
    fail.append(f"output contains the glyph-id (identity ToUnicode) text layer: {len(leaked)} Caesar-shifted "
                f"source words, e.g. {leaked[:5]!r}")
nko = re.findall("[\u07c0-\u07ff]", flat)
if nko:
    fail.append(f"output contains {len(nko)} NKo characters (glyph ids of quotes/dashes read as Unicode), "
                f"e.g. {''.join(nko[:5])!r}")
if re.search("[\x00-\x08\x0b\x0c\x0e-\x1f\ue000-\uf8ff]", flat):
    fail.append("output contains control or private-use characters")

# 2. Every body paragraph is present and translated (pseudo mock marks words with š).
translated = {m.lower() for m in re.findall(r"([A-Za-z]{2,})š", flat)}
missing = []
for i, para in enumerate(paras):
    words = {w.lower() for w in re.findall(r"[A-Za-z]{5,}", para)}
    got = len(words & translated) / max(1, len(words))
    if got < .8:
        missing.append((i, round(got, 2), para[:50]))
if missing:
    fail.append(f"{len(missing)}/{len(paras)} source body paragraphs are missing or untranslated in the "
                f"output (share of their words found translated): {missing[:4]!r}")
if "CZ:" not in flat:
    fail.append("no translated ('CZ:') text in output")

# 3. Details a reader would notice.
if "1963" not in flat:
    fail.append("the year '1963' from page 2 is missing (digits are glyph-id controls in the text layer)")
if "café" not in flat and "cafe" not in flat:
    fail.append("'café' (page 3) is missing or mangled")
if (rep.get("book") or {}).get("cover"):
    fail.append("page 1 (chapter opening with body text) was treated as a decorative cover")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print("OK")
