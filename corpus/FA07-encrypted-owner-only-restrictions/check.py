"""Oracle for FA07-encrypted-owner-only-restrictions (run: toolsvenv/bin/python check.py report.json).

Input (make_pdfs.py): "Herbs of the Cottage Garden", a 5-page A5 Word-style booklet (title
page, contents page with internal links, three chapters, one illustration, folios, bookmarks,
a Czech place name "Třeboň" in the prose) secured with an OWNER password only: AES-256
(V5/R6), empty user password, P = -3904 (print, modify, copy/extract, annotate, form fill,
accessibility extraction and assembly all denied), as Acrobat "Restrict editing and printing"
writes it. It opens without any password in Acrobat, Edge/Chrome (PDFium), MuPDF and qpdf.
  a_word_restricted_xmp.pdf   (case PDF) object streams, EncryptMetadata false (clear XMP)
  c_linearized_restricted.pdf linearized, metadata encrypted       (same args as the case)
  b_scan_restricted.pdf       phone-scan image pages; run --mock pseudo --ocr-truth ocr_truth.json

The permission flags are advisory for a reader that can open the file, and the user owns the
book, so the only correct outcome is a full translation (pseudo mock):
  * success, job 'done', an output PDF, no exception, no refusal ("encrypted"/"bad_pdf");
  * the printed title, every contents line, the three chapter headings and all nine body
    paragraphs are present and pseudo-translated (CZ: + "š"); first page not lost;
  * "Třeboň" (mixed-script letters) survives decryption and translation;
  * text-layer variants: the illustration appears exactly once, intact (about 3:2, >= 300x200 px);
    scan variant (plain-text OCR mock has no figure boxes): no picture of an English page;
  * the Czech output is not itself encrypted/restricted, and holds no mojibake.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

TITLE = "Herbs of the Cottage Garden"
SUBTITLE = "A practical guide by Eleanor Whitcombe"
HEADINGS = ["Chapter 1: Basil and Its Cousins", "Chapter 2: Rosemary in Winter", "Chapter 3: Mint That Will Not Stop"]
BODY = [
    "Basil arrived in European gardens from India more than two thousand years ago",
    "Sow the seeds indoors in late April on a warm windowsill, keep the compost damp",
    "Pinch out the flower buds as soon as they appear. A basil plant that is allowed to flower",
    "Rosemary grows wild on the dry hills around the Mediterranean, so it hates wet roots",
    "My grandmother, who came from a village near Třeboň, hung bunches of rosemary above the kitchen door",
    "Cut long stems in late summer and dry them upside down in a paper bag",
    "Mint spreads by runners under the ground and will cover a whole bed in two seasons",
    "Peppermint, spearmint and apple mint all cross readily, which is why plants grown from bought seed",
    "A handful of fresh leaves in a jug of cold water with a slice of lemon is the simplest summer drink",
]
ALLOWED_EXTRA = set("áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ’‘“”„‚–—…·•\u00ad\u00a0×°«»")


def letters(text):
    text = text.replace("\u00ad", "").replace("CZ:", " ").replace("š", "").replace("Š", "")
    text = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    return re.sub(r"[^a-zřň]", "", text)


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    exc = report.get("exception") or {}
    if not report.get("success"):
        print(f"FAIL: an owner-restricted PDF that opens without a password was not translated: "
              f"{exc.get('type')} code={exc.get('code')!r} detail={exc.get('detail')!r}")
        if exc.get("code") in (None, "unknown"):
            print("FAIL: uncategorized error (generic 'something went wrong' screen)")
        if (report.get("job_status") or {}).get("status") == "running":
            print("FAIL: failed job left with status 'running'")
        sys.exit(1)
    problems = []
    if exc:
        problems.append(f"success reported together with an exception: {exc}")
    status = (report.get("job_status") or {}).get("status")
    if status != "done":
        problems.append(f"job status {status!r}, expected 'done'")
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        print(f"FAIL: success reported but no output PDF ({out!r})")
        sys.exit(1)
    scanned = not any(p.get("chars") for p in (report.get("source") or {}).get("pages", []))

    import pymupdf
    doc = pymupdf.open(out)
    if doc.needs_pass or doc.is_encrypted or (doc.metadata or {}).get("encryption"):
        problems.append("the Czech output PDF is itself encrypted/restricted")
    pages = [page.get_text() for page in doc]
    full = "\n".join(pages)
    flat = letters(full)
    for text in [TITLE, SUBTITLE, *HEADINGS, *BODY]:
        if letters(text) not in flat:
            problems.append(f"source text missing from the output: {text[:70]!r}")
    for head in HEADINGS:  # once on the contents page, once as the chapter heading
        if flat.count(letters(head)) < 2:
            problems.append(f"chapter title {head!r} printed {flat.count(letters(head))}x, expected contents + heading")
    if "Třeboň" not in unicodedata.normalize("NFC", full):
        problems.append("mixed-script word 'Třeboň' lost or altered")
    units = [u for u in re.split(r"CZ:", full)[1:] if u.strip()]
    minimum = 5 if scanned else len(BODY) + len(HEADINGS) + 2
    if len(units) < minimum:
        problems.append(f"only {len(units)} translated ('CZ:') units in the output, expected >= {minimum}")
    words = re.findall(r"[A-Za-z]{4,}\S*", full)
    marked = sum(1 for w in words if "š" in w)
    if words and marked / len(words) < 0.8:
        problems.append(f"only {marked}/{len(words)} English words carry the pseudo-translation mark")
    infos = [(page.number, info) for page in doc for info in page.get_image_info()]
    if scanned:
        for number, info in infos:
            x0, y0, x1, y1 = info["bbox"]
            if (x1 - x0) * (y1 - y0) > 0.5 * doc[number].rect.width * doc[number].rect.height:
                problems.append(f"page {number + 1}: a page-sized picture (English scan?) printed")
    else:
        if len(infos) != 1:
            problems.append(f"expected exactly one illustration in the output, found {len(infos)}")
        for _, info in infos:
            x0, y0, x1, y1 = info["bbox"]
            w, h = x1 - x0, y1 - y0
            if min(w, h) < 60 or not 1.2 < w / max(h, 1e-6) < 1.8:
                problems.append(f"illustration not intact: drawn {w:.0f}x{h:.0f}pt (expected about 3:2)")
            if info.get("width") and info.get("height") and (info["width"] < 300 or info["height"] < 200):
                problems.append(f"illustration downsampled to {info['width']}x{info['height']} px")
    for number, text in enumerate(pages):
        if not text.strip() and not doc[number].get_image_info():
            problems.append(f"output page {number + 1} is empty")
    odd = sorted({c for c in full if not (c.isascii() and (c.isprintable() or c in "\n\t")) and c not in ALLOWED_EXTRA})
    if odd:
        problems.append(f"unexpected characters (mojibake?) in the output: {''.join(odd)[:40]!r}")
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print(f"OK: title, contents, headings and {len(BODY)} body paragraphs translated; {doc.page_count} pages")


if __name__ == "__main__":
    main()
