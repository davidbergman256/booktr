"""Oracle for FA09-crypt-filter-identity-streams (run with --mock pseudo).

Input (c_mixed_identity.pdf, built by make_pdfs.py): an ordinary 4-page English short story
(title page with an illustration, three chapters) encrypted with the Standard security handler,
AES-128 (V4/R4, StdCF = AESV2), owner password only, so it opens without a password. Some
streams are NOT encrypted: they carry a per-stream crypt filter
    /Filter [/Crypt /FlateDecode] /DecodeParms [<</Type /CryptFilterDecodeParms /Name /Identity>> null]
(the content streams of pages 2 and 4, both ToUnicode CMaps, the JPEG illustration). This is
valid per ISO 32000-1 7.4.10/7.6.5 ("Identity" crypt filter = data passed through unchanged);
qpdf and MuPDF read every page and the picture correctly. (PDFium and pdfminer do not: PDFium
AES-"decrypts" the plain bytes into garbage, pdfminer raises "/Crypt filter is unsupported".)

The book is perfectly readable, so the correct outcome is a full translation:
  * success, job done, an output PDF, no exception;
  * every body paragraph of the three chapters is present and pseudo-translated, including
    pages 2 and 4 whose content streams are Identity-filtered (no blank / lost pages);
  * the three chapter headings and the printed title "The Orchard at Hollow Lane" are present;
  * the illustration appears exactly once, intact (about 3:2) and actually shows the picture
    (green orchard), not a blank or noise rectangle from mis-decrypted image data;
  * no mojibake from mis-decrypted ToUnicode data.
A refusal is NOT acceptable here (the file is valid and opens in Acrobat/MuPDF without a
password); an uncategorized 'unknown' error or a job left 'running' is reported separately.
The same oracle also fits the reports of the other variants (a_, b_, d_) of make_pdfs.py.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

BODY = [
    "When Margaret Ellison inherited her grandmother's cottage, she found the orchard behind it so overgrown",
    "She spent the first spring cutting back the thorns with a pair of rusty shears she found in the shed",
    "By June she had uncovered eleven trees, each one bent and mossy, and on the oldest of them",
    "Nobody in the village had heard of a Hollow Lane Pippin, not even old Mr Carver",
    "He came to look at the tree one Sunday afternoon, walked around it twice with his hands behind his back",
    "Margaret agreed, and that autumn the old tree gave a small harvest of yellow apples with a red blush",
    "Three years later the nursery at Ashby sold its first young Hollow Lane Pippins",
    "Margaret still walks through the orchard each morning before breakfast",
]
HEADINGS = ["Chapter One: The Brambles", "Chapter Two: The Pippin", "Chapter Three: The Nursery",
            "The Orchard at Hollow Lane"]
ALLOWED_EXTRA = set("áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ’‘“”„‚–—…·•\u00ad\u00a0×°«»")


def letters(text):
    text = text.replace("\u00ad", "").replace("CZ:", " ")
    text = text.replace("š", "").replace("Š", "")
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKC", text).lower().replace("’", "'"))


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    problems = []
    exc = report.get("exception") or {}
    status = (report.get("job_status") or {}).get("status")
    if not report.get("success"):
        print(f"FAIL: a valid encrypted PDF (opens without password; some streams use the Identity "
              f"crypt filter) was not translated: {exc.get('type')} code={exc.get('code')!r} "
              f"detail={exc.get('detail')!r}")
        if exc.get("code") in (None, "unknown"):
            print("FAIL: the failure is an uncategorized ('unknown') error, the generic 'something went wrong' screen")
        if status == "running":
            print("FAIL: failed job left with status 'running' (offered again as resumable on every start)")
        sys.exit(1)
    if exc:
        problems.append(f"success reported together with an exception: {exc}")
    if status != "done":
        problems.append(f"job status {status!r}, expected 'done'")
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        print(f"FAIL: success reported but no output PDF ({out!r})")
        sys.exit(1)

    import pymupdf
    doc = pymupdf.open(out)
    pages = [page.get_text() for page in doc]
    full = "\n".join(pages)
    flat = letters(full)
    for para in BODY:
        if letters(para) not in flat:
            problems.append(f"body paragraph missing from the output: {para[:60]!r}...")
    for head in HEADINGS:
        if letters(head) not in flat:
            problems.append(f"heading/title missing: {head!r}")
    units = [u for u in re.split(r"CZ:", full)[1:] if u.strip()]
    if len(units) < len(BODY) + 3:
        problems.append(f"only {len(units)} translated ('CZ:') units in the output, expected >= {len(BODY) + 3}")
    words = re.findall(r"[A-Za-z]{4,}\S*", full)
    marked = sum(1 for w in words if "š" in w)
    if words and marked / len(words) < 0.8:
        problems.append(f"only {marked}/{len(words)} English words carry the pseudo-translation mark: untranslated text")

    # Illustration: exactly once, intact (600x400 px, drawn 90x60 mm), showing the orchard.
    infos = [(page, info) for page in doc for info in page.get_image_info()]
    if len(infos) != 1:
        problems.append(f"expected exactly one illustration in the output, found {len(infos)}")
    for page, info in infos:
        x0, y0, x1, y1 = info["bbox"]
        w, h = x1 - x0, y1 - y0
        if min(w, h) < 60 or not 1.2 < w / max(h, 1e-6) < 1.8:
            problems.append(f"illustration not intact: drawn {w:.0f}x{h:.0f}pt (expected about 3:2)")
            continue
        pix = page.get_pixmap(dpi=36, clip=pymupdf.Rect(info["bbox"]), alpha=False)
        n = pix.n
        data = pix.samples
        px = [tuple(data[i:i + 3]) for i in range(0, len(data) - n + 1, n)]
        green = sum(1 for r, g, b in px if g > r + 25 and g > b + 25)
        uniq = len({(r // 32, g // 32, b // 32) for r, g, b in px})
        share = green / max(len(px), 1)
        if share < 0.2 or uniq < 4:
            problems.append(f"illustration is not the picture (blank/garbled image data): green share "
                            f"{share:.0%}, {uniq} colour bins on page {page.number + 1}")

    odd = sorted({c for c in full if not (c.isascii() and (c.isprintable() or c in "\n\t")) and c not in ALLOWED_EXTRA})
    if odd:
        problems.append(f"unexpected characters (mojibake?) in the output: {''.join(odd)[:40]!r}")
    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print(f"OK: translated {len(BODY)} body paragraphs, headings, intact illustration, {doc.page_count} pages")


if __name__ == "__main__":
    main()
