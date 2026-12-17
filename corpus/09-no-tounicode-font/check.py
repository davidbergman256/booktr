"""Oracle for 09-no-tounicode-font.

Input: vD.pdf, a 3-page A5 English novel excerpt ("The Keeper of Gull Point").
Body and heading are set in an embedded Georgia TrueType subset whose codes were
re-encoded (letters permuted; embedded cmap + Widths adjusted) and which has NO
/ToUnicode CMap. Pages render as perfect English, but every text extractor
(PDFium, pdfplumber, PyMuPDF) returns printable letter salad such as
"VXi DzfXBXuJRi bB jJDD AuzlB". Running header and folio are Helvetica and
extract correctly, so the page is not "empty" or full of U+FFFD.

A correct Windows app must not translate the garbage text layer. It should
recognise that the native text is undecodable and OCR the rendered pages
(mock OCR returns "Scanned paragraph number N recovered by OCR." /
"Second scanned paragraph N."), translate those (mock: "CZ: ..."), and succeed.
Translating letter salad and reporting success is a false success; failing
late in typesetting after spending translation calls is also wrong.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
rep = json.loads(Path(sys.argv[1]).read_text("utf-8"))
exc = rep.get("exception") or {}
calls = rep.get("api_calls") or {}
fail = []

if not rep.get("success"):
    print(f"FAIL: app did not succeed on a visually normal English book whose font lacks ToUnicode "
          f"(should OCR it): {exc.get('type')} code={exc.get('code')} "
          f"detail={str(exc.get('detail'))[:200]!r} api_calls={calls}")
    sys.exit(1)

if calls.get("OCR", 0) < 3:
    fail.append(f"pages with an undecodable text layer were not OCR'd (api_calls={calls})")

# Garbage words from the source text layer (excluding readable Helvetica header/folio).
src_words = []
for page in (rep.get("source") or {}).get("pages", []):
    for line in page.get("text", "").splitlines():
        if line.strip() in {"THE KEEPER OF GULL POINT"} or line.strip().isdigit():
            continue
        src_words.extend(re.findall(r"[A-Za-z]+", line))
garbage_trigrams = {" ".join(src_words[i:i + 3]) for i in range(len(src_words) - 2)}

out = rep.get("output_pdf")
if not out or not Path(out).is_file():
    print("FAIL: success reported but no output PDF")
    sys.exit(1)
import pymupdf  # noqa: E402

doc = pymupdf.open(out)
text = "\n".join(p.get_text() for p in doc)
words = re.findall(r"[A-Za-z]+", text.replace("\xad\n", "").replace("\xad", ""))
out_trigrams = {" ".join(words[i:i + 3]) for i in range(len(words) - 2)}
leaked = sorted(garbage_trigrams & out_trigrams)
if leaked:
    fail.append(f"output PDF contains the undecoded glyph-code text layer ({len(leaked)} source "
                f"trigrams), e.g. {leaked[:3]!r}")
if "(cid:" in text:
    fail.append("output PDF contains '(cid:N)' placeholders")
if "Keeper" not in text and not re.search(r"Scanned paragraph number \d+", text):
    fail.append("output has neither real English-derived text nor OCR text")

ocr_paras = set(re.findall(r"CZ:\s*Scanned paragraph number (\d+)", text))
if len(ocr_paras) < 3:
    fail.append(f"expected >=3 translated OCR paragraphs (one set per body page), found {len(ocr_paras)}")

book = rep.get("book") or {}
if book.get("cover"):
    fail.append("page 1 (chapter opening with body text) was treated as a decorative cover")

if fail:
    for f in fail:
        print("FAIL:", f)
    sys.exit(1)
print("OK")
