"""Oracle for 43-image-caption-edge (run: toolsvenv/bin/python check.py report.json).

Input: a 7-page Word-style illustrated booklet whose every page has a visible,
decodable text layer (see make_pdf.py). A correct app translates it natively:
  * every body paragraph and every caption (above, below, inside a picture,
    under a full-page plate, under a split panorama, on a page printed over a
    full-page parchment background) appears translated (pseudo mock: "CZ: " +
    words suffixed with "š"); no invented OCR text;
  * the Word watermark behind the text is printed at most once (it is page
    decoration, not a figure to repeat on every page);
  * the real illustrations survive intact: figure 1, the map (labels may be
    live text), the full-page plate, the panorama (two halves or joined);
    no sliver/strip images.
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
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,:;!?'])", r"\1", text)
    return text.strip().lower()


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    truth = json.loads((HERE / "truth.json").read_text("utf-8"))
    problems: list[str] = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no output for a plain digital booklet: {exc.get('type')} {exc.get('code')} {exc.get('message', '')[:300]}")
        return 1
    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    raw = "\n".join(page.get_text() for page in doc)
    text = norm(raw)

    if "recovered by ocr" in text or "scanned paragraph" in text:
        problems.append("invented OCR text printed (a page with a visible text layer was sent to OCR "
                        f"and its native prose replaced); api_calls={report.get('api_calls')}")
    for name, para in {**truth["paragraphs"], **truth["captions"]}.items():
        words = norm(para).split()
        head, tail = " ".join(words[:6]), " ".join(words[-6:])
        if head not in text or tail not in text:
            problems.append(f"source text '{name}' missing from output: {para[:70]!r}")
    if "afterword" not in text:
        problems.append("heading 'Afterword' (page printed over a background picture) missing")
    if "painted coast" not in text:
        problems.append("title-page title 'The Painted Coast' missing")
    translated = len(re.findall(r"CZ:", raw))
    if translated < len(truth["paragraphs"]):
        problems.append(f"only {translated} translated entries for {len(truth['paragraphs'])} body paragraphs")

    images = []
    for page in doc:
        for info in page.get_image_info():
            x0, y0, x1, y1 = info["bbox"]
            if x1 - x0 > 1 and y1 - y0 > 1:
                images.append((page.number + 1, x1 - x0, y1 - y0))
    square = [i for i in images if .93 <= i[1] / i[2] <= 1.07]
    if len(square) > 1:
        problems.append(f"background watermark printed {len(square)} times as a figure "
                        f"(output pages {[i[0] for i in square]})")
    strips = [i for i in images if min(i[1], i[2]) < 30]
    if strips:
        problems.append(f"sliver/strip images in output: {strips}")
    aspects = [i[1] / i[2] for i in images]
    if not any(abs(a - 468 / 372) < .07 for a in aspects):
        problems.append("map illustration (figure 2, caption inside the picture) missing")
    if not any(abs(a - 580 / 730) < .05 for a in aspects):
        problems.append("full-page plate (Plate I) missing")
    wide = [a for a in aspects if 1.4 <= a <= 1.65]
    joined = [a for a in aspects if 2.7 <= a <= 3.3]
    if len(wide) + 2 * len(joined) < 3:
        problems.append(f"figure 1 and both panorama halves expected; wide images found: {len(wide)}, joined: {len(joined)}")
    if len(images) - len(square) > 6:
        problems.append(f"too many pictures in output ({len(images)})")

    if problems:
        for problem in problems:
            print("FAIL:", problem)
        return 1
    print("OK: native text, captions and illustrations preserved; watermark not repeated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
