"""Oracle for 17-owner-restricted (run with --mock pseudo).

Input (e_aes256_edited.pdf, built by make_pdfs.py): an ordinary 4-page English short story
(title page, three chapters, one illustration) that is AES-256 (R6) encrypted with an OWNER
password only: it opens without any password in every viewer, but copy/print/modify are denied,
as with Acrobat "Restrict editing and printing" or a publisher's "secured" e-book. Afterwards a
tool that ignores encryption saved one incremental update (title/author fixed, publisher link on
the last page) whose new objects carry CLEAR-TEXT strings. Acrobat, Edge/Chrome (PDFium), MuPDF
and qpdf open the file and show all four pages normally. Permission flags are advisory for a
reader that can open the file, so the only correct outcome is a full translation:

  * success, job done, an output PDF exists, no exception and no refusal (no bad_pdf/"unknown");
  * every body paragraph of the three chapters is present, pseudo-translated ("CZ:" + "š");
  * the three chapter headings are present; the printed title "The Lighthouse Keeper's
    Daughter" (two centred 22pt lines on page 1) is ONE translated heading, not split into two
    headings "The Lighthouse Keeper's" / "Daughter" on separate pages; first page not lost;
  * the illustration appears exactly once, intact (about 3:2, not a strip);
  * no mojibake from mis-decrypted clear-text strings leaks into the output.
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

BODY = [
    "Every evening at a quarter past six, Annie climbed the one hundred and twelve steps of the Gull Point lighthouse",
    "Her father had kept the light for thirty years, and in all that time the lamp had never failed",
    "She polished the brass until she could see her own face in it, trimmed the wick",
    "From the gallery she could see the fishing boats coming home, their sails dark against the orange sky",
    "The letter arrived on a Tuesday, carried up the cliff path by the postman",
    "It was from the Lighthouse Board in Edinburgh. The light at Gull Point was to be fitted with an automatic lamp",
    "Annie read the letter twice and then folded it into a small square and put it in her apron pocket",
    "He read it slowly, nodded once, and went outside to look at the sea for a long time",
    "On the last night of August the whole village walked up the cliff path carrying lanterns",
    "Annie climbed the steps for the final time and lit the lamp as she had done thousands of times before",
    "Years later, when she had a house of her own in the town, she still woke at a quarter past six",
]
HEADINGS = ["Chapter One: The Lamp", "Chapter Two: The Letter", "Chapter Three: The Last Night"]
ALLOWED_EXTRA = set("áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ’‘“”„‚–—…·•\u00ad\u00a0×°«»")


def letters(text):
    text = text.replace("\u00ad", "").replace("CZ:", " ")
    text = text.replace("š", "").replace("Š", "")
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKC", text).lower().replace("’", "'"))


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    problems = []
    exc = report.get("exception") or {}
    if not report.get("success"):
        print(f"FAIL: an owner-restricted PDF that opens without a password was not translated: "
              f"{exc.get('type')} code={exc.get('code')!r} detail={exc.get('detail')!r}")
        status = (report.get("job_status") or {}).get("status")
        if exc.get("code") in (None, "unknown"):
            print("FAIL: the failure is an uncategorized ('unknown') error, the generic 'something went wrong' screen")
        if status == "running":
            print("FAIL: failed job left with status 'running' (offered again as resumable on every start)")
        sys.exit(1)
    if exc:
        problems.append(f"success reported together with an exception: {exc}")
    status = (report.get("job_status") or {}).get("status")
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
            problems.append(f"chapter heading missing: {head!r}")
    # Each translated unit starts with "CZ:"; the body must be translated, not copied English.
    units = [u for u in re.split(r"CZ:", full)[1:] if u.strip()]
    if len(units) < len(BODY) + len(HEADINGS):
        problems.append(f"only {len(units)} translated ('CZ:') units in the output, expected >= {len(BODY) + len(HEADINGS)}")
    words = re.findall(r"[A-Za-z]{4,}\S*", full)
    marked = sum(1 for w in words if "š" in w)
    if words and marked / len(words) < 0.8:
        problems.append(f"only {marked}/{len(words)} English words carry the pseudo-translation mark: untranslated text")
    title_units = [u for u in units if "Keeper" in u or "Daughter" in u]
    if not any("Keeper" in u and "Daughter" in u for u in title_units):
        problems.append("printed two-line title 'The Lighthouse Keeper's Daughter' was split into separate headings: "
                        + " | ".join(repr(u.strip()[:40]) for u in title_units))
    # Illustration: exactly once, intact (source 600x400 px, drawn 90x60 mm).
    infos = [info for page in doc for info in page.get_image_info()]
    if len(infos) != 1:
        problems.append(f"expected exactly one illustration in the output, found {len(infos)}")
    for info in infos:
        x0, y0, x1, y1 = info["bbox"]
        w, h = x1 - x0, y1 - y0
        if min(w, h) < 60 or not 1.2 < w / max(h, 1e-6) < 1.8:
            problems.append(f"illustration not intact: drawn {w:.0f}x{h:.0f}pt (expected about 3:2)")
        if info.get("width") and info.get("height") and (info["width"] < 300 or info["height"] < 200):
            problems.append(f"illustration downsampled to {info['width']}x{info['height']} px")
    # Mojibake: decrypting clear-text strings produces random bytes; none may reach the reader.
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
