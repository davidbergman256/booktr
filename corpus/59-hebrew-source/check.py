"""Oracle for 59-hebrew-source.

Inputs (gen.py from content.py, synthetic; truth.json): a 4-page A5 children's
story written entirely in fully pointed Hebrew (niqqud: vowel points, dagesh,
shin/sin dots), RTL paragraphs with a first-line indent on the RIGHT, centred
chapter headings on new pages, a centred title page, centred page-number footer,
the number "60" inside two Hebrew sentences, gershayim quotes (U+05F4).
  lo.pdf (case PDF)  LibreOffice Writer "Export as PDF", flush right / ragged left
         (the default alignment for Hebrew in Writer/Word). LibreOffice draws each
         vowel point as its own glyph without a ToUnicode entry, inside an
         /ActualText span holding the whole letter+points cluster: the text layer
         is complete and correct (PDFium reads it), pdfminer shows "(cid:N)" for
         the mark glyphs.
  typst.pdf   Typst export, justified.          (extra variant)
  ragged.pdf  Typst export, flush right/ragged. (extra variant)

What a correct Windows app does, judged as the end user (stock mock, --mock
normal: LANG answers "en", TRANSLATE returns "CZ: <source>", so every translated
entry is "CZ: " + the Hebrew source text):
  * success: this is a clean digital book with a usable text layer, so it must be
    delivered (no refusal, no OCR of the whole book: re-reading perfect pointed
    text through vision OCR loses niqqud and costs money; mock OCR placeholders
    must not appear);
  * every source paragraph arrives whole, as exactly one translated entry, with its
    letters, vowel points and digits intact and in reading order (compared after
    NFC normalisation and whitespace collapsing). Paragraph boundaries must not be
    moved: RTL paragraphs end with a short line on the LEFT and start with an
    indent on the RIGHT;
  * the three chapter headings are their own entries; the title is an entry; the
    subtitle and author lines appear (may share one entry);
  * paragraphs in source order; page folios are not printed as entries;
  * the output PDF really prints the Hebrew text with its niqqud (letter and mark
    counts read back from the PDF cover the source).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
variant = Path(report.get("pdf", "lo.pdf")).stem
truth = json.loads((HERE / "truth.json").read_text("utf-8"))
exc = report.get("exception") or {}
calls = report.get("api_calls") or {}
problems: list[str] = []

if not report.get("success"):
    print(f"FAIL[{variant}]: readable native-text Hebrew book not delivered: {exc.get('type')} "
          f"code={exc.get('code')} detail={str(exc.get('detail'))[:240]!r} "
          f"message={str(exc.get('message'))[:160]!r} api_calls={calls}")
    sys.exit(1)


def norm(s: str) -> str:
    s = re.sub(r"^\s*CZ:\s*", "", s)
    return " ".join(unicodedata.normalize("NFC", s).split())


job = Path(report["job_dir"])
book = json.loads((job / "book.json").read_text("utf-8"))
final = json.loads((job / "final.json").read_text("utf-8"))

# Source entries in book order: (kind, id, source text)
entries = []
for ch in book.get("chapters", []):
    if ch.get("heading"):
        entries.append(("heading", f"{ch['id']}-h000", ch["heading"]))
    for p in ch.get("paragraphs", []):
        entries.append(("paragraph", p["id"], p["text"]))
out = [(kind, ident, norm(final.get(ident, ""))) for kind, ident, _ in entries]
texts = [t for _, _, t in out]
all_text = "\n".join(final.values()) if isinstance(final, dict) else ""

ocr = calls.get("OCR", 0)
if ocr or "recovered by OCR" in all_text:
    problems.append(f"native Hebrew text layer discarded: {ocr} OCR call(s) for a {report['source']['page_count']}-page "
                    f"digital book; book starts {[t[:50] for t in texts[:3]]}")

untranslated = [ident for kind, ident, _ in entries if not final.get(ident, "").startswith("CZ:")]
if untranslated:
    problems.append(f"{len(untranslated)} entries not translated: {untranslated[:5]}")

# --- paragraphs: each exactly one entry, intact --------------------------------
paras = [norm(p) for p in truth["paragraphs"]]
positions = []
missing = []
for i, p in enumerate(paras):
    hits = [k for k, t in enumerate(texts) if t == p]
    if hits:
        positions.append(hits[0])
        continue
    # diagnose: whole paragraph inside a larger entry (glued) or torn into pieces
    inside = [k for k, t in enumerate(texts) if p in t]
    head = p.split()[:3]
    start = next((t for t in texts if t.split()[:3] == head), None)
    mid = next((t for t in texts if " " + " ".join(head) in t), None)
    if inside:
        missing.append(f"#{i + 1} glued into a larger entry ({len(texts[inside[0]].split())} vs {len(p.split())} words)")
    elif mid is not None:
        missing.append(f"#{i + 1} boundary moved: starts mid-entry after {mid.split(' ' + head[0])[0][-40:]!r}")
    elif start is not None:
        missing.append(f"#{i + 1} torn: entry starting like it has {len(start.split())}/{len(p.split())} words")
    else:
        bare = lambda s: "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
        loose = [t for t in texts if bare(p)[:40] in bare(t)]
        missing.append(f"#{i + 1} not found as one entry" + (" (letters/points differ)" if loose else ""))
if missing:
    problems.append(f"{len(missing)}/{len(paras)} source paragraphs not delivered whole: {missing[:6]}"
                    + (f" ... e.g. entry {texts[[k for k, (kind, _, _) in enumerate(out) if kind == 'paragraph'][2]][:80]!r}"
                       if len(texts) > 3 else ""))
if positions != sorted(positions):
    problems.append("paragraphs out of source order")

# corrupted words (letters / niqqud) anywhere in the delivered text
src_words = Counter(" ".join(norm(u) for u in truth["units"]).split())
got_words = Counter(" ".join(texts).split())
odd = [w for w in got_words if w not in src_words and not re.fullmatch(r"[\W\d]+", w)]
if odd:
    problems.append(f"{len(odd)} words not in the source (corrupted letters/points): {odd[:6]}")

# --- headings / title page -----------------------------------------------------
heads = [t for kind, _, t in out if kind == "heading"]
for h in truth["headings"]:
    if norm(h) not in heads:
        problems.append(f"chapter heading {norm(h)!r} not delivered as a heading (headings: {heads[:5]})")
title_page = " ".join(texts[:4])
if norm(truth["title"]) not in texts:
    problems.append(f"book title {norm(truth['title'])!r} not an entry")
for unit in truth["units"][1:3]:
    if norm(unit) not in title_page:
        problems.append(f"title-page line {norm(unit)!r} missing")

folios = [t for t in texts if re.fullmatch(r"[\d\s\-–]+", t)]
if folios:
    problems.append(f"page folios printed as entries: {folios[:5]}")

# --- output PDF actually prints the Hebrew with niqqud ------------------------
import pypdfium2 as pdfium  # noqa: E402

doc = pdfium.PdfDocument(report["output_pdf"])
printed = "".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
body = "".join(norm(u) for u in truth["units"])
letters = lambda s: Counter(c for c in s if "\u05d0" <= c <= "\u05ea")
marks = lambda s: sum(1 for c in unicodedata.normalize("NFD", s) if "\u0591" <= c <= "\u05c7")
want_l, got_l = letters(body), letters(printed)
cover = sum((want_l & got_l).values()) / max(1, sum(want_l.values()))
if cover < .95:
    problems.append(f"output PDF prints only {cover:.0%} of the source Hebrew letters")
if marks(printed) < .9 * marks(body):
    problems.append(f"output PDF lost niqqud: {marks(printed)} vowel points/dots printed vs {marks(body)} in source")

if problems:
    print(f"FAIL[{variant}]: " + " | ".join(problems))
    sys.exit(1)
print(f"OK[{variant}]: {len(paras)} pointed-Hebrew paragraphs, {len(heads)} headings delivered whole")
