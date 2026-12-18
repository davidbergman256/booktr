"""Oracle for OA01-pysample-files-scans (multilang.pdf, run with --mock pseudo).

Input: a valid LibreOffice Writer page with English labels ("English:",
"Arabic:", "Russian:", "Chinese (traditional):", "Thai:", "Japanese:") each
followed by "Hello World" in that script. PDFium, MuPDF and pdfminer all read
the source text cleanly. Nothing in it is unprocessable, so a refusal is a
failure: a correct app produces a Czech PDF whose English words are translated
(pseudo mock: 'š' suffix) and whose Arabic, Cyrillic, CJK and Thai greetings
are kept verbatim (issue #2: preserve mixed scripts; never stop on an
unfamiliar character).

Output text is read with PDFium (the reader the app's own audit uses).
Visual-order quirks are tolerated: Arabic words may come in either order,
whitespace inside the extracted Thai run is ignored there. The manuscript
(job book.json) must keep the Thai word unbroken: the source has no space in
"สวัสดีชาวโลก" and a space inside a Thai word is a visible corruption.
"""
import json, os, re, sys, unicodedata

report = json.load(open(sys.argv[1], encoding="utf-8"))
problems = []


def fail_now(msg):
    print("FAIL:", msg)
    sys.exit(1)


exc = report.get("exception")
if not report.get("success"):
    if exc:
        fail_now(f"valid mixed-script document refused: {exc.get('type')} {exc.get('code')}: "
                 f"{exc.get('detail') or exc.get('message')}")
    fail_now("no book produced")
path = report.get("output_pdf")
if not path or not os.path.isfile(path):
    fail_now("success reported but no output_pdf")

import pypdfium2 as pdfium

doc = pdfium.PdfDocument(path)
pages = []
for index in range(len(doc)):
    textpage = doc[index].get_textpage()
    pages.append(textpage.get_text_range())
    textpage.close()
doc.close()
text = unicodedata.normalize("NFC", "\n".join(pages))
flat = " ".join(text.split())
nospace = "".join(text.split())

# English words of every paragraph, translated (pseudo mock), in order.
pos = 0
for word in ["Englishš", "Helloš", "Worldš", "Arabicš", "Russianš", "Chineseš",
             "traditionalš", "Thaiš", "Japaneseš"]:
    found = flat.find(word, pos)
    if found < 0:
        problems.append(f"translated label word missing or out of order: {word!r}")
    else:
        pos = found + len(word)

# Foreign-script greetings kept verbatim.
for words, name in ((["Привет", "мир"], "Russian"), (["你好世界"], "Chinese"),
                    (["こんにちは世界"], "Japanese")):
    for w in words:
        if w not in nospace:
            problems.append(f"{name} greeting lost: {w!r} not in output")
for w in ("مرحبا", "بالعالم"):
    if w not in nospace and w[::-1] not in nospace:
        problems.append(f"Arabic greeting lost: {w!r} not in output")
if "สวัสดีชาวโลก" not in nospace:
    problems.append("Thai greeting 'สวัสดีชาวโลก' not in output text")

# Manuscript fidelity: no space inserted inside the Thai word.
job = report.get("job_dir")
book_path = os.path.join(job, "book.json") if job else None
if book_path and os.path.isfile(book_path):
    book = json.load(open(book_path, encoding="utf-8"))
    paras = [p.get("text", "") for ch in book.get("chapters", []) for p in ch.get("paragraphs", [])]
    thai = [p for p in paras if re.search(r"[\u0e00-\u0e7f]", p)]
    if not any("สวัสดีชาวโลก" in unicodedata.normalize("NFC", p) for p in thai):
        problems.append(f"source Thai word corrupted in the manuscript (space inserted?): {thai!r}")

if problems:
    for p in problems:
        print("FAIL:", p)
    sys.exit(1)
print("OK: complete Czech PDF with every script preserved")
