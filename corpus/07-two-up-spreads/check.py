"""Oracle for 07-two-up-spreads.

Input (v_native.pdf, regenerate with `gen.py native v_native.pdf`): a novel
exported two-up, i.e. every landscape PDF page (840x595 pt) holds two A5 book
pages side by side ("Microsoft: Print To PDF" / flipbook spread export). Both
halves are set on the same baseline grid, each half has its own folio at the
bottom outer corner (10 pt, body 11 pt) and its own running header (left: book
title, right: chapter title). The gutter shadow is a narrow axial shading
(68 x 595 pt) down the middle. Spread 1 = epigraph (left) + chapter opening
(right); one raster plate with a caption sits on book page 5; one paragraph
contains the Greek word "λόγος". There are no footnotes.

A correct app reads the left book page completely, then the right one. Judged
on the extracted manuscript (job_dir/book.json) and, when the run succeeds, on
the output PDF:
  * every body paragraph is one contiguous run of text in reading order
    (left/right line interleaving fails this), the epigraph is kept and comes
    before the first paragraph, both chapter headings are kept;
  * no spurious footnotes (the folio pair "6 ... 7" is not a note);
  * running headers and folios are not injected as prose;
  * exactly one illustration (the plate); the gutter shadow is not exported
    as a picture strip;
  * "λόγος" survives.
Outcome: success, or -- only because the offline mock returns English text
prefixed with "CZ:", which the app (correctly) flags as untranslated -- a
BookTrError('validation', 'Untranslated ...'). Any other refusal (e.g. the
bad_pdf "Cannot confidently locate source footnotes"), unhandled exception or
timeout is a failure: this is an ordinary, cleanly digital book.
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
                    f"detail={str(exc.get('detail') or exc.get('message'))[:200]!r}")

job_dir = Path(report.get("job_dir", ""))
book_path = job_dir / "book.json"
if not book_path.is_file():
    problems.append("no book.json: extraction never completed")
else:
    book = json.loads(book_path.read_text("utf-8"))
    units = []
    for ch in book.get("chapters", []):
        if ch.get("heading"):
            units.append(("heading", ch["heading"]))
        for p in ch.get("paragraphs", []):
            units.append(("paragraph", p["text"]))
    stream = "".join(norm(t) for _, t in units)

    # 1. Reading order: each body paragraph contiguous and in order.
    paras = [norm(t) for t in truth["paragraphs"]]
    missing = [i + 1 for i, t in enumerate(paras) if t not in stream]
    if missing:
        problems.append(f"{len(missing)}/{len(paras)} body paragraphs are not contiguous in the manuscript "
                        f"(left/right book pages interleaved or text lost): {missing[:10]}")
    pos, out_of_order = 0, 0
    for t in paras:
        at = stream.find(t, pos)
        if at < 0:
            out_of_order += t in stream
            continue
        pos = at + len(t)
    if out_of_order:
        problems.append(f"{out_of_order} body paragraphs appear out of reading order")

    # 2. First spread: epigraph (left page) kept, before the chapter text; headings kept.
    first = stream.find(paras[0]) if paras[0] in stream else len(stream)
    for line in truth["epigraph"]:
        hits = [t for _, t in units if norm(line) == norm(t) or norm(t).startswith(norm(line))]
        at = stream.find(norm(line))
        if at < 0 or not hits:
            problems.append(f"epigraph line {line!r} lost or merged into other text")
        elif at > first:
            problems.append(f"epigraph line {line!r} placed after the chapter text")
    for heading in truth["headings"]:
        if norm(heading) not in stream:
            problems.append(f"heading {heading!r} lost")
    if norm(truth["caption"]) not in stream:
        problems.append("plate caption lost")

    # 3. No footnotes exist in this book.
    notes = book.get("footnotes") or []
    if notes:
        problems.append(f"{len(notes)} spurious footnote(s), e.g. "
                        f"{[(n.get('label'), n.get('text', '')[:40]) for n in notes[:3]]}")

    # 4. Running headers / folios not injected as prose.
    leaked = [t for _, t in units if "thekeeperofhollowpoint" in norm(t)]
    title_hits = [t for _, t in units if "thelampathollowpoint" in norm(t)]
    if leaked or len(title_hits) > 1:
        problems.append(f"running header injected as prose {len(leaked) + max(0, len(title_hits) - 1)}x, "
                        f"e.g. {(leaked or title_hits[1:])[0][:90]!r}")
    folios = [t for _, t in units if re.fullmatch(r"[\d\s]{1,9}", t.strip())]
    if folios:
        problems.append(f"page numbers injected as prose: {folios[:5]}")

    # 5. Exactly one illustration, no gutter-shadow strip.
    pics = [i for i in (book.get("images") or []) if i.get("role") not in ("scan_background",)]
    strips = [i for i in pics if i.get("bbox") and
              (i["bbox"][3] - i["bbox"][1]) > 4 * max(1, i["bbox"][2] - i["bbox"][0])]
    if strips:
        problems.append(f"{len(strips)} gutter-shadow strip(s) exported as illustrations, e.g. bbox "
                        f"{[round(v) for v in strips[0]['bbox']]}")
    if len(pics) != 1:
        problems.append(f"expected exactly 1 illustration (the plate), manuscript has {len(pics)}")

    # 6. Mixed scripts.
    if "λόγος" not in " ".join(t for _, t in units):
        problems.append("Greek word 'λόγος' lost in extraction")

# 7. Output PDF when the run succeeded.
if report.get("success"):
    try:
        import pymupdf
        doc = pymupdf.open(report["output_pdf"])
        text = "\n".join(page.get_text() for page in doc)
        images = sum(len(page.get_images(full=True)) for page in doc)
        if images != 1:
            problems.append(f"output PDF has {images} images, expected exactly 1 (the plate)")
        if "�" in text:
            problems.append("output PDF contains U+FFFD replacement characters")
        flat = norm(text)
        lines = [norm(l) for l in truth["lines"]]
        found = sum(l in flat for l in lines)
        if found < .95 * len(lines):
            problems.append(f"only {found}/{len(lines)} source lines appear intact in the output PDF")
        if report.get("mock") == "normal" and text.count("CZ:") < len(truth["paragraphs"]):
            problems.append(f"only {text.count('CZ:')} translated paragraphs in output, "
                            f"expected >= {len(truth['paragraphs'])}")
        if "λόγος" not in text:
            problems.append("Greek word 'λόγος' missing from output PDF")
    except Exception as e:  # noqa: BLE001
        problems.append(f"cannot read output PDF: {e!r}")

if problems:
    print("FAIL")
    for p in problems:
        print(" -", p)
    sys.exit(1)
print("OK" + (" (validation refusal accepted: offline mock echoes English)" if mock_limit else ""))
