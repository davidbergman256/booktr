"""Oracle for FB07-ornament-image-initials.

Input (var_a.pdf, see make_pdf.py): a 4-page illustrated library e-book
("The Keeper of Gull Rock"), laid out like a browser print of a Gutenberg HTML
edition. Every chapter opens with a DECORATED INITIAL: a small picture of the
first letter on an ornamental ground (red letter, vines, border), floated left
beside the first three lines. The letter exists ONLY as artwork: the text layer
starts with the rest of the word ("he lamp had been lit ..."), or with the next
word when the initial is a whole word ("I had never seen" -> "had never seen",
"A storm came" -> "storm came"). The letter is machine-readable: in var_a / var_c
each initial is a tagged /Figure whose /Alt is the letter (Chrome / Word / InDesign
tagged export); in var_b the picture sits in /Span <</ActualText (T)>> marked
content (LaTeX lettrine + accsupp). var_c draws the initials as vector outlines.
One genuine illustration (lighthouse plate, ~330x220 pt) with a caption.

A correct app gives the reader the whole text in Czech. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word of 2+ letters suffixed "š"):
  1. the run succeeds (ordinary digital book);
  2. manuscript (job_dir/book.json): every visible unit (title lines, chapter
     labels/titles, paragraphs, caption) is inside one entry with its words in
     order -- in particular each opening paragraph starts with its decorated
     letter ("The lamp", "I had never", "A storm"), not with the remainder;
  3. output PDF text: every unit present, in reading order (ignoring "CZ:"/"š",
     case, hyphenation);
  4. the English initials are not reprinted as pictures: the output holds
     exactly one picture, the plate, intact (>= 150 pt wide, aspect ~1.5) --
     a red "T"/"I"/"A" picture above a Czech paragraph is an English
     illustration of nothing (and duplicates the restored letter).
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
truth_name = Path(pdf_name).with_suffix(".json").name
truth = json.loads((HERE / (truth_name if (HERE / truth_name).is_file() else case["truth"])).read_text("utf-8"))
units: list[str] = truth["units"]
dropcaps: list[str] = truth["dropcap_paragraphs"]
problems: list[str] = []


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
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
        entries += [p.get("text") or "" for p in ch.get("paragraphs", [])]
    entry_words = [words(e) for e in entries]
    lost = []
    for para in dropcaps:
        head = words(para)[:4]
        if not any(contains(ew, head) for ew in entry_words):
            got = next((e[:40] for e in entries if contains(words(e), words(para)[1:4])
                        or contains(words(e), [words(para)[0][1:]] + words(para)[1:3])), None)
            lost.append(f"{' '.join(head)!r} -> {got!r}")
    if lost:
        problems.append(f"manuscript: {len(lost)}/{len(dropcaps)} chapter openings lost their decorated "
                        f"initial letter/word: {lost}")
    broken = [u for u in units if u not in dropcaps and not any(contains(ew, words(u)) for ew in entry_words)]
    if broken:
        problems.append(f"manuscript: {len(broken)} other visible units missing/split, e.g. {broken[0][:60]!r}")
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
            pictures = [(i, info["bbox"]) for i, page in enumerate(doc) for info in page.get_image_info()]
            pictures += [(i, d["rect"]) for i, page in enumerate(doc) for d in page.get_drawings()
                         if d["rect"].width >= 15 and d["rect"].height >= 15 and d.get("fill") is not None
                         and d["rect"].width < page.rect.width * .9]
        stream = norm(text)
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
            problems.append(f"output PDF: {len(missing)}/{len(units)} units absent "
                            f"({sum(u in dropcaps for u in missing)} chapter openings), e.g. {missing[0][:50]!r}")
        if order:
            problems.append(f"output PDF: {len(order)} units out of reading order, e.g. {order[0][:60]!r}")

        def size(b):
            return (b[2] - b[0], b[3] - b[1])

        plates = [(i, b) for i, b in pictures if size(b)[0] >= 150]
        small = [(i, [round(v) for v in size(b)]) for i, b in pictures if size(b)[0] < 150]
        if small:
            problems.append(f"output PDF: {len(small)} decorated initials (English letters) reprinted as "
                            f"pictures (page, w x h): {small}")
        if len(plates) != truth.get("plates", 1):
            problems.append(f"output PDF: expected {truth.get('plates', 1)} plate picture, found {len(plates)}")
        for i, b in plates:
            w, h = size(b)
            if not 1.3 <= w / max(h, 1) <= 1.7:
                problems.append(f"output PDF: plate on page {i} distorted/cut ({w:.0f}x{h:.0f} pt)")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: decorated initials read as letters, not reprinted; every unit translated in order; plate intact")
