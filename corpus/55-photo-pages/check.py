"""Oracle for 55-photo-pages (run: toolsvenv/bin/python check.py report.json).

Input (see make_pdfs.py): the photo-plate section of a scanned local-history book
("Harbour Lights"), A5, NO text layer. Every recto is one full-page 150 dpi
grayscale JPEG scan of a photo plate with a one-line italic caption printed
under (or inside) the photograph; every verso is a genuinely blank leaf that
scan clean-up wrote as an empty page.
  harbour-lights-plates-large.pdf    (case PDF) photo-book plates: the photograph
                                     fills ~87% of the leaf, caption in the bottom margin
  harbour-lights-plates-bleed.pdf    full-bleed plates, caption printed in white inside
                                     the photograph
  harbour-lights-plates-moderate.pdf control: photograph ~60% of the leaf
The harness answers OCR with <pdf stem>_truth.json: what a vision model returns
for such a page (one figure = the photograph, one caption block). All OCR'd pages
share one layout, so the mock's unordered round-robin only permutes captions.

A correct Windows app translates this (judged as the end user, pseudo mock):
  * success, no refusal: a picture plate with a caption is ordinary book content;
  * every caption appears translated exactly once ("CZ: " + words suffixed "š");
    no invented OCR text;
  * every photograph is printed exactly once and intact: aspect ratio of the
    photograph (not a strip, not the whole English scan page with its caption
    for the bottom-margin layouts), real picture content (not blank paper);
  * blank versos do not turn into pictures of paper; no empty output pages.
"""
from __future__ import annotations

import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PW, PH = 419.53, 595.28
fail: list[str] = []


def norm(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("š", "")
    text = re.sub(r"CZ:\s*", " ", text)
    text = text.replace("\u2019", "'")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    stem = Path(report.get("pdf", "harbour-lights-plates-large.pdf")).stem
    truth_path = HERE / f"{stem}_truth.json"
    if not truth_path.is_file():
        truth_path = HERE / "harbour-lights-plates-large_truth.json"
    truth = [json.loads(page) for page in json.loads(truth_path.read_text("utf-8"))]
    captions = [b["text"] for page in truth for b in page["blocks"]]
    figures = [page["figures"][0]["bbox"] for page in truth]
    plates = len(truth)

    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: the app refused a scanned plate section it can translate: "
              f"{exc.get('type')} code={exc.get('code')} detail={exc.get('detail')!r}")
        return 1

    calls = report.get("api_calls") or {}
    if calls.get("OCR", 0) > 2 * plates:
        fail.append(f"{calls.get('OCR')} OCR calls for {plates} scanned pages (blank versos are empty pages)")

    import pymupdf
    from PIL import Image, ImageStat

    doc = pymupdf.open(report["output_pdf"])
    texts, pictures, empty_pages = [], [], []
    for page in doc:
        text = page.get_text()
        texts.append(text)
        infos = [i for i in page.get_image_info(xrefs=True)]
        if not re.sub(r"[\d\s]", "", text) and not infos:
            empty_pages.append(page.number + 1)
        for info in infos:
            x0, y0, x1, y1 = info["bbox"]
            pictures.append((page.number + 1, info, x1 - x0, y1 - y0))
    full = "\n".join(texts)
    flat = norm(full)

    if "recovered by OCR" in full or "Scanned paragraph" in full:
        fail.append("invented OCR text in the output")
    for caption in captions:
        n = flat.count(norm(caption))
        if n != 1:
            fail.append(f"caption printed {n}x (want 1): {caption!r}")
        else:
            words = re.findall(r"\b[A-Za-z]{2,}\b", caption)
            if not all(w + "š" in full for w in words[:4]):
                fail.append(f"caption not translated (no pseudo-Czech marker): {caption!r}")
    if full.count("CZ:") < len(captions):
        fail.append(f"only {full.count('CZ:')} translated units for {len(captions)} captions")

    big = [p for p in pictures if p[2] >= 72 and p[3] >= 72]
    strips = [p for p in pictures if p not in big]
    if strips:
        fail.append(f"sliver/strip images in output: {[(p[0], round(p[2]), round(p[3])) for p in strips]}")
    if len(big) != plates:
        fail.append(f"{len(big)} photographs printed, want {plates} (each plate once): "
                    f"{[(p[0], round(p[2]), round(p[3])) for p in big]}")
    want_aspects = sorted((b[2] - b[0]) * PW / ((b[3] - b[1]) * PH) for b in figures)
    for page_no, info, w, h in big:
        aspect = info["width"] / info["height"]
        if not any(abs(aspect / want - 1) <= .025 for want in want_aspects):
            fail.append(f"output page {page_no}: picture aspect {aspect:.3f} is not a photograph's "
                        f"{want_aspects[0]:.3f} (whole scan page or cropped wrongly)")
        if abs((w / h) / aspect - 1) > .03:
            fail.append(f"output page {page_no}: picture distorted ({w:.0f}x{h:.0f}pt for {aspect:.3f})")
        try:
            data = doc.extract_image(info["xref"])["image"]
            with Image.open(io.BytesIO(data)) as picture:
                spread = ImageStat.Stat(picture.convert("L")).stddev[0]
            if spread < 15:
                fail.append(f"output page {page_no}: picture is blank paper (stddev {spread:.1f}), not a photograph")
        except Exception as exc:  # noqa: BLE001
            fail.append(f"output page {page_no}: picture unreadable: {exc}")
    if empty_pages:
        fail.append(f"empty output pages (blank versos reproduced?): {empty_pages}")

    if fail:
        for item in fail:
            print("FAIL:", item)
        return 1
    print(f"OK: {plates} plates printed once and intact, {len(captions)} captions translated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
