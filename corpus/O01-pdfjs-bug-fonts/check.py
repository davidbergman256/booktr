"""Oracle for O01-pdfjs-bug-fonts: TAMReview.pdf (mozilla/pdf.js test corpus).

A real 23-page Sprouts working paper (Word-made, 2009). Page 1 and page 23 have
a normal text layer; on pages 2-22 the body font (EMMOLK+Cambria, Type1/CFF) has
an /Encoding of /gNNN glyph names and no /ToUnicode, so PDFium reads control
characters. The pages look perfectly normal, so a correct app must recover them
(OCR or glyph-name decoding) and produce a complete Czech paper.
ocr_truth.json is the real text of pages 2-22 (decoded from the Cambria glyph
ids: g3 space, g4-g29 A-Z, g131-g156 a-z, g882-g891 0-9 ...), split into
paragraphs the way a vision model returns them.

Pass = success, every page's prose translated (pseudo mock: "š"-suffixed words),
first page kept, the paper's figures present, no garbage/control characters.
Tolerated: dropped running header/footer, page numbers, repeated page logos.
"""
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
fails = []

if not rep.get("success"):
    exc = rep.get("exception") or {}
    print(f"FAIL: no Czech PDF for a readable paper: {exc.get('type')} code={exc.get('code')!r} "
          f"detail={exc.get('detail')!r}")
    sys.exit(1)

truth = json.loads((HERE / "ocr_truth.json").read_text("utf-8"))
src_pages = rep["source"]["pages"]
# Readable pages (1 and 23) come from the source text layer, the rest from the truth.
source_text = "\n".join([src_pages[0]["text"], *truth, src_pages[22]["text"]])

out = rep.get("output") or {}
out_pages = out.get("pages") or []
out_text = "\n".join(p.get("text", "") for p in out_pages)

WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*[A-Za-z]|[A-Za-z]")


def words(text):
    return [w for w in WORD.findall(text) if len(w) >= 3]


# 1. Prose coverage: source words must come back translated ("word" + "š").
translated = collections.Counter(m.group(1).lower() for m in re.finditer(r"([A-Za-z][A-Za-z'’-]*[A-Za-z])š", out_text))
src = collections.Counter(w.lower() for w in words(source_text))
hit = sum(min(n, translated[w]) for w, n in src.items())
total = sum(src.values())
occ = hit / total if total else 0
distinct = sum(1 for w in src if translated[w]) / len(src)
if occ < 0.85 or distinct < 0.90:
    missing = [w for w, n in src.most_common() if not translated[w]][:15]
    fails.append(f"translated prose coverage too low: {occ:.0%} of source word occurrences, "
                 f"{distinct:.0%} of distinct words (need 85%/90%); missing e.g. {missing}")

# Per page: every garbled page's body must be there (catches a page silently lost).
for i, page in enumerate(truth, start=2):
    pw = collections.Counter(w.lower() for w in words(page))
    got = sum(min(n, translated[w]) for w, n in pw.items()) / max(1, sum(pw.values()))
    if got < 0.75:
        fails.append(f"source page {i}: only {got:.0%} of its words translated")

# 2. First page kept (title block, author, abstract, keywords).
for w in ("Mohammad", "Chuttur", "Keywords", "Abstract", "Indiana"):
    if f"{w}š" not in out_text:
        fails.append(f"first-page word {w!r} missing from the Czech PDF")

# 3. No copied English: Latin words left without the translation mark.
latin = [w for w in re.findall(r"[A-Za-z][A-Za-z'’-]*[A-Za-z]š?", out_text) if len(w) >= 3]
untranslated = [w for w in latin if not w.endswith("š") and w.isalpha()]
if latin and len(untranslated) / len(latin) > 0.08:
    fails.append(f"{len(untranslated)}/{len(latin)} Latin words printed untranslated, e.g. "
                 f"{collections.Counter(untranslated).most_common(8)}")

# 4. No garbage: PDFium's control-character reading of the Cambria font must not leak.
bad = [c for c in out_text if (ord(c) < 32 and c not in "\n\t\r") or c == "\ufffd"]
if bad:
    fails.append(f"{len(bad)} control/replacement characters in the Czech PDF "
                 f"(garbled text layer leaked): {sorted(set(map(hex, map(ord, bad))))[:10]}")

# 5. Figures: the paper's own figures (images not repeated on most pages) must be there,
#    and nothing may be duplicated beyond the source placements.
src_imgs = sum(p.get("images", 0) for p in src_pages)
furniture = 2 * len(src_pages)          # Sprouts logo + CC badge on (nearly) every page
content_figs = src_imgs - furniture       # Figures 1-6 and the formula/logo bits
out_imgs = sum(p.get("images", 0) for p in out_pages)
if out_imgs < max(1, content_figs - 1):
    fails.append(f"only {out_imgs} images in the Czech PDF; the source has {content_figs} figure images "
                 f"besides page logos")
# Vector figures (Figure 1, 3, the TRA formulas) are rasterised as extra illustrations.
if out_imgs > src_imgs + 10:
    fails.append(f"{out_imgs} images in the Czech PDF but only {src_imgs} image placements "
                 f"(plus a few vector figures) in the source: illustrations duplicated")

# 6. Sanity on size: 23 A4 pages of prose should not explode or collapse.
n = out.get("page_count") or len(out_pages)
if not 15 <= n <= 92:
    fails.append(f"implausible Czech page count {n} for a 23-page paper")

if fails:
    for f in fails:
        print("FAIL:", f)
    sys.exit(1)
print(f"OK: {occ:.0%} word occurrences / {distinct:.0%} distinct words translated, "
      f"{out_imgs} images, {n} pages")
