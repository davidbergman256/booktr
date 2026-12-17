"""Oracle for FB08-distributed-justify-letter-gaps.

Input (var_c.pdf by default, see make_pdf.py): "Notes on the Upland Orchard",
a 3-page A4 English report from Word whose BODY paragraphs use Word's
"Distributed" alignment: every line -- including the last line of each
paragraph and every one-line paragraph -- is stretched to the full measure by
adding the same extra space after each character. Letter gaps are 0.1-0.4 em
on full lines and one to twenty em on short last lines ("g o n e ."), so the
"short last line" paragraph cue is gone; paragraphs are separated by Word's
8 pt space-after only. Embedded Carlito subset with ToUnicode.
  var_a  one Tj per line, real space glyphs, distribution via Tc;
  var_b  one TJ per line, one glyph per string, distribution as kerning,
         NO space glyphs (word gap = space advance + 2x the extra);
  var_c  as var_b with the extra quantised to 1/8 pt and the remainder pushed
         into the word gaps (unequal letter vs word gaps).
Page 3 holds a "Decisions of the Meeting" list of eight one-line paragraphs.
Every viewer shows an ordinary (airy) report. Truth = <pdf stem>.json.

A correct app translates what the reader sees. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word suffixed "š"):
  1. the run succeeds (ordinary digital document, nothing to refuse);
  2. manuscript (job_dir/book.json): every visible title line / heading /
     paragraph is in ONE entry with its words in order -- distributed letters
     read as words ("gone", "us", "the ditch along"), not "g o n e" /
     "T h e d i t c h a l o n g";
  3. manuscript: no entry fuses two source paragraphs (the eight one-line
     decisions are eight paragraphs: their 21 pt baseline step for 11 pt text
     is Word's space-after, the document's leading is 13.4 pt);
  4. output PDF: each unit present in reading order (alphanumeric stream,
     ignoring the mock's "CZ:"/"š" marks, case and hyphenation);
  5. output PDF: no letter-split text (no run of 3+ consecutive one-letter
     tokens) and >= 97 % of the output's words are words of the source.
An app may OCR pages whose text layer it cannot trust: when OCR was called,
units missing from the manuscript/output are tolerated as long as the output
holds the mock's OCR text for every OCR call and rule 5 holds (OCR mock
words added to the vocabulary).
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
pdf_name = Path(str(report.get("pdf") or case["pdf"])).name
truth_path = HERE / Path(pdf_name).with_suffix(".json").name
if not truth_path.is_file():
    truth_path = HERE / Path(case["pdf"]).with_suffix(".json").name
truth = json.loads(truth_path.read_text("utf-8"))
units: list[str] = truth["units"]
problems: list[str] = []
OCR_WORDS = {"scanned", "paragraph", "number", "recovered", "by", "ocr", "second"}
ONE_LETTER_WORDS = {"a", "i", "o", "s", "k", "v", "z", "u"}  # English + Czech one-letter words


def clean(s: str) -> str:
    s = re.sub(r"\[\[(?:FN|REF):[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    return re.findall(r"[^\W_]+", clean(s).casefold())


def contains(seq: list[str], sub: list[str]) -> bool:
    n = len(sub)
    return any(seq[i:i + n] == sub for i in range(len(seq) - n + 1))


def letter_runs(text: str) -> list[str]:
    """Runs of 3+ consecutive one-letter tokens ("g o n e", "T h e d i t c h")."""
    runs, cur = [], []
    for tok in re.findall(r"[^\W\d_]+", clean(text)):
        if len(tok) == 1:
            cur.append(tok)
        else:
            if len(cur) >= 3:
                runs.append(" ".join(cur))
            cur = []
    if len(cur) >= 3:
        runs.append(" ".join(cur))
    return runs


ocr_calls = int((report.get("api_calls") or {}).get("OCR", 0) or 0)
exc = report.get("exception") or {}
if not report.get("success"):
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

job_dir = Path(report.get("job_dir") or "")
book_path = job_dir / "book.json"
if book_path.is_file():
    book = json.loads(book_path.read_text("utf-8"))
    entries = [book.get("title") or ""]
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            entries.append(ch["heading"])
        entries += [p["text"] for p in ch.get("paragraphs", [])]
    entry_words = [words(e) for e in entries]
    if not ocr_calls:
        broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
        if broken:
            split = sorted({r for e in entries for r in letter_runs(e)}, key=len, reverse=True)
            problems.append(
                f"manuscript: {len(broken)}/{len(units)} visible units are not one intact entry, "
                f"e.g. {broken[0][:60]!r}; letter-split runs sent to the translator: "
                f"{[r[:40] for r in split[:4]]!r}")
        # fusion: one entry holding two or more whole source paragraphs/headings
        keys = [norm(u) for u in units]
        fused = []
        for e in entries:
            ne = norm(e)
            hits = [u for u, k in zip(units, keys) if len(k) > 8 and k in ne]
            if len(hits) > 1:
                fused.append(hits)
        if fused:
            worst = max(fused, key=len)
            problems.append(
                f"manuscript: {len(fused)} entries fuse separate source paragraphs (worst: {len(worst)} "
                f"paragraphs in one, starting {worst[0][:50]!r} + {worst[1][:40]!r})")
elif report.get("success"):
    problems.append("no book.json in job_dir")

out = report.get("output_pdf")
if report.get("success"):
    if not out or not Path(out).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pymupdf
        with pymupdf.open(out) as doc:
            text = "\n".join(page.get_text() for page in doc)
        stream = norm(text)
        if ocr_calls:
            found = len(set(re.findall(r"Scanned paragraph number (\d+)", text)))
            if found < ocr_calls:
                problems.append(f"output PDF: only {found} of {ocr_calls} OCR'd pages' text printed")
        else:
            pos, missing, order = 0, [], []
            for u in units:
                key = norm(u)
                if key not in stream:
                    missing.append(u)
                    continue
                at = stream.find(key, pos)
                if at < 0:
                    order.append(u)
                else:
                    pos = at + len(key)
            if missing:
                problems.append(f"output PDF: {len(missing)}/{len(units)} units absent or garbled, "
                                f"e.g. {missing[0][:60]!r}")
            if order:
                problems.append(f"output PDF: {len(order)} units out of reading order, e.g. {order[0][:60]!r}")
        runs = letter_runs(text)
        if runs:
            letters = sum(len(r.split()) for r in runs)
            problems.append(f"output PDF: {len(runs)} letter-split runs ({letters} single letters printed "
                            f"as separate words), e.g. {sorted(runs, key=len, reverse=True)[0][:50]!r}")
        vocab = {w for u in units for w in words(u)} | ONE_LETTER_WORDS
        vocab |= {w for w in words(Path(pdf_name).stem) if len(w) > 1}  # generated title page
        if ocr_calls:
            vocab |= OCR_WORDS
        ws = [w for w in words(text) if not w.isdigit()]
        stray = [w for w in ws if w not in vocab]
        if ws and len(stray) / len(ws) > .03:
            problems.append(f"output PDF: {len(stray)}/{len(ws)} words are not words of the source "
                            f"(letter-split or run-together), e.g. "
                            f"{sorted(set(stray), key=len, reverse=True)[:8]!r}")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: distributed-alignment paragraphs read as words and as separate paragraphs, every unit translated")
