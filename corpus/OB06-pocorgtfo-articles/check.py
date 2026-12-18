"""Oracle for OB06-pocorgtfo-articles: PoC||GTFO 15:11 "X86 is Turing-Complete without Data Fetches".

Run: toolsvenv/bin/python check.py report.json   (harness --mock pseudo)

Input: angea/pocorgtfo contents/articles/15-11.pdf, a clean born-digital
pdfTeX article (2 Letter pages, issue pages 87-88). Two justified columns of
10 pt prose with 7 pt typewriter x86/NASM listings (mnemonic and operands
tab-aligned, so a listing line has a wide gap inside it), one footnote (43)
and folios 87/88. Every glyph has a correct text layer.

A correct Windows app translates it from that layer and reports success with
a readable Czech PDF:
  * every prose paragraph is read column by column: its words stay together
    and in order in the manuscript (not interleaved line by line with the
    other column or with code from the other column);
  * the only heading is the article title (the byline may be one too); no
    prose sentence, code label or folio ("88") becomes a chapter heading;
  * no page is sent to OCR (perfect text layer);
  * no garbage tokens: output words come from the source (no letters of two
    columns shuffled into one word such as ".foirnwcard.seeekc.xinc");
  * the footnote text survives, without its marker glued on ("43git");
  * >= 90 % of the source prose words are printed in the output PDF.
Code listings themselves are not judged word by word (keeping a listing as
monospace text or as a picture are both acceptable), and the folios may go.

Pseudo mock: Latin words of translated text end in "š". The stock --mock
pseudo also appends "š" to the FN inside [[FN:fn-..]], so BookTr (rightly)
stops a footnoted book at validation "footnote markers changed". On that
outcome the pipeline is re-run with ./local_run.py (same snapshot, same mock
but note tokens kept) and that run is judged.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
PDF_NAME = "15-11.pdf"
problems: list[str] = []

TITLE = "15:11 X86 is Turing-Complete without Data Fetches"
BYLINE = "by Chris Domas"
FOOTNOTE = "git clone https://github.com/xoreaxeaxeax/tiresias || unzip pocorgtfo15.pdf tiresias.zip"
PROSE = [
    "One might expect that to compute, we must first somehow access data. Even the most primitive Tur- ing "
    "tarpits generally provide some type of load and store operation. It may come as a surprise, then, that most "
    "modern architectures are Turing-complete without reading data at all!",
    "We begin with the (somewhat uninspiring) ob- servation that the effect of any traditional data fetch can be "
    "accomplished with a pure instruction fetch instead.",
    "That fetch in pure code would be a move sourced from an immediate value.",
    "With this, let us then model memory as an array of \u201cfetch cells,\u201d which load data through "
    "instruction fetches alone.",
    "So to read a memory cell, without a data fetch, we\u2019ll jmp to these cells after saving a return address. "
    "By using a jmp, rather than a traditional function call, we can avoid the indirect data fetches from the "
    "stack that occur during a ret.",
    "A data write, then, could simply modify the im- mediate used in the read instruction.",
    "Of course, for a proof of concept, we should actu- ally compute something, without reading data. As is "
    "typical in this situation, the BrainFuck language is an ideal candidate for implementation \u2014 our fetch "
    "cells can be easily adapted to fit the BF memory model.",
    "Reads from the BF memory space are performed through a jmp to the BF data cell, which loads an immediate, "
    "and jumps back. Writes to the BF memory space are executed as self modifying code, overwriting the "
    "immediate value loaded by the data cell. To satisfy our \u201cno data fetch\u201d requirement, we should "
    "implement the BrainFuck interpreter without a stack. The I/O BF instructions (. and ,), which use an int "
    "0x80, will, at some point, use data reads of course, but this is merely a result of the Linux im- "
    "plementation of I/O.",
    "First, let us create some macros to help with the simulated data fetches:",
    "Next, we\u2019ll compose the skeleton of a basic BF interpreter:",
    "Then, we\u2019ll implement each BF instruction with- out data fetches.",
    "Finally, let us construct the unusual memory tape and system state. In its data-fetchless form, it looks "
    "like this.",
    "For brevity, we\u2019ve omitted the I/O functionality from this description, but the complete interpreter "
    "source code is available",
    "And behold! a functioning Turing machine on x86, capable of execution without ever touching the data read "
    "pipeline. Practical applications are nonex- istent.",
]


def norm(s: str) -> str:
    """Letters and digits only, casefolded; pseudo-mock marks and note tokens removed."""
    s = re.sub(r"\[\[(?:FN|REF):[^\]]*\]\]", "", s)
    s = re.sub(r"CZ:\s*", "", s)
    s = unicodedata.normalize("NFKC", s).replace("š", "").casefold()
    return "".join(ch for ch in s if ch.isalnum())


def words(s: str) -> list[str]:
    s = re.sub(r"\[\[(?:FN|REF):[^\]]*\]\]", " ", s)
    s = re.sub(r"CZ:\s*", " ", s)
    s = unicodedata.normalize("NFKC", s).replace("š", "")
    out = []
    for tok in s.split():
        n = "".join(ch for ch in tok.casefold() if ch.isalnum())
        if n:
            out.append(n)
    return out


def finish() -> None:
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print("OK")
    sys.exit(0)


def is_mock_limit(r: dict) -> bool:
    exc = r.get("exception") or {}
    return (not r.get("success") and r.get("mock") == "pseudo" and exc.get("code") == "validation"
            and "footnote markers changed" in str(exc.get("detail") or exc.get("message") or ""))


def rerun(r: dict) -> dict | None:
    """Re-run the same snapshot with note tokens kept by the pseudo mock."""
    module = Path(r.get("booktr_module") or "")
    snap = module.parents[3] if len(module.parents) > 3 else None
    if not snap or not (snap / "src").is_dir():
        problems.append(f"cannot locate snapshot from booktr_module={module}")
        return None
    out = HERE / "runs" / f"rerun-{snap.name}"
    env = dict(os.environ, PYTHONPATH=f"{snap}/src:{snap}/tests")
    py = os.environ.get("BOOKTR_PY", "/home/user/harden/appvenv/bin/python")
    src = Path(r.get("pdf") or HERE / PDF_NAME)
    if not src.is_file():
        src = HERE / PDF_NAME
    subprocess.run([py, str(HERE / "local_run.py"), str(src), "--out", str(out), "--mock", "pseudo",
                    "--timeout", "300"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   timeout=400, check=False)
    try:
        return json.loads((out / "report.json").read_text("utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"re-run with local_run.py produced no report: {exc!r}")
        return None


def main() -> None:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    label = "stock"
    if is_mock_limit(report):
        report = rerun(report)
        label = "local_run"
        if report is None:
            finish()

    if not report.get("success"):
        exc = report.get("exception") or {}
        problems.append(f"[{label}] no success on a clean born-digital article: {exc.get('type')} "
                        f"code={exc.get('code')} detail={str(exc.get('detail'))[:300]}")
        finish()

    calls = report.get("api_calls") or {}
    if calls.get("OCR"):
        problems.append(f"[{label}] born-digital pages sent to OCR: {calls}")

    job = Path(report.get("job_dir") or "")
    try:
        book = json.loads((job / "book.json").read_text("utf-8"))
        final = json.loads((job / "final.json").read_text("utf-8"))
    except (OSError, ValueError) as exc:
        problems.append(f"[{label}] cannot read job book.json/final.json: {exc!r}")
        finish()

    # ---- headings: only the article title (and byline)
    allowed = {norm(TITLE), norm(BYLINE), norm(TITLE + BYLINE)}
    bad_heads = []
    for ch in book.get("chapters", []):
        head = ch.get("heading") or ""
        n = norm(head)
        if n and n not in allowed and not (n in norm(TITLE) and len(n) >= 10):
            bad_heads.append(head[:120])
    if bad_heads:
        problems.append(f"[{label}] {len(bad_heads)} bogus chapter heading(s) (prose/code/folio promoted): "
                        + " | ".join(repr(h) for h in bad_heads[:5]))

    # ---- manuscript order: every prose paragraph contiguous, column by column
    seq = []
    for ch in book.get("chapters", []):
        hid = f"{ch['id']}-h000"
        if hid in final:
            seq.append(final[hid])
        for p in ch.get("paragraphs", []):
            seq.append(final.get(p["id"], ""))
    # The byline sits right-aligned above the columns; wherever it lands it
    # must not count against the paragraph it interrupts.
    manuscript = norm("\n".join(seq)).replace(norm(BYLINE), "")
    broken = [p for p in PROSE if norm(p) not in manuscript]
    if len(broken) > 1:  # tolerate one paragraph of extraction fuzz
        problems.append(f"[{label}] {len(broken)}/{len(PROSE)} prose paragraphs are not read in order "
                        f"(interleaved with the other column or with code); e.g. "
                        + " | ".join(repr(p[:60]) for p in broken[:3]))

    # ---- output PDF
    out_pdf = report.get("output_pdf")
    try:
        import pymupdf
        doc = pymupdf.open(out_pdf)
        text = "\n".join(page.get_text() for page in doc)
    except Exception as exc:  # noqa: BLE001
        problems.append(f"[{label}] cannot read output PDF {out_pdf}: {exc!r}")
        finish()
    joined = re.sub(r"[-\u2010\u00ad]\s*\n\s*", "", text)
    out_words = words(joined)

    src_doc = pymupdf.open(str(HERE / PDF_NAME))
    src_text = "\n".join(page.get_text() for page in src_doc)
    vocab = set(words(src_text)) | set(words(re.sub(r"-\n", "", src_text)))
    vocab |= set(words(src_text.replace("-", " ")))
    vocab.discard("43git")
    vocab |= {"git"}
    prose_words = [w for p in PROSE for w in words(p.replace("- ", ""))]
    have = set(out_words)
    missing = [w for w in prose_words if w not in have]
    cover = 1 - len(missing) / len(prose_words)
    if cover < .9:
        problems.append(f"[{label}] only {cover:.0%} of source prose words printed; missing e.g. {missing[:10]}")

    alpha = [w for w in out_words if any(ch.isalpha() for ch in w)]
    unknown = [w for w in alpha if w not in vocab]
    if len(unknown) > max(3, .005 * len(alpha)):
        problems.append(f"[{label}] {len(unknown)}/{len(alpha)} output words do not exist in the source "
                        f"(glyphs of two columns shuffled into one word): {sorted(set(unknown))[:12]}")

    # ---- footnote
    if "43git" in out_words:
        problems.append(f"[{label}] footnote marker glued into the note text ('43git clone ...'); the note is "
                        "printed as body text")
    if norm("git clone https://github.com/xoreaxeaxeax/tiresias") not in norm(joined):
        problems.append(f"[{label}] footnote 43 text ({FOOTNOTE[:50]}...) missing from output")

    finish()


if __name__ == "__main__":
    main()
