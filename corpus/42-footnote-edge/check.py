"""Oracle for 42-footnote-edge.

Input: a 6x9 in book chapter (Liberation Serif 10.5 pt body, 8.5 pt notes,
raised 6.5 pt markers) made by make_pdf.py. Variants (truth in VARIANT.json):
  endnote (case PDF) - Word "Save as PDF": numeric footnotes restarting on every
            page; a long note split at the foot of page 1 and continued on page 2
            under Word's full-width continuation separator; Word "end of
            document" endnotes (raised lowercase roman i, ii, iii in the prose,
            endnote text printed right after the last paragraph under a short
            rule); a printed reference "1" on the last page whose note is missing.
  sym     - pdfTeX: Chicago symbol notes restarting per page (* † ‡ § ‖ ¶), the
            footnote rule is a filled 0.4 pt rectangle (\\footnoterule), split note.
  num     - like sym but numeric labels and Word stroked separators.

A correct app keeps the author's prose and the notes apart and intact:
  * outcome: success, or (offline mock only) BookTrError validation
    "Untranslated" from --mock normal, or "footnote markers changed" from the
    stock --mock pseudo (it rewrites [[FN:..]] tokens); never another error;
  * the manuscript handed to translation (job_dir/book.json) has exactly the
    printed body prose, in order: no note text spliced into body paragraphs,
    no lost words, no printed note marker glued onto a word ("sound.i",
    "weeks.‖") - a marker whose note is missing may stay or go;
  * every printed note (footnotes and endnotes) is exactly one note, with its
    complete text (a note continued on the next page is joined, nothing from
    another note or endnote appended), anchored right after the word that
    carries its marker. Endnotes may instead be kept as trailing body text
    (a "Notes" section) as long as the prose markers are not glued to words;
  * if the run succeeds, the Czech PDF shows every paragraph and every note.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
pdf_name = Path(report.get("pdf", "")).name
truth_path = HERE / pdf_name.replace(".pdf", ".json")
if not truth_path.is_file():
    truth_path = HERE / case["pdf"].replace(".pdf", ".json")
truth = json.loads(truth_path.read_text("utf-8"))
TOKEN = re.compile(r"\[\[FN:([\w.-]+)\]\]")
problems: list[str] = []


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u00ad", "")).strip()


def show(s, n=110):
    s = str(s)
    return repr(s if len(s) <= n else s[:n] + "...")


exc = report.get("exception") or {}
detail = str(exc.get("detail") or exc.get("message") or "")
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError" and exc.get("code") == "validation"
              and ("Untranslated" in detail
                   or (report.get("mock") == "pseudo" and "footnote markers changed" in detail)))
if not report.get("success") and not mock_limit:
    print(f"FAIL: outcome {exc.get('type')}/{exc.get('code')}: {show(exc.get('message'), 300)}")
    sys.exit(1)

book_path = Path(report.get("job_dir", "")) / "book.json"
if not book_path.is_file():
    print("FAIL: no book.json (extraction never finished)")
    sys.exit(1)
book = json.loads(book_path.read_text("utf-8"))
paragraphs = [p["text"] for ch in book["chapters"] for p in ch["paragraphs"]]
headings = [ch.get("heading") or "" for ch in book["chapters"]]
notes = {n["id"]: n for n in book.get("footnotes", [])}
body = " ".join(paragraphs)

# ---- notes -------------------------------------------------------------
expected = [dict(n, kind="footnote") for n in truth["notes"]] + [dict(n, kind="endnote") for n in truth["endnotes"]]
by_text: dict[str, list[str]] = {}
for ident, note in notes.items():
    by_text.setdefault(norm(note["text"]), []).append(ident)
endnotes_in_body = set()
matched_ids = set()
for exp in expected:
    text = norm(exp["text"])
    ids = by_text.get(text, [])
    if len(ids) == 1:
        ident = ids[0]
        matched_ids.add(ident)
        anchor = re.escape(exp["anchor"])
        if not re.search(anchor + r"\s?\[\[FN:" + re.escape(ident) + r"\]\]", body):
            where = [m.start() for m in re.finditer(re.escape(f"[[FN:{ident}]]"), body)]
            ctx = [body[max(0, w - 40):w + 25] for w in where]
            problems.append(f"{exp['kind']} {exp['label']} (page {exp.get('page', '-')}) is not anchored after "
                            f"{exp['anchor']!r}: {ctx or 'no reference token in the prose'}")
        continue
    if exp["kind"] == "endnote" and any(text in norm(p) for p in paragraphs[-4:]):
        endnotes_in_body.add(exp["key"])
        continue
    holders = [i for i, n in notes.items() if text[:40] in norm(n["text"])]
    if holders and text.startswith(norm(notes[holders[0]]["text"])):
        problems.append(f"{exp['kind']} {exp['label']} (page {exp.get('page', '-')}) is truncated (its continuation on "
                        f"the next page is not joined): ends {show(notes[holders[0]]['text'][-70:])}")
    elif holders and norm(notes[holders[0]]["text"]).startswith(text):
        problems.append(f"{exp['kind']} {exp['label']} (page {exp.get('page', '-')}) has foreign text appended: "
                        f"{show(norm(notes[holders[0]]['text'])[len(text):], 170)}")
    elif holders:
        problems.append(f"{exp['kind']} {exp['label']} (page {exp.get('page', '-')}) is not its own complete note; "
                        f"found inside {holders[0]}: {show(notes[holders[0]]['text'][-160:], 170)}")
    elif text[:40] in norm(body):
        problems.append(f"{exp['kind']} {exp['label']} (page {exp.get('page', '-')}) became body prose")
    else:
        # Truncated or split: report the best partial match.
        part = next((i for i, n in notes.items() if norm(n["text"])[:40] == text[:40]), None)
        problems.append(f"{exp['kind']} {exp['label']} (page {exp.get('page', '-')}) is missing or incomplete"
                        + (f": book has {show(notes[part]['text'][-90:])}" if part else ""))
for ident, note in notes.items():
    if ident not in matched_ids and not any(norm(note["text"]) in norm(e["text"]) for e in expected):
        problems.append(f"extra/merged note {ident} label {note.get('label')!r}: {show(note['text'][-160:], 170)}")

# ---- body prose ----------------------------------------------------------
dangling = {(d["anchor"], d["label"]) for d in truth["dangling"]}
marked = {}  # anchor word -> label of a marker whose note exists (must never be glued)
for exp in expected:
    marked[exp["anchor"]] = exp["label"]
want = []
for par in truth["paragraphs"]:
    want.extend(par.split())
endnote_words = []
for exp in truth["endnotes"]:
    if exp["key"] in endnotes_in_body:
        endnote_words.extend([exp["label"], *exp["text"].split()])
got = TOKEN.sub(" ", body).split()
cleaned = []
glued = 0
for k, g in enumerate(got):
    prev = cleaned[-1] if cleaned else None
    hit = next(((anc, lab) for anc, lab in dangling if g == anc + lab), None)
    if hit:
        cleaned.append(hit[0])  # an unlinked printed marker may stay glued
        continue
    if prev is not None and (prev, g) in dangling:
        continue  # or stand apart
    hit = next(((anc, lab) for anc, lab in marked.items() if g == anc + lab), None)
    if hit:
        if glued < 4:
            problems.append(f"note marker {hit[1]!r} glued onto the prose word: {g!r} "
                            f"(context {show(' '.join(got[max(0, k - 6):k + 3]))})")
        glued += 1
        cleaned.append(hit[0])
        continue
    if prev is not None and marked.get(prev) == g:
        continue  # a separate marker token (endnotes kept as body text)
    cleaned.append(g)
want_all = want + endnote_words
import difflib
ops = [op for op in difflib.SequenceMatcher(None, want_all, cleaned, autojunk=False).get_opcodes() if op[0] != "equal"]
for tag, a0, a1, b0, b1 in ops[:5]:
    before = " ".join(want_all[max(0, a0 - 5):a0])
    if tag == "insert":
        problems.append(f"foreign text in body prose after {show(before, 60)}: {show(' '.join(cleaned[b0:b1]), 170)}")
    elif tag == "delete":
        problems.append(f"body prose lost after {show(before, 60)}: {show(' '.join(want_all[a0:a1]), 170)}")
    else:
        problems.append(f"body prose changed after {show(before, 60)}: expected {show(' '.join(want_all[a0:a1]), 80)}"
                        f" got {show(' '.join(cleaned[b0:b1]), 80)}")

# ---- rendered output -------------------------------------------------------
if report.get("success"):
    import pymupdf

    out = Path(report.get("output_pdf") or "")
    if not out.is_file():
        problems.append("success reported but no output PDF")
    else:
        doc = pymupdf.open(out)
        text = re.sub(r"-\s*\n", "", " ".join(page.get_text() for page in doc)).replace("š", "")
        text = norm(text.replace("\u2019", "'"))
        for par in truth["paragraphs"]:
            if " ".join(par.split()[:4]) not in text:
                problems.append(f"output PDF lacks paragraph {show(par[:60])}")
        for exp in expected:
            if " ".join(exp["text"].split()[:4]) not in text:
                problems.append(f"output PDF lacks {exp['kind']} {show(exp['text'][:60])}")
        if text.count("CZ:") < len(truth["paragraphs"]):
            problems.append(f"output PDF has only {text.count('CZ:')} translated blocks")

if problems:
    print(f"FAIL ({len(problems)} problems):")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK: prose and every footnote/endnote intact and anchored"
      + (" (stopped at mock-limit validation)" if mock_limit else ""))
