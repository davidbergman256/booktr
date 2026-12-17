"""Oracle for 44-cover-variants (run: toolsvenv/bin/python check.py report.json).

Input: "The Keeper of Gull Rock.pdf", a 9-page 6x9in novel exported from Word
(see make_pdf.py, variant a) with full front/back matter:
  1 text-only front cover: live title, "A NOVEL", tagline and author set on an
    inset navy rectangle (a Word shape, 78% of the page) inside a gold frame
  2 half-title, 3 frontispiece plate (raster, 48% of page) with a centred
    two-line italic caption below, 4 title page, 5 copyright page ending with
    an "ISBN ..." line, 6 centred two-line dedication, 7-8 two chapters
  9 back cover: blurb and two review quotes on an inset tinted rectangle
    (66% of the page), vector barcode with ISBN, price.
Every page has a visible, decodable text layer, so a correct app translates it
natively (pseudo mock: "CZ: " + words suffixed with "š"):
  * no invented OCR text (no page with live text is replaced by OCR output);
  * every chapter paragraph, the cover tagline, frontispiece caption,
    dedication, copyright lines, blurb paragraphs and review quotes appear
    translated, each as ONE translated unit (a centred paragraph must not be
    cut into per-line fragments that are translated separately);
  * title, author and both chapter headings present; the copyright page's
    "ISBN ..." line is not promoted to a chapter heading;
  * the frontispiece is printed exactly once and intact (its aspect ratio);
    no other large picture except an optional cover image on output page 1;
    no sliver/strip images.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
MARK = " qqczqq "


def norm(text: str, keep_marks: bool = False) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("š", "")
    text = re.sub(r"CZ:\s*", MARK if keep_marks else " ", text)
    text = (text.replace("\u2019", "'").replace("\u2018", "'")
            .replace("\u201c", '"').replace("\u201d", '"'))
    text = re.sub(r"(?<=\d)-\s+(?=\d)", "-", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,:;!?'\"])", r"\1", text)
    text = re.sub(r"([\"])\s+", r"\1", text)
    return text.strip().lower()


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    truth = json.loads((HERE / "truth.json").read_text("utf-8"))
    problems: list[str] = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no output for a plain digital novel: {exc.get('type')} {exc.get('code')} "
              f"{exc.get('message', '')[:300]}")
        return 1
    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    pages = []
    for page in doc:
        lines = [line for line in page.get_text().splitlines() if not re.fullmatch(r"\s*\d{1,3}\s*", line)]
        pages.append("\n".join(lines))
    raw = "\n".join(pages)
    flat = norm(raw)
    marked = norm(raw, keep_marks=True)

    if "recovered by ocr" in flat or "scanned paragraph" in flat:
        problems.append("invented OCR text printed: a page with a live, visible text layer (cover / back "
                        f"cover on a Word shape) was sent to OCR and its prose replaced; "
                        f"api_calls={report.get('api_calls')}")

    def expect(name: str, para: str) -> None:
        target = norm(para)
        if target in marked.replace(MARK, " ").replace("  ", " "):
            if target not in marked:
                problems.append(f"'{name}' split into separately translated fragments: {para[:60]!r}")
            return
        words = target.split()
        head, tail = " ".join(words[:5]), " ".join(words[-5:])
        state = "incomplete" if head in flat and tail in flat else "missing"
        problems.append(f"'{name}' {state} in output: {para[:60]!r}")

    for group in ("body", "front", "back"):
        for name, para in truth[group].items():
            expect(name, para)
    for heading in truth["headings"]:
        if norm(heading) not in flat:
            problems.append(f"heading {heading!r} missing")
    if "keeper of gull rock" not in flat:
        problems.append("book title missing")
    if "margaret ellery" not in flat:
        problems.append("author name missing")
    translated = len(re.findall(r"CZ:", raw))
    if translated < len(truth["body"]):
        problems.append(f"only {translated} translated entries for {len(truth['body'])} body paragraphs")

    # Spurious headings: a span much larger than body text holding "ISBN".
    sizes: Counter = Counter()
    spans = []
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    if span["text"].strip():
                        sizes[round(span["size"], 1)] += len(span["text"])
                        spans.append(span)
    body = sizes.most_common(1)[0][0] if sizes else 0
    if any("ISBN" in s["text"] and s["size"] >= body * 1.15 for s in spans):
        problems.append("copyright-page line 'ISBN 978-...' printed as a chapter heading")

    images = []
    for page in doc:
        area = page.rect.width * page.rect.height
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if x1 - x0 > 1 and y1 - y0 > 1:
                images.append((page.number + 1, x1 - x0, y1 - y0, (x1 - x0) * (y1 - y0) / area))
    frontis = [i for i in images if abs(i[1] / i[2] - 324 / 430.3) < .04 and i[3] < .8]
    if len(frontis) != 1:
        problems.append(f"frontispiece plate expected once and intact, found {len(frontis)} "
                        f"(images: {[(i[0], round(i[1]), round(i[2])) for i in images]})")
    others = [i for i in images if i not in frontis and i[3] >= .25 and not (i[0] == 1 and i[3] >= .8)]
    if others:
        problems.append(f"unexpected large pictures (cover/back-cover panels or text as images): "
                        f"{[(i[0], round(i[1]), round(i[2])) for i in others]}")
    strips = [i for i in images if min(i[1], i[2]) < 12]
    if strips:
        problems.append(f"sliver/strip images in output: {strips}")

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: covers, front matter, blurb and chapters translated natively; frontispiece intact")
    return 0


if __name__ == "__main__":
    sys.exit(main())
