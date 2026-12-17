"""Oracle for FA02-interlinear-scansion-marks.

Input (var_c.pdf by default; var_a/var_b are siblings, see make_pdf.py): a
three-page Classics primer, "Reading Latin Verse", made the way Word
overstrike/ruby fields come out of "Save as PDF": diacritics, metrical marks
and interlinear glosses are SEPARATE smaller glyphs on their own raised
baseline above the letters:
  * prose with Latin words whose macrons are separate 7pt "¯" glyphs (amō);
  * hexameter / pentameter verses (italic in var_c) with a scansion tier of
    8pt "–" / "⏑" / "|" / "‖" glyphs above the syllables -- in var_a/var_c
    the tier's boxes overlap the verse line's box, in var_b it sits clear;
  * an interlinear reader: 6.5pt English gloss words centred over each
    Latin word;
  * a Homer line whose breathings and accents are separate raised glyphs.
Ground truth: var_X.json.

Judged as the reader of the Czech book (--mock pseudo: TRANSLATE returns
"CZ: " + every ASCII word of 2+ letters suffixed "š"):
  1. the run succeeds (an ordinary digital book: nothing to refuse);
  2. title page lines and chapter headings are present;
  3. every prose paragraph is present (>= 98 % of its words, in order) and
     translated (>= 95 % of its English words carry the mock "š"); Latin words
     with drawn-on macrons read with the macron (amō, rēgis, mālum);
  4. every verse and every glossed Latin line reads as its exact words,
     contiguous and in order (macrons kept), and starts its own printed line;
  5. no scansion mark, gloss letter or "^"/exponent notation is spliced into
     words: no printed line mixes letters with ⏑ ‖ | ¯, no "^" anywhere;
  6. the scansion is not lost: the long/short marks appear on mark-only
     lines, in order (>= 90 % similar to the source's mark sequence);
  7. the Greek line keeps its breathings/accents: μῆνιν ἄειδε θεὰ Πηληϊάδεω
     Ἀχιλῆος (a spacing ᾿ before the capital, ᾿Α, is accepted);
  8. >= 95 % of the output's words are words of the source (no garbage).
"""
from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
pdf_name = Path(str(report.get("pdf") or case["pdf"])).name
truth_name = Path(pdf_name).with_suffix(".json").name
truth = json.loads((HERE / (truth_name if (HERE / truth_name).is_file() else case["truth"])).read_text("utf-8"))
units: list[dict] = truth["units"]
problems: list[str] = []
MARKS = "⏑‖|¯"
WORD = re.compile(r"[^\W\d_]+")


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s.replace("\u1fbf\u0391", "\u1f08"))


def toks(s: str) -> list[str]:
    return WORD.findall(nfc(s))


exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

out_pdf = report.get("output_pdf")
rows: list[str] = []
if not out_pdf or not Path(out_pdf).is_file():
    problems.append("no output PDF")
else:
    import pymupdf

    with pymupdf.open(out_pdf) as doc:
        for page in doc:
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    if text:
                        rows.append(text)

if rows:
    # Join soft-hyphenated rows; strip the mock's "CZ:" prefix.
    joined: list[str] = []
    for row in rows:
        row = re.sub(r"^CZ:\s*", "", row)
        if joined and joined[-1].endswith("\u00ad"):
            joined[-1] = joined[-1][:-1] + row
        else:
            joined.append(row)
    rows = joined
    mark_rows = [r for r in rows if not WORD.search(r) and re.search("[–⏑]", r)]
    text_rows = [r for r in rows if WORD.search(r)]

    # Word stream (translated flag = the mock's trailing "š").
    stream: list[tuple[str, bool]] = []
    row_starts: set[int] = set()
    for r in text_rows:
        row_starts.add(len(stream))
        for t in toks(r):
            stream.append((t[:-1], True) if t.endswith("š") and len(t) > 1 else (t, False))
    words = [w for w, _ in stream]

    def find(seq: list[str]) -> int:
        n = len(seq)
        for i in range(len(words) - n + 1):
            if words[i:i + n] == seq:
                return i
        return -1

    # 2. title page and headings
    for u in units:
        if u["kind"] in ("title", "heading") and find(toks(u["text"])) < 0:
            problems.append(f"{u['kind']} missing: {u['text']!r}")

    # 3. prose
    for u in units:
        if u["kind"] != "prose":
            continue
        seq = toks(u["text"])
        sm = difflib.SequenceMatcher(None, seq, words, autojunk=False)
        blocks = sm.get_matching_blocks()
        found = sum(b.size for b in blocks)
        if found < .98 * len(seq):
            problems.append(f"prose paragraph incomplete ({found}/{len(seq)} words): {u['text'][:60]!r}")
            continue
        english = [i for i, t in enumerate(seq) if re.fullmatch(r"[A-Za-z]{2,}", t)]
        pos = {}
        for b in blocks:
            for k in range(b.size):
                pos[b.a + k] = b.b + k
        done = sum(1 for i in english if i in pos and stream[pos[i]][1])
        if english and done < .95 * len(english):
            problems.append(f"prose paragraph not translated ({done}/{len(english)}): {u['text'][:60]!r}")
        for t in seq:
            if any(unicodedata.decomposition(c) for c in t if ord(c) > 127) and t not in words:
                problems.append(f"macron word lost in prose: {t!r}")

    # 4. verses and glossed Latin lines
    for u in units:
        if u["kind"] not in ("verse", "glossed"):
            continue
        seq = toks(u["text"])
        at = find(seq)
        if at < 0:
            near = difflib.get_close_matches(" ".join(seq[:3]), [" ".join(words[i:i + 3]) for i in range(len(words))], 1, .3)
            problems.append(f"{u['kind']} line not intact: {u['text']!r}"
                            + (f" (closest output words: {near[0]!r})" if near else ""))
        elif at not in row_starts:
            problems.append(f"{u['kind']} line does not start its own printed line: {u['text']!r}")

    # 5. nothing spliced into words
    spliced = [r for r in rows if WORD.search(r) and re.search(f"[{MARKS}]", r)
               or re.search(r"[^\W\d_]–[^\W\d_]|[^\W\d_]–\s|\s–[^\W\d_]", r) or "^" in r]
    if spliced:
        problems.append(f"{len(spliced)} printed lines splice marks/exponents into words, e.g. {spliced[0][:90]!r}")

    # 6. scansion kept on mark-only lines
    want = "".join(c for u in units if u.get("scansion") for c in u["scansion"] if c in "–⏑")
    got = "".join(c for r in mark_rows for c in r if c in "–⏑")
    ratio = difflib.SequenceMatcher(None, want, got, autojunk=False).ratio()
    if ratio < .9:
        problems.append(f"scansion lost: {len(got)} of {len(want)} long/short marks on mark-only lines "
                        f"(similarity {ratio:.2f})")

    # 7. Greek
    for u in units:
        if u["kind"] == "greek" and find(toks(u["text"])) < 0:
            problems.append(f"Greek line damaged: want {nfc(u['text'])!r}, output row "
                            f"{next((r for r in rows if 'θε' in r), '')!r}")

    # 8. garbage
    vocab = {t for u in units for key in ("text", "gloss") for t in toks(u.get(key, ""))}
    vocab |= set(toks(Path(pdf_name).stem.replace("_", " ")))
    foreign = [w for w in words if w not in vocab]
    if words and len(foreign) > .05 * len(words):
        problems.append(f"{len(foreign)}/{len(words)} output words are not source words, e.g. {foreign[:8]}")

if problems:
    print("FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK")
