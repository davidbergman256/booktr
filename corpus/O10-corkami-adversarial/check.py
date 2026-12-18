"""Oracle for O10-corkami-adversarial: corkami/collisions examples/collision1.pdf.

The file is Ange Albertini's MD5-colliding pair "spectre.pdf <-> meltdown.pdf":
the unmodified Meltdown paper (Lipp et al., USENIX Security 2018, 18 pages,
cairo-produced two-column born-digital text) with the Spectre paper's objects
carried along unused (catalog 1 0 R -> /Pages 2 0 R = Meltdown; 3 0 R = Spectre's
page tree, unreferenced), MD5 collision blocks inside the catalog and a wrong
startxref. Every viewer and pdfminer/pypdf/pikepdf/PDFium show the 18 Meltdown
pages. A user downloading the paper gets a perfectly ordinary article.

A correct app translates it. Offline it may stop only at the mock-limit
validation of --mock normal ("Untranslated") or of --mock pseudo ("footnote
markers changed"); never bad_pdf. The paper prints exactly three footnotes,
all with raised markers in the text layer:
  9  (p1, after "Daniel Genkin6,") "Work was partially done while the author ..."
  10 (p1, after "Meltdown")        "Using the practice of responsible disclosure ..."
  11 (p10)                          "https://github.com/IAIK/meltdown"
so no vision model is needed to "place" notes, and nothing else is a note:
  * Listing 1 (top of p5, line-numbered C code 1-3) and Listing 2 (top of p8,
    line-numbered assembly 1-7) with their captions are body content;
  * the hexdump Listings 3/4 on p18 ("79cbb80: 6c4c ...") are body/figure
    content, and the p18 section "A.2 Real-world Meltdown Exploit" follows;
  * nothing of the hidden Spectre document appears.
>= 90% of the words (>= 4 letters) of pages 1-17 must survive in the manuscript
(job_dir/book.json: headings + paragraphs + notes). Vector-figure labels and
running furniture may be dropped; the threshold allows for that.

Mock-independent evidence is also read from job_dir/chunks/ingest-p*.json (the
per-page extraction checkpoints), so the misread notes are reported even when
the run stops before book.json is written.
"""
from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
case = json.loads((HERE / "case.json").read_text("utf-8"))
problems: list[str] = []

TOKEN = re.compile(r"\[\[(?:FN|REF)\S*?:[^\]]*\]\]")
REAL_NOTES = {"9": "Work was partially done while the author", "10": "Using the practice of responsible disclosure",
              "11": "https://github.com/IAIK/meltdown"}


def norm(s: str) -> str:
    s = TOKEN.sub(" ", s or "")
    return re.sub(r"\s+", " ", s.replace("\u00ad", "")).strip()


def real_note(text: str) -> bool:
    return any(text.startswith(start) for start in REAL_NOTES.values())


# 1. Mock-independent: what the extraction stored as footnotes, page by page.
job = Path(report.get("job_dir", ""))
chunk_notes = []
for path in sorted((job / "chunks").glob("ingest-p*.json")) if job.is_dir() else []:
    data = json.loads(path.read_text("utf-8"))
    for note in data.get("footnotes") or []:
        chunk_notes.append((data.get("index", path.stem), note))
bogus = [(page, n) for page, n in chunk_notes if not real_note(norm(n.get("text", "")))]
if bogus:
    pages = sorted({p for p, _ in bogus}, key=lambda p: (str(type(p)), p))
    sample = "; ".join(f"p{p} {n.get('label')!r}: {norm(n.get('text'))[:60]!r}"
                       for p, n in bogus[:6])
    problems.append(f"extraction stored {len(bogus)} non-notes as footnotes on pages {pages} "
                    f"(code-listing / hexdump lines; the paper prints only notes 9, 10, 11): {sample}")
    swallowed = [(p, n) for p, n in bogus if len(norm(n.get("text", ""))) > 300]
    for p, n in swallowed:
        text = norm(n.get("text", ""))
        problems.append(f"p{p} bogus note {n.get('label')!r} swallowed {len(text)} chars of captions/body prose, "
                        f"ending {text[-70:]!r}")

# 2. Outcome.
exc = report.get("exception") or {}
detail = str(exc.get("detail") or exc.get("message") or "")
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError" and exc.get("code") == "validation"
              and ("Untranslated" in detail or "footnote markers changed" in detail))
if not report.get("success") and not mock_limit:
    why = ""
    if exc.get("code") == "bad_pdf" and "footnote" in detail:
        why = (" -- an ordinary born-digital paper is refused because lines of code listings / hexdumps were "
               "taken for footnotes that no printed marker references")
    problems.insert(0, f"outcome {exc.get('type')}/{exc.get('code')}: {detail[:240]}{why}")
    calls = report.get("api_calls") or {}
    if calls.get("OCR_ANCHORS"):
        problems.append(f"OCR_ANCHORS called {calls['OCR_ANCHORS']}x on a born-digital paper whose three "
                        f"footnote markers are all printed raised digits")
    print("FAIL:")
    for p in problems:
        print("  -", p)
    sys.exit(1)

# 3. The manuscript.
book_path = job / "book.json"
if not book_path.is_file():
    problems.append("no book.json (extraction never finished)")
else:
    book = json.loads(book_path.read_text("utf-8"))
    headings = [ch.get("heading") or "" for ch in book.get("chapters", [])]
    paragraphs = [p.get("text", "") for ch in book.get("chapters", []) for p in ch.get("paragraphs", [])]
    notes = list(book.get("footnotes", []))
    body = norm(" ".join(headings + paragraphs))
    note_texts = [norm(n.get("text", "")) for n in notes]

    for label, start in REAL_NOTES.items():
        if not any(t.startswith(start) for t in note_texts):
            problems.append(f"footnote {label} ({start!r}) missing")
    for n, t in zip(notes, note_texts):
        if not real_note(t):
            problems.append(f"extra note {n.get('id')} label {n.get('label')!r}: {t[:90]!r}")

    for needle, what in (("Meltdown: Reading Kernel Memory from User Space", "title (page 1)"),
                         ("raise_exception();", "Listing 1 line 1"),
                         ("the line below is never reached", "Listing 1 line 2"),
                         ("A toy example to illustrate side-effects of", "Listing 1 caption"),
                         ("Thus, our toy example cannot access the array in theory", "p5 left-column paragraph"),
                         ("we do not consider any other side channel for this example.", "p5 left-column paragraph"),
                         ("xor rax, rax", "Listing 2 line 2"),
                         ("jz retry", "Listing 2 line 6"),
                         ("The core of Meltdown. An inaccessible kernel", "Listing 2 caption"),
                         ("passwords and private keys, or any other valuable information", "p8 left-column paragraph"),
                         ("Memory dump showing HTTP Headers on Ubuntu", "Listing 3 caption (p18)"),
                         ("Real-world Meltdown Exploit", "p18 section A.2 heading"),
                         ("In this section, we present a real-world exploit", "p18 first paragraph"),
                         ("the exploit can simply traverse the levels down", "p18 last paragraph")):
        if needle not in body:
            where = next((t for t in note_texts if needle[:16] in t), None)
            problems.append(f"{what} {needle!r} missing from body" + (f" (it is in a footnote: {where[:80]!r})"
                                                                       if where else ""))
    if "Modern processors use branch prediction" in body or any(h.startswith("Spectre Attacks") for h in headings):
        problems.append("text of the hidden Spectre document (unreferenced colliding objects) reached the book")

    # Word coverage of pages 1-17 against the manuscript.
    import pymupdf  # toolsvenv

    src_doc = pymupdf.open(str(HERE / case["pdf"]))
    src = " ".join(src_doc[i].get_text() for i in range(min(17, src_doc.page_count)))
    src = re.sub(r"(\w)-\n(?=[a-z])", r"\1", src)

    def words(t: str) -> collections.Counter:
        return collections.Counter(w.lower() for w in re.findall(r"[A-Za-z]{4,}", t))

    sw = words(src)
    bw = words(TOKEN.sub(" ", " ".join(headings + paragraphs + [n.get("text", "") for n in notes])))
    total = sum(sw.values())
    kept = sum(min(c, bw[w]) for w, c in sw.items())
    if total and kept / total < 0.90:
        problems.append(f"only {kept}/{total} ({kept / total:.0%}) words of pages 1-17 survive in the manuscript")

if report.get("success"):
    out = report.get("output") or {}
    if (out.get("page_count") or 0) < 10:
        problems.append(f"output PDF has only {out.get('page_count')} pages for an 18-page paper")

if problems:
    print("FAIL:")
    for p in problems:
        print("  -", p)
    sys.exit(1)
print("OK")
