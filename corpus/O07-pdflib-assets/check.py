"""O07-pdflib-assets: National Constitution Center's US Constitution booklet.

19-page InDesign 2.0 book (Adobe PDF Library 5.0), two columns, title page,
drop cap. Every body page carries the running footer
"C O N S T I T U T I O N  O F  T H E  U N I T E D  S T A T E S" in 6 pt
letter-spaced small caps at the bottom left, plus a folio at the right.

A correct app translates the whole booklet (pseudo mock: Latin words get a
trailing "š", paragraphs start with "CZ:") and drops that running footer like
any other page furniture. It must not be translated as body text 18 times,
wedged between the columns, and must not cut the one sentence that runs from
the left column into the right one on page 2 ("... The actual Enumeration
shall be made" / "within three Years after the first Meeting ...").
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
problems = []


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


def norm(text):
    text = text.replace("CZ:", " ").replace("š", "").replace("\u00ad", "").replace("\ue020", " ")
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)
    return text


report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if not report.get("success"):
    exc = report.get("exception") or {}
    fail(f"run did not succeed: {exc.get('type')} {exc.get('code')} {(exc.get('message') or '')[:300]}")
out = report.get("output_pdf")
if not out or not Path(out).is_file():
    fail("no output PDF")

case = json.loads((HERE / "case.json").read_text(encoding="utf-8"))
src = pymupdf.open(HERE / case["pdf"])
dst = pymupdf.open(out)
out_raw = "\n".join(page.get_text() for page in dst)
out_text = re.sub(r"\s+", " ", norm(out_raw))

# 1. Coverage of source body words (footer band y > 740 excluded).
def words(text):
    return [w.casefold() for w in re.findall(r"[A-Za-z]{3,}", norm(text))]

source_words = Counter()
for page in src:
    for block in page.get_text("dict")["blocks"]:
        if block["type"]:
            continue
        for line in block["lines"]:
            if line["bbox"][1] > 740:
                continue
            source_words.update(words("".join(s["text"] for s in line["spans"]) + "\n"))
output_words = Counter(words(out_raw))
total = sum(source_words.values())
missing = sum(max(0, n - output_words[w]) for w, n in source_words.items())
coverage = 1 - missing / total
if coverage < .9:
    problems.append(f"only {coverage:.1%} of {total} source body words reach the output")
if "š" not in out_raw or out_raw.count("CZ:") < 100:
    problems.append("output does not look translated (few 'CZ:' paragraphs)")

# 2. The running footer must not be translated as body text.
footer_lines = []
for index, page in enumerate(dst):
    for line in page.get_text().splitlines():
        bare = re.sub(r"\s+", " ", re.sub(r"\d+", "", norm(line))).strip()
        if bare.replace(" ", "") == "CONSTITUTIONOFTHEUNITEDSTATES":
            footer_lines.append(index + 1)
if len(footer_lines) > 1:
    problems.append(f"running footer 'CONSTITUTION OF THE UNITED STATES' kept as body text "
                    f"{len(footer_lines)}x (output pages {footer_lines[:20]})")

# 3. The sentence that continues from column 1 into column 2 stays whole.
if not re.search(r"Enumeration shall be made within three Years", out_text):
    m = re.search(r"Enumeration shall be made(.{0,80})", out_text)
    problems.append("sentence 'The actual Enumeration shall be made | within three Years ...' "
                    f"is cut at the column break; continues with: {m and m.group(1)!r}")

# 4. Both raster illustrations survive (We the People banner, NCC logo).
images = sum(len(page.get_images()) for page in dst)
if images < 2:
    problems.append(f"only {images} images in the output; the source has 2 raster illustrations")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print(f"OK: coverage {coverage:.1%}, footer lines {len(footer_lines)}, images {images}")
