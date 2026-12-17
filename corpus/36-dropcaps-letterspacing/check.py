"""Oracle for 36-dropcaps-letterspacing.

Input (var_c.pdf, see make_pdf.py): a 4-page English novella exported from
Word ("The Keeper's Daughter") in classic book typography:
  * every chapter and every section break ("* * *") opens with a three-line
    DROP CAP -- the first letter is a separate ~50 pt glyph whose baseline is
    the third body line, lines 1-3 are indented beside it -- followed by a
    faux small-caps lead-in ("T" + "HE LAMP HAD been lit ...");
  * chapter labels, title page lines and the running header are letter-spaced
    with PDF character spacing (Tc), e.g. "C H A P T E R   O N E", with a
    plain word space and no space glyphs between letters;
  * a tracked italic pull quote ("Keep the light, whatever else is lost.").
Acrobat / Edge show an ordinary readable book. var_a / var_b are sibling
variants (no pull quote / two-line drop caps); this check works for all.

A correct app translates what the reader sees. Judged with --mock pseudo
(TRANSLATE returns "CZ: " + every Latin word of 2+ letters suffixed "š"):
  1. the run succeeds (ordinary digital book, nothing to refuse);
  2. manuscript (job_dir/book.json): every visible title line / chapter label /
     subtitle / paragraph / pull quote is ONE entry containing its words in
     order -- the drop cap joined to its word ("The", not "T he" or letter
     salad interleaving three lines), tracked text read as words ("Chapter
     One", not "C H A P T E R O N E" handed to the translator);
  3. output PDF text: each unit present in reading order (alphanumeric stream,
     ignoring the mock's "CZ:"/"š" marks, case and hyphenation);
  4. the running header is not book content: no unit printed more than twice
     (title-page lines may also appear on a generated cover / title);
  5. >= 95 % of the output's words are words of the source (no letter salad).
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
front = set(units[:3])  # title page lines: may also appear on a generated cover/title
problems: list[str] = []


def clean(s: str) -> str:
    s = re.sub(r"\[\[FN:[\w.-]+\]\]", "", s)
    s = s.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    s = re.sub(r"\bCZ:\s*", "", s).replace("š", "")
    return unicodedata.normalize("NFKC", s)


def norm(s: str) -> str:
    return "".join(ch for ch in clean(s).casefold() if ch.isalnum())


def words(s: str) -> list[str]:
    # apostrophes / quotes split words the same way on both sides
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
        entries += [p["text"] for p in ch.get("paragraphs", [])]
    entry_words = [words(e) for e in entries]
    broken = [u for u in units if not any(contains(ew, words(u)) for ew in entry_words)]
    if broken:
        drop = [u for u in broken if u in truth.get("dropcap_paragraphs", [])]
        tracked = [u for u in broken if u in truth.get("tracked", [])]
        sample = [e[:70] for e in entries
                  if re.search(r"(?:\b\w\b ){4}", e) or re.search(r"[a-z][A-Z]{1,2}[a-z]", e)][:3]
        problems.append(
            f"manuscript: {len(broken)}/{len(units)} visible units are not one intact entry "
            f"({len(drop)} drop-cap paragraphs, {len(tracked)} letter-spaced lines), "
            f"e.g. {broken[0][:60]!r}; suspicious entries: {sample!r}")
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
            problems.append(f"output PDF: {len(missing)}/{len(units)} units absent or scrambled "
                            f"(drop-cap lines interleaved), e.g. {missing[0][:60]!r}")
        if order:
            problems.append(f"output PDF: {len(order)} units out of reading order, e.g. {order[0][:60]!r}")
        # Short labels ("The Inspector") also occur inside prose; judge long units.
        dup = [u for u in units if len(u) >= 20
               and stream.count(norm(u)) > units.count(u) + (1 if u in front else 0)]
        if dup:
            problems.append(f"output PDF: {len(dup)} units printed more than allowed (running header "
                            f"kept as content?), e.g. {dup[0][:40]!r} x{stream.count(norm(dup[0]))}")
        vocab = {w for u in units for w in words(u)}
        # the generated title page may print the file name
        vocab |= {w for w in words(Path(pdf_name).stem) if len(w) > 1}
        ws = [w for w in words(text) if not w.isdigit()]
        stray = [w for w in ws if w not in vocab]
        if ws and len(stray) / len(ws) > .05:
            problems.append(f"output PDF: {len(stray)}/{len(ws)} words are not words of the source "
                            f"(letter salad / single letters), e.g. {sorted(set(stray))[:10]!r}")

if problems:
    print("FAIL:\n  - " + "\n  - ".join(problems))
    sys.exit(1)
print("OK: drop caps joined, letter-spaced lines read as words, every unit translated intact")
