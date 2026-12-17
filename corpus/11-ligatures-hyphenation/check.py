"""Oracle for 11-ligatures-hyphenation.

Input: a 7-page pocket-paperback chapter (4.33x6.75 in, justified, STIX Two
Text) whose text layer uses typographic ligature glyphs mapped to U+FB00..FB04
(ff fi fl ffi ffl) and heavy end-of-line hyphenation, including a word split
across every page break, compound words broken at their own hyphen before a
capital ("pre-|Victorian", "non-|European") and before lower case
("hide-|geld", "twelfth-|century"). Alternating running headers and a folio
~10 mm from the bottom edge. Variants (make_pdf.py VARIANT):
  ascii  - every hyphen is U+002D            (Word / LaTeX)
  shy    - line-end hyphens U+00AD, compounds U+002D (InDesign / e-book)
  u2010  - every hyphen is U+2010 HYPHEN     (case PDF; Quartz / Pages style)
  shyall - every hyphen, compound ones too, U+00AD (reverse-cmap ToUnicode)

A correct app reconstructs the author's paragraphs exactly as a reader sees
them. Judged on the extracted manuscript (job_dir/book.json) and, when the run
succeeds, on the output PDF:
  * the only chapter heading is the real one (folios/running heads are not
    chapters or prose);
  * there are exactly the 15 printed paragraphs, each one paragraph even when
    it continues over a page turn;
  * a word split at a line end or page end is rejoined without a hyphen or a
    space ("influence", not "inf- luence" / "inf-luence" / "inf‐ luence");
  * a compound split at its own hyphen keeps a visible hyphen and no space
    before a capital ("pre-Victorian"); before lower case either form is fine
    ("hide-geld" or "hidegeld") -- that ambiguity is not held against the app;
  * no soft hyphen (U+00AD) survives in prose: mid-line it was printed as a
    real hyphen, at a line end it must have been resolved;
  * ligature presentation forms are expanded (no U+FB00..U+FB06 in prose
    handed to translation, glossary, memory or narration).
Outcome: success, or -- only because the offline mock returns English text
prefixed with "CZ:", which the app (correctly) flags as untranslated -- a
BookTrError('validation', 'Untranslated ...'). Any other refusal, unhandled
exception or timeout is a failure; this PDF is an ordinary book chapter.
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
truth_file = HERE / case["truth"]
pdf_name = Path(report.get("pdf", "")).name
if re.fullmatch(r"v_\w+\.pdf", pdf_name) and (HERE / pdf_name.replace(".pdf", ".json")).is_file():
    truth_file = HERE / pdf_name.replace(".pdf", ".json")  # same oracle for every variant
truth = json.loads(truth_file.read_text("utf-8"))
problems: list[str] = []
LIGATURES = re.compile("[ﬀ-ﬆ]")


def clean(s: str) -> str:
    """Reader-equivalent form: NFKC (ligatures), visible hyphen variants -> '-', single spaces."""
    s = unicodedata.normalize("NFKC", s).replace("‐", "-").replace("‑", "-")
    return re.sub(r"\s+", " ", s).strip()


def pattern(par: str) -> re.Pattern:
    out = []
    for i, ch in enumerate(par):
        if ch == "-" and 0 < i < len(par) - 1 and par[i - 1].isalpha() and par[i + 1].isalpha():
            out.append("-?" if par[i + 1].islower() else "-")
        elif ch == " ":
            out.append(" ")
        else:
            out.append(re.escape(ch))
    return re.compile("".join(out))


def show(s: str, n=90) -> str:
    return repr(s if len(s) <= n else s[:n] + "...")


exc = report.get("exception") or {}
mock_limit = (not report.get("success") and exc.get("type") == "BookTrError"
              and exc.get("code") == "validation" and "Untranslated" in str(exc.get("detail"))
              and report.get("mock") == "normal")
if not report.get("success") and not mock_limit:
    problems.append(f"run did not succeed: {exc.get('type')} code={exc.get('code')} "
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

book_path = Path(report.get("job_dir", "")) / "book.json"
if not book_path.is_file():
    problems.append("no book.json: extraction never completed")
else:
    book = json.loads(book_path.read_text("utf-8"))
    headings = [ch.get("heading", "") for ch in book.get("chapters", []) if ch.get("heading")]
    paras = [p["text"] for ch in book.get("chapters", []) for p in ch.get("paragraphs", [])]

    # 1. Headings: only the real chapter title.
    extra = [h for h in headings if clean(h) != clean(truth["heading"])]
    if extra:
        problems.append(f"{len(extra)} spurious chapter heading(s) (folios / running heads / prose): "
                        f"{[show(h, 50) for h in extra[:8]]}")
    if not any(clean(h) == clean(truth["heading"]) for h in headings):
        problems.append(f"real chapter heading {truth['heading']!r} missing; headings={headings[:5]}")

    # 2. Ligature presentation forms and soft hyphens in manuscript text.
    lig = [t for t in headings + paras if LIGATURES.search(t)]
    if lig:
        problems.append(f"ligature codepoints U+FB00-FB06 left in {len(lig)} manuscript entries "
                        f"(e.g. {show(lig[0], 60)}); expand them to plain letters")
    shy = [t for t in paras if "­" in t]
    if shy:
        snippets = [m.group(0) for t in shy for m in re.finditer(r"\S*­\S*(?: \S+)?", t)]
        problems.append(f"soft hyphen U+00AD left in {len(shy)} paragraph(s): {[repr(s) for s in snippets[:6]]}")

    # 3. Paragraph integrity: exactly the printed paragraphs, words rejoined.
    got = [clean(p).replace("­", "") for p in paras]
    if len(got) != len(truth["paragraphs"]):
        problems.append(f"expected {len(truth['paragraphs'])} paragraphs, book.json has {len(got)} "
                        f"(page turns split paragraphs or margins became prose)")
    stream = "\n".join(got)
    missing = []
    for n, par in enumerate(truth["paragraphs"], start=1):
        pat = pattern(par)
        if not any(pat.fullmatch(g) for g in got):
            # locate the damage: first truth word sequence not found verbatim
            words = par.split()
            bad = []
            for i in range(len(words) - 1):
                pair = pattern(words[i] + " " + words[i + 1])
                if not pair.search(stream):
                    bad.append(words[i] + " " + words[i + 1])
            missing.append(f"P{n}" + (f" broken near {bad[:3]}" if bad else " split/merged"))
    if missing:
        problems.append(f"{len(missing)}/{len(truth['paragraphs'])} paragraphs not reconstructed exactly: "
                        + "; ".join(missing[:10]))
    # Show concrete hyphenation damage independent of paragraph boundaries.
    damage = sorted(set(re.findall(r"[^\W\d_]+[-‐­] [a-z][^\W\d_]*|[^\W\d_]+- [A-Z][^\W\d_]*",
                                   "\n".join(paras))))
    if damage:
        problems.append(f"{len(damage)} hyphen+space word fragments in prose: {damage[:10]}")

# 4. Output PDF (only when the run succeeded).
if report.get("success"):
    out_pdf = report.get("output_pdf")
    if not out_pdf or not Path(out_pdf).is_file():
        problems.append("success reported but no output PDF")
    else:
        import pdfplumber
        with pdfplumber.open(out_pdf) as pdf:
            text = "\n".join(page.extract_text() or "" for page in pdf.pages)
        # drop folio lines so paragraphs that cross an output page still match
        text = "\n".join(line for line in text.splitlines() if not re.fullmatch(r"\s*\d{1,4}\s*", line))
        flat = "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())
        lost = [n for n, par in enumerate(truth["paragraphs"], start=1)
                if "".join(c for c in unicodedata.normalize("NFKC", par).casefold() if c.isalnum()) not in flat]
        if lost:
            problems.append(f"output PDF lacks paragraphs {lost}")
        if text.count("CZ:") < len(truth["paragraphs"]):
            problems.append(f"output PDF has {text.count('CZ:')} translated paragraphs, expected "
                            f">= {len(truth['paragraphs'])}")

if problems:
    print("FAIL 11-ligatures-hyphenation:")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK 11-ligatures-hyphenation")
