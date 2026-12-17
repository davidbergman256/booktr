"""Diagnostic: where the publication audit's PDFium re-read diverges from final.json."""
import sys, json
from pathlib import Path
import pypdfium2 as pdfium
from booktr.engine import publication as P
from booktr.engine.validation import source_entries
j = Path(sys.argv[1]); book = json.loads((j/"book.json").read_text()); final = json.loads((j/"final.json").read_text())
exp = "".join(final[k] for k in source_entries(book) if k not in P.title_page_entries(book)[:1])
doc = pdfium.PdfDocument(str(j/"book.pdf"))
pages = []
for i in range(len(doc)):
    t = doc[i].get_textpage().get_text_bounded().rstrip()
    n = i - int(bool(book.get("cover")))
    pages.append(t.removesuffix(str(n)) if n > 0 else t)
got = P._characters("".join(pages)); want = P._characters(exp)
i = next((k for k in range(min(len(got), len(want))) if got[k] != want[k]), None)
print("first diff at", i, len(got), len(want))
if i is not None:
    print("want:", want[max(0,i-40):i+60]); print("got: ", got[max(0,i-40):i+60])
