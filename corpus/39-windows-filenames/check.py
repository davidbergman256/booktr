"""Oracle for 39-windows-filenames (run with --mock pseudo).

Input: an ordinary 3-page digital English book (printed title page + two chapters), saved
under an ebook-download style Windows filename: 160+ chars, underscores for spaces, URL
escapes (%5B/%5D), "#2 & notes;" and an 8.3-style "LIGHTH~1" tail. Nothing about the PDF
itself is unusual, so the only acceptable outcome is a complete Czech book:

  * success (a filename must never make the whole translation fail or be refused);
  * the output file is a sane Windows name (no forbidden chars, no trailing dot/space,
    comfortably below MAX_PATH);
  * every source heading and body paragraph, and the printed title/author, appear translated
    (pseudo mock: "CZ: " + "š" appended to each Latin word);
  * the generated title page / PDF document title does not print raw filename encoding
    artifacts (percent escapes, underscores joining words, "~1" short-name tails, ".pdf").
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

BODY = [
    "Chapter One",
    "The ferry left the harbour an hour before dawn, when the water was still black",
    "She had promised her mother that she would write every Sunday",
    "On the lower deck a man in a grey cap was mending a net",
    "Chapter Two",
    "The island was smaller than the map had promised.",
    "The keeper's widow met her at the top of the hill.",
    "That evening Anna climbed the spiral stairs for the first time",
    "Margaret Ellison",
    "Lighthouse Keeper's Daughter",
]
ARTIFACT = re.compile(r"%[0-9A-Fa-f]{2}|[^\W\d_]_[^\W\d_]|~\d\b|\.pdf\b", re.I)
FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def pseudo(text):
    return re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)


def norm(text):
    text = unicodedata.normalize("NFC", text).replace("\u00ad\n", "").replace("\u00ad", "")
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    return re.sub(r"\s+", " ", text)


def main():
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    problems = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: no Czech book for a normal PDF with an unusual filename: "
              f"{exc.get('type')} code={exc.get('code')} {exc.get('message', '')[:300]}")
        return 1
    out = Path(report["output_pdf"])
    if not out.is_file():
        print(f"FAIL: reported output missing: {out}")
        return 1
    name = out.name
    if FORBIDDEN.search(name) or name[:-4].rstrip() != name[:-4] or name[:-4].endswith("."):
        problems.append(f"output filename not valid on Windows: {name!r}")
    if len(name.encode("utf-16-le")) // 2 > 180:
        problems.append(f"output filename too long for typical Windows Desktop paths: {len(name)} chars")
    if not name.endswith(".pdf"):
        problems.append(f"output is not a .pdf: {name!r}")

    import pymupdf
    doc = pymupdf.open(str(out))
    pages = [norm(page.get_text()) for page in doc]
    whole = " ".join(pages)
    for source in BODY:
        want = norm(pseudo(source))
        if want not in whole:
            problems.append(f"source text not translated/present: {source!r} (looked for {want!r})")
    if not pages:
        problems.append("output PDF has no pages")
    else:
        first = pages[0]
        meta_title = norm(doc.metadata.get("title") or "")
        for label, text in (("title page", first), ("PDF document title", meta_title)):
            hit = ARTIFACT.search(text)
            if hit:
                problems.append(f"{label} prints raw filename artifact {hit.group(0)!r}: {text[:160]!r}")
    if problems:
        print("FAIL: " + " | ".join(problems))
        return 1
    print(f"OK: {len(pages)} pages, all text translated, clean title, output {name!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
