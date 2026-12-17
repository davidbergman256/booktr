"""Oracle for 25-vector-diagram-labels (run: toolsvenv/bin/python check.py report.json).

Input (make_pdf.py variant b): a 2-page Word/Visio-style textbook chapter with a
decodable text layer. Three vector diagrams sit between prose paragraphs; their
labels (box text, decision text, arrow labels above/beside connectors, rotated
swimlane names) are live ALL-CAPS text. A correct app, judged as the reader:
  * translates every body paragraph and caption natively (pseudo mock: "CZ: "
    + words suffixed "š"), never invents OCR text;
  * keeps the book structure: the outline/headings are only the real
    headings ("Chapter 3", "Designing Reliable Workflows"); diagram labels such
    as START / YES / SHIP ORDER are not chapters or section headings;
  * prints each diagram exactly once as one intact picture that includes all
    of its labels (arrow labels above boxes, a connector label beside its
    arrow) - no fragments, no strips, no clipped labels;
  * if diagram labels are also given as text, each label is a whole unit
    (all lines of one box, in order) placed with its own figure (between the
    paragraph before it and the paragraph after its caption); never a
    row-interleaved salad of several boxes' words.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def norm(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("š", "")
    text = re.sub(r"CZ:\s*", " ", text)
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u2010", "-").replace("\u2011", "-")
    text = re.sub(r"-\s*\n\s*", "-", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,:;!?'])", r"\1", text)
    return text.strip().lower()


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    truth = json.loads((HERE / "truth.json").read_text("utf-8"))
    problems: list[str] = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no output for a plain digital chapter: {exc.get('type')} {exc.get('code')} "
              f"{str(exc.get('message', ''))[:300]}")
        return 1
    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    raw = "\n".join(page.get_text() for page in doc)
    text = norm(raw)

    # 1. prose and captions
    if "recovered by ocr" in text or "scanned paragraph" in text:
        problems.append(f"invented OCR text printed; api_calls={report.get('api_calls')}")
    for i, para in enumerate(truth["paragraphs"] + truth["captions"]):
        words = norm(para).split()
        head, tail = " ".join(words[:6]), " ".join(words[-6:])
        if head not in text or tail not in text:
            problems.append(f"source text #{i} missing or corrupted in output: {para[:70]!r}")
    for heading in truth["headings"]:
        if norm(heading) not in text:
            problems.append(f"heading {heading!r} missing")

    # 2. structure: only real headings in the outline
    allowed = {norm(h) for h in truth["headings"]}
    toc = doc.get_toc()
    bogus = [entry[1] for entry in toc if norm(entry[1]) not in allowed
             and not any(norm(entry[1]) == f"{a} {b}" for a in allowed for b in allowed)]
    if bogus:
        problems.append(f"{len(bogus)} diagram labels became chapter/section headings in the outline: "
                        f"{[norm(b) for b in bogus][:8]} (outline has {len(toc)} entries for 2 real headings)")

    # 3. pictures: three intact diagrams including all their labels
    images = []
    for page in doc:
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if x1 - x0 > 1 and y1 - y0 > 1:
                images.append((page.number + 1, (x1 - x0) / (y1 - y0), min(x1 - x0, y1 - y0)))
    if len(images) != len(truth["figures"]):
        problems.append(f"expected {len(truth['figures'])} diagram pictures, output has {len(images)}: "
                        f"{[(p, round(a, 2)) for p, a, _ in images]}")
    strips = [i for i in images if i[2] < 25]
    if strips:
        problems.append(f"sliver/strip pictures in output: {strips}")
    for k, fig in enumerate(truth["figures"], 1):
        b = fig["bbox"]
        want = (b[2] - b[0]) / (b[3] - b[1])
        # a crop of the drawing plus its labels, optionally padded by up to 10 pt
        padded = (b[2] - b[0] + 20) / (b[3] - b[1] + 20)
        lo, hi = min(want, padded) * .97, max(want, padded) * 1.03
        if not any(lo <= a <= hi for _, a, _ in images):
            near = min((a for _, a, _ in images), key=lambda a: abs(a / want - 1), default=None)
            problems.append(f"figure {k} not printed intact with all its labels: expected aspect {want:.2f} "
                            f"(drawing + labels), closest output picture {near and round(near, 2)} "
                            f"(labels outside the drawn shapes cut off)")

    # 4. label text in the text flow: whole labels, with their own figure
    # one entry per translated block; drop output folios (a block may run across a page break)
    entries = [norm(e) for e in re.split(r"CZ:", re.sub(r"(?m)^\s*\d{1,3}\s*$", "", raw))[1:]]
    known = [norm(p) for p in truth["paragraphs"] + truth["captions"] + truth["headings"]]

    def body_index(entry):
        # a paragraph split across output pages leaves long pieces; a short
        # label ("next delivery") that also occurs inside prose is not prose
        return next((i for i, p in enumerate(known) if entry and (entry == p or p in entry
                                                                  or len(entry) >= 40 and entry in p)), None)

    para_pos = {}
    for n, entry in enumerate(entries):
        i = body_index(entry)
        if i is not None and i < len(truth["paragraphs"]):
            para_pos.setdefault(i, n)
    salad, misplaced = [], []
    for n, entry in enumerate(entries):
        if not entry or body_index(entry) is not None:
            continue
        owner = None
        for k, fig in enumerate(truth["figures"]):
            units = sorted((norm(u) for u in fig["labels"]), key=len, reverse=True)
            rest = entry
            for u in units:
                rest = re.sub(rf"(?<![\w-]){re.escape(u)}(?![\w-])", " ", rest)
            if not re.sub(r"[\s,;:.]+", "", rest):
                owner = k
                break
        all_words = {w for fig in truth["figures"] for u in fig["labels"] for w in norm(u).split()}
        if owner is None:
            if set(entry.split()) <= all_words | {"-"}:
                salad.append(entry)
            continue
        before = para_pos.get(truth["figure_after_paragraph"][owner])
        after = para_pos.get(truth["figure_after_paragraph"][owner] + 1)
        if before is None or after is None or not before < n < after:
            misplaced.append((owner + 1, entry))
    if salad:
        problems.append(f"{len(salad)} text entries are diagram labels from different boxes interleaved row by "
                        f"row (unreadable): {salad[:4]}")
    if misplaced:
        problems.append(f"diagram labels printed away from their figure: {misplaced[:4]}")

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: prose translated, structure intact, diagrams printed whole with their labels")
    return 0


if __name__ == "__main__":
    sys.exit(main())
