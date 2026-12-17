"""Oracle for 08-two-column-academic.

Input: a 4-5 page two-column journal article (full-width title + abstract,
justified columns sharing one baseline grid, alternating running headers with
folios, first-page DOI footer, column footnotes, a figure spanning both
columns, Greek/maths symbols and Czech/French diacritics, references).

A correct app reads each column top-to-bottom before the next one. Judged on
the extracted manuscript (job_dir/book.json) and, when the run succeeds, on
the output PDF:
  * every body paragraph, the abstract and every caption appear as one
    contiguous run of text in reading order (column interleaving fails this);
  * the title is not split into two chapters;
  * footnote bodies are exactly the printed notes (no body prose swallowed
    from the neighbouring column);
  * the running header with the folio is not injected as prose;
  * the figure is kept once; Greek letters and diacritics survive.
Outcome: success, or -- only because the offline mock returns English text
prefixed with "CZ:", which the app (correctly) flags as untranslated -- a
BookTrError('validation', 'Untranslated ...'). Any other refusal, unhandled
exception or timeout is a failure; this PDF is a perfectly ordinary paper.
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
truth = json.loads((HERE / case["truth"]).read_text("utf-8"))
problems: list[str] = []


def strip_markup(s: str) -> str:
    s = re.sub(r"<super>[^<]*</super>", "", s)
    s = re.sub(r"<sub>([^<]*)</sub>", r"\1", s)
    return re.sub(r"<[^>]+>", "", s).replace("&nbsp;", " ")


def norm(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = unicodedata.normalize("NFKC", s).casefold()
    return "".join(ch for ch in s if ch.isalnum())


exc = report.get("exception") or {}
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError"
              and exc.get("code") == "validation" and "Untranslated" in str(exc.get("detail"))
              and report.get("mock") == "normal")
if not report.get("success") and not mock_limit:
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail'))[:200]!r}")

job_dir = Path(report.get("job_dir", ""))
book_path = job_dir / "book.json"
if not book_path.is_file():
    problems.append("no book.json: extraction never completed")
else:
    book = json.loads(book_path.read_text("utf-8"))
    units = []  # (kind, text) in book order
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            units.append(("heading", ch["heading"]))
        for p in ch.get("paragraphs", []):
            units.append(("paragraph", p["text"]))
    stream = "".join(norm(t) for _, t in units)
    notes = [n.get("text", "") for n in book.get("footnotes", [])]

    # 1. Reading order: each paragraph/caption/abstract contiguous, in order.
    expected = ([("abstract", truth["abstract"])]
                + [(f"body paragraph {i + 1}", t) for i, t in enumerate(truth["paragraphs"])]
                + [(f"caption {i + 1}", t) for i, t in enumerate(truth["captions"])])
    missing = []
    for label, text in expected:
        if norm(strip_markup(text)) not in stream:
            missing.append(label)
    if missing:
        problems.append(f"{len(missing)}/{len(expected)} source paragraphs are not contiguous in the "
                        f"extracted manuscript (column interleaving / lost text): {missing[:8]}")
    body_only = [norm(strip_markup(t)) for t in truth["paragraphs"]]
    pos, out_of_order = 0, 0
    for t in body_only:
        at = stream.find(t, pos)
        if at < 0:
            if t in stream:
                out_of_order += 1
            continue
        pos = at + len(t)
    if out_of_order:
        problems.append(f"{out_of_order} body paragraphs appear out of reading order")

    # 2. Title not split into separate chapters/paragraphs.
    t_norm = norm(truth["title"])
    if not any(t_norm in norm(t) for _, t in units) and t_norm not in norm(book.get("title") or ""):
        pieces = [t for kind, t in units if kind == "heading"][:3]
        problems.append(f"title is split or lost; headings start with {pieces!r}")

    # 3. Footnotes exactly the printed notes.
    for fn in truth["footnotes"]:
        body = norm(fn.split(" ", 1)[1])
        hits = [n for n in notes if body[:40] in norm(n)]
        if not hits:
            problems.append(f"footnote missing: {fn[:60]!r}")
        elif not any(len(norm(n)) <= len(body) * 1.05 + 3 for n in hits):
            problems.append(f"footnote swallowed neighbouring-column prose: {hits[0][:200]!r}")
    for note in notes:
        if not any(norm(fn.split(' ', 1)[1])[:40] in norm(note) for fn in truth["footnotes"]):
            problems.append(f"spurious footnote (body/reference text taken as a note): {note[:120]!r}")

    # 4. Running header with folio must not be prose.
    leaked = [t for _, t in units if "lindqvistetaljournaloffluvial" in norm(t)]
    if leaked:
        problems.append(f"running header injected as prose {len(leaked)}x, e.g. {leaked[0][:90]!r}")

    # 5. Figures kept once.
    figs = len(truth["captions"])
    if (book.get("images") is not None) and len(book.get("images") or []) != figs:
        problems.append(f"expected {figs} figure(s) in the manuscript, got {len(book.get('images') or [])}")

    # 6. Mixed scripts.
    joined = " ".join(t for _, t in units) + " ".join(notes)
    for needle in ("θ", "ρ", "τ", "Dvořák", "Rhône", "Müller"):
        if needle not in joined:
            problems.append(f"character sequence {needle!r} lost in extraction")

# 7. Output PDF when the run succeeded.
if report.get("success"):
    try:
        import pymupdf
        doc = pymupdf.open(report["output_pdf"])
        text = "\n".join(page.get_text() for page in doc)
        images = sum(len(page.get_images(full=True)) for page in doc)
        if images < len(truth["captions"]):
            problems.append(f"output PDF has {images} images, expected >= {len(truth['captions'])}")
        if "�" in text:
            problems.append("output PDF contains U+FFFD replacement characters")
        flat = norm(text)
        if report.get("mock") in ("normal", "echo"):
            lost = [i + 1 for i, t in enumerate(truth["paragraphs"]) if norm(strip_markup(t)) not in flat]
            if lost:
                problems.append(f"output PDF lacks contiguous text of body paragraphs {lost[:10]}")
        if report.get("mock") == "normal" and text.count("CZ:") < len(truth["paragraphs"]):
            problems.append(f"only {text.count('CZ:')} translated paragraphs in output")
    except Exception as e:  # noqa: BLE001
        problems.append(f"cannot read output PDF: {e!r}")

if problems:
    print("FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK" + (" (validation refusal accepted: offline mock echoes English)" if mock_limit else ""))
