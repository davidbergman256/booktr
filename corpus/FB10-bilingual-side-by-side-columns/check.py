"""Oracle for FB10-bilingual-side-by-side-columns.

Input (make_pdf.py, original story in content.py, truth in truth.json):
  a.pdf (case PDF)  3-page A4 Czech/English parallel reader made like a Word 2-column
         table: left column Czech, right column English, every paragraph pair starts
         on one baseline, rows break across pages (both halves continue at the top of
         the next page), chapter headings in both columns ("Kapitola první" | "Chapter
         One"), a bilingual title spanning the page, a running head
         "Mlynářova dcera / The Miller's Daughter" on pages 2-3 and centred folios.
  b.pdf  the two languages flow on independently in their columns (out of step).
  c.pdf  borderless Word table, justified 12 pt, 10.8 pt between the texts.

What a correct Windows app does, judged as the end user (--mock pseudo: TRANSLATE
returns "CZ: " + the source with "š" appended to every ASCII word, LANG says "en"):
  * success: this is an ordinary, perfectly readable document;
  * reads each column as its own text: every Czech and every English source paragraph
    is ONE paragraph of the manuscript (job_dir/book.json) -- never split at a page
    turn, never spliced with text of the other language (an English paragraph that
    breaks at the page foot must continue with its English continuation, not with the
    Czech column's text at the top of the next page);
  * every paragraph stays under a heading of its own chapter (either language), so
    the Czech reader does not find chapter 2 under "Kapitola třetí";
  * the running head is not body text; Czech diacritics survive;
  * output PDF: every Czech and every English paragraph is present as contiguous text
    (pseudo marks removed), no U+FFFD.
Dropping the redundant English half (or the Czech copy of it) is NOT required.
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
truth = json.loads((HERE / case.get("truth", "truth.json")).read_text("utf-8"))
exc = report.get("exception") or {}
problems: list[str] = []


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\bCZ:\s*", "", s)
    s = re.sub(r"(?<=[A-Za-z])š\b", "", s)  # mock pseudo-translation mark
    return "".join(ch for ch in s.casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return [norm(w) for w in s.split() if norm(w)]


if not report.get("success"):
    print(f"FAIL: readable parallel text not delivered: {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail'))[:240]!r} api_calls={report.get('api_calls')}")
    sys.exit(1)

pairs = truth["pairs"]
headings = truth["headings"]
# chapter number of every paragraph pair
chapter_of, ch = [], -1
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
from content import UNITS  # noqa: E402  (same directory)
for kind, _cs, _en in UNITS:
    if kind == "h":
        ch += 1
    else:
        chapter_of.append(ch)

sources = []  # (label, lang, chapter, text)
for i, (cs, en) in enumerate(pairs):
    sources.append((f"cs#{i + 1}", "cs", chapter_of[i], cs))
    sources.append((f"en#{i + 1}", "en", chapter_of[i], en))

# --- manuscript -----------------------------------------------------------------
book_path = Path(report.get("job_dir", "")) / "book.json"
if not book_path.is_file():
    problems.append("no book.json in job_dir")
else:
    book = json.loads(book_path.read_text("utf-8"))
    units = []  # (heading_norm, text)
    for chap in book.get("chapters", []):
        units.append((norm(chap.get("heading") or ""), chap.get("heading") or ""))
        for p in chap.get("paragraphs", []):
            units.append((norm(chap.get("heading") or ""), p["text"]))
    unit_norm = [norm(t) for _, t in units]

    def present(text):
        w = words(text)
        joined = [" ".join(words(t)) for _h, t in units]
        return any(" ".join(w[k:k + 6]) in u for k in range(0, max(1, len(w) - 5), 3) for u in joined)

    split, misplaced, dropped = [], [], []
    for i in range(len(pairs)):
        if not (present(pairs[i][0]) or present(pairs[i][1])):
            dropped.append(f"pair#{i + 1}")
    for label, lang, chap_no, text in sources:
        t = norm(text)
        hit = [k for k, u in enumerate(unit_norm) if t in u]
        if not hit:
            if present(text):  # an omitted redundant half is fine; a broken one is not
                split.append(label)
            continue
        names = {norm(h) for h in headings[chap_no]}
        if not any(any(n in units[k][0] for n in names) for k in hit):
            misplaced.append(f"{label}->{units[hit[0]][0][:20]!r}")
    if dropped:
        problems.append(f"neither language of {dropped} reached the manuscript")
    if split:
        problems.append(f"{len(split)}/{len(sources)} source paragraphs are not one manuscript paragraph "
                        f"(split at a page turn or spliced with other text): {split}")
    if misplaced:
        problems.append(f"{len(misplaced)} paragraphs sit under another chapter's heading: {misplaced[:8]}")

    # language splicing: a manuscript paragraph sharing 6-word runs with both a Czech
    # and an English source paragraph mixes the two columns
    shingles = {}
    for label, lang, _c, text in sources:
        w = words(text)
        for k in range(len(w) - 5):
            shingles.setdefault(" ".join(w[k:k + 6]), set()).add(lang)
    mixed = []
    for _h, text in units:
        w = words(text)
        langs = set()
        for k in range(len(w) - 5):
            langs |= shingles.get(" ".join(w[k:k + 6]), set())
        if langs == {"cs", "en"}:
            mixed.append(text[:70] + " ... " + text[-50:])
    if mixed:
        problems.append(f"{len(mixed)} manuscript paragraphs splice Czech and English column text, e.g. {mixed[:3]}")

    header = norm(f"{truth['title_cs']} / {truth['title_en']}")
    leaked = sum(u == header for u in unit_norm[1:])
    if leaked:
        problems.append(f"running head 'Mlynářova dcera / The Miller's Daughter' printed as body text {leaked}x")

    for heading_pair in headings:
        for h in heading_pair:
            if not any(norm(h) in hn for hn, _ in units) and norm(h) not in unit_norm:
                problems.append(f"heading {h!r} lost")

# --- output PDF -----------------------------------------------------------------
try:
    import pymupdf
    doc = pymupdf.open(report["output_pdf"])
    text = "\n".join(page.get_text() for page in doc)
    # the output's own folios sit between the lines of a paragraph broken across pages
    flat = norm("\n".join(line for line in text.splitlines() if not re.fullmatch(r"\s*\d+\s*", line)))
    have = {label for label, _l, _c, t in sources if norm(t) in flat}
    lost = [f"pair#{i + 1}" for i in range(len(pairs)) if f"cs#{i + 1}" not in have and f"en#{i + 1}" not in have]
    broken = [label for label, _l, _c, t in sources if label not in have and norm(t)[:120] in flat]
    if lost or broken:
        problems.append(f"output PDF: pairs with neither language intact {lost}; paragraphs printed broken "
                        f"(start present, rest not contiguous) {broken}")
    if "\ufffd" in text:
        problems.append("U+FFFD in output PDF")
    for needle in ("Dvořák", "Štědrý", "přečíst", "„", "“"):
        if needle not in text:
            problems.append(f"{needle!r} lost in output PDF")
    translated = len(re.findall(r"CZ:", text))
    english = sum(f"en#{i + 1}" in have for i in range(len(pairs)))
    if translated < english:
        problems.append(f"only {translated} translated paragraphs in output for {english} English paragraphs")
except Exception as e:  # noqa: BLE001
    problems.append(f"cannot read output PDF: {e!r}")

if problems:
    print("FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK")
