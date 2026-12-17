"""Oracle for FB15-combining-mark-clusters (run with --mock pseudo).

A correct app produces a complete Czech PDF: every body paragraph translated
(pseudo mock appends 'š' to Latin words), and the combining-mark clusters of
the names/transcriptions printed, not dropped or replaced. PDF text
extraction (PDFium) of a Typst PDF may repeat a mark cluster ('ẹ́' -> 'ẹ́ẹ́'); such
immediate repeats are collapsed before checking, so only real loss fails.
"""
import json, sys, unicodedata

report = json.load(open(sys.argv[1], encoding="utf-8"))


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


exc = report.get("exception")
if not report.get("success"):
    if exc:
        fail(f"no book produced: {exc.get('type')} {exc.get('code')}: {exc.get('detail')}")
    fail("no book produced")
path = report.get("output_pdf")
if not path:
    fail("success reported but no output_pdf")

# PDFium is the reader the app's own audit uses; pdfminer/MuPDF read Typst's
# reused mark glyphs differently, so presence is judged on PDFium text.
import pypdfium2 as pdfium
doc = pdfium.PdfDocument(path)
pages = []
for index in range(len(doc)):
    textpage = doc[index].get_textpage()
    pages.append(textpage.get_text_range())
    textpage.close()
doc.close()
text = unicodedata.normalize("NFC", "\n".join(pages))


def collapse(s):
    clusters = []
    for c in unicodedata.normalize("NFD", s):
        if clusters and unicodedata.category(c).startswith("M"):
            clusters[-1] += c
        else:
            clusters.append(c)
    out = [c for i, c in enumerate(clusters) if not (i and len(c) > 1 and c == clusters[i - 1])]
    return unicodedata.normalize("NFC", "".join(out))


flat = " ".join(collapse(text).split())
# One pseudo-translated marker word per body paragraph / heading, in order.
markers = ["Writingš", "notebookš", "Typewritersš", "informantsš", "Nasalš", "Internationalš",
           "Frenchš", "Lithuanianš", "Consonantš", "scholarsš", "Grammariansš", "compromiseš"]
pos = 0
for word in markers:
    found = flat.find(word, pos)
    if found < 0:
        fail(f"translated text missing or out of order: {word!r}")
    pos = found
if flat.count("CZ:") < 10:
    fail(f"only {flat.count('CZ:')} translated ('CZ:') paragraphs/headings, expected >= 10")
if "When I firstš" in flat or "When I first arrived" in flat:
    fail("English source paragraph left untranslated")
# Clusters the pseudo mock leaves untouched must survive in the Czech book.
clusters = ["Ọ̀yọ́", "ẹ̀ṣẹ̀", "Ọ̀ṣun", "Ẹ̀ṣù", "ẹ̀gbọ́n", "[ə̃]", "[ɛ̃]", "[ɔ̃]", "[ɑ̃]", "ɐ̃w̃",
            "[t̪]", "ą̃", "ę̃", "ų̃", "r̥", "r̥̄", "l̥", "r̥taš"]
missing = [c for c in clusters if unicodedata.normalize("NFC", c) not in flat]
if missing:
    fail(f"combining-mark clusters lost from the Czech book: {missing}")
for i, page in enumerate(pages):
    if not page.strip():
        fail(f"blank output page {i + 1}")
print("OK: complete Czech book with combining-mark clusters preserved")
