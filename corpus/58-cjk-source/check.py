"""Oracle for 58-cjk-source.

Inputs (gen.py, synthetic, Word "Save as PDF"-like, truth in <variant>.json):
  ja.pdf (case PDF)  30-page A5 Japanese novella set horizontally in one
         Identity-H CJK font with ToUnicode: no word spaces, narration
         paragraphs indented with U+3000, dialogue 「...」 paragraphs flush left
         (after a short last line), furigana (ruby, 5pt kana) above some words,
         centred folios "- N -", title leaf, eight 第N章 chapter headings.
  zh.pdf  22-page Simplified Chinese novella, three long chapters, two-U+3000
         indent, “...” dialogue, folios "第 N 页".

What a correct Windows app does, judged as the end user (stock mock, --mock normal:
LANG answers "en", TRANSLATE returns "CZ: <source>", so every translated entry
starts with "CZ:" and carries the source text):
  * success: the book is clean native text, so it must be delivered;
  * every source paragraph arrives whole, as one translated entry (not torn at
    each line, at a page break or around a ruby line; not glued to the next
    paragraph unless the source genuinely gives no clue (merge_ok in truth));
  * ruby readings (furigana) are not printed as entries nor spliced into prose;
  * page folios ("- 3 -", "第 3 页") are not printed as body text;
  * chapter headings are their own entries, in source order with the prose;
  * translation requests stay near the app's own chunk contract (chunk_words =
    1200 words ~ 2,400 CJK characters): at most 3,000 source CJK characters per
    TRANSLATE request on average, otherwise a real model times out or truncates.
"""
from __future__ import annotations

import json
import math
import re
import sys
import unicodedata
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
variant = Path(report.get("pdf", "ja.pdf")).stem
truth = json.loads((HERE / f"{variant}.json").read_text("utf-8"))
exc = report.get("exception") or {}
calls = report.get("api_calls") or {}
problems: list[str] = []

if not report.get("success"):
    print(f"FAIL[{variant}]: readable native-text {variant} book not delivered: {exc.get('type')} "
          f"code={exc.get('code')} detail={str(exc.get('detail'))[:240]!r} "
          f"message={str(exc.get('message'))[:160]!r} api_calls={calls}")
    sys.exit(1)

doc = pymupdf.open(report["output_pdf"])
full = "\n".join(page.get_text() for page in doc)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    return "".join(ch for ch in s if ch.isalnum())


# Output entries: every translated entry starts with "CZ:" (mock). Typst's own
# page numbers are bare digits on a line of their own; drop those lines.
segments = []
for part in re.split(r"CZ:", full)[1:]:
    kept = [ln for ln in part.splitlines() if ln.strip() and not re.fullmatch(r"\s*\d{1,4}\s*", ln)]
    if s := norm("".join(kept)):
        segments.append(s)

paragraphs = [(ci, pi, p) for ci, ch in enumerate(truth["chapters"]) for pi, p in enumerate(ch["paragraphs"])]
n_total = len(paragraphs)

# --- every paragraph whole, in one entry -------------------------------------
whole_in = []  # segment index per paragraph, or None
for ci, pi, p in paragraphs:
    key = norm(p)
    whole_in.append(next((i for i, s in enumerate(segments) if key in s), None))
torn = [p for (ci, pi, p), where in zip(paragraphs, whole_in) if where is None]
if torn:
    problems.append(f"{len(torn)}/{n_total} source paragraphs are not delivered whole in one translated entry "
                    f"(torn at line ends / page breaks / ruby lines, or text lost), e.g. {[t[:24] for t in torn[:3]]}")

# --- paragraphs not glued together -------------------------------------------
merged = 0
for k in range(1, n_total):
    (ci, pi, _), here, before = paragraphs[k], whole_in[k], whole_in[k - 1]
    if here is not None and here == before and pi > 0 and not truth["chapters"][ci]["merge_ok"][pi]:
        merged += 1
if merged > max(1, n_total // 20):
    problems.append(f"{merged}/{n_total} source paragraphs were glued onto the previous paragraph "
                    f"(U+3000 first-line indent / short last line ignored; whole pages became one paragraph)")

# --- order -------------------------------------------------------------------
found = [w for w in whole_in if w is not None]
backwards = sum(1 for a, b in zip(found, found[1:]) if b < a)
if backwards:
    problems.append(f"{backwards} paragraphs appear out of source order")

# --- headings are their own entries ------------------------------------------
heading_keys = [norm(ch["heading"]) for ch in truth["chapters"]]
missing_heads = [ch["heading"] for ch, key in zip(truth["chapters"], heading_keys) if key not in segments]
if missing_heads:
    problems.append(f"chapter headings not delivered as their own entries: {missing_heads[:4]}")

# --- ruby (furigana) -----------------------------------------------------------
ruby = {norm(r) for r in truth.get("ruby", [])}
if ruby:
    pattern = re.compile("(?:" + "|".join(map(re.escape, sorted(ruby, key=len, reverse=True))) + ")+")
    ruby_entries = [s for s in segments if pattern.fullmatch(s)]
    if ruby_entries:
        problems.append(f"{len(ruby_entries)} furigana (ruby) readings printed as their own paragraphs, "
                        f"e.g. {ruby_entries[:4]}")

# --- folios --------------------------------------------------------------------
folio_lines = [ln.strip() for ln in full.splitlines()
               if re.fullmatch(r"(?:CZ:\s*)?(?:[-–—]\s*\d+\s*[-–—]|第\s*\d+\s*[页頁])", ln.strip())]
if folio_lines:
    problems.append(f"{len(folio_lines)} source page folios printed as body text, e.g. {folio_lines[:3]}")

# --- title leaf ----------------------------------------------------------------
if norm(truth["title"]) not in norm(full):
    problems.append(f"printed title {truth['title']!r} lost")

# --- request sizing --------------------------------------------------------------
cjk = sum(len(re.findall(r"[\u3040-\u30ff\u3400-\u9fff]", p)) for _, _, p in paragraphs)
need = math.ceil(cjk / 3000)
if calls.get("TRANSLATE", 0) < need:
    problems.append(f"{cjk} CJK characters of prose sent in only {calls.get('TRANSLATE', 0)} TRANSLATE requests "
                    f"(>= {need} expected; ~{cjk // max(1, calls.get('TRANSLATE', 0))} chars/request vs the "
                    f"1200-word chunk contract): chunk sizes are counted in whitespace words")

if problems:
    print(f"FAIL[{variant}]: " + " | ".join(problems))
    sys.exit(1)
print(f"OK[{variant}]: {n_total} paragraphs whole and separate, headings, no ruby/folio leaks, "
      f"{calls.get('TRANSLATE')} TRANSLATE requests for {cjk} CJK chars")
