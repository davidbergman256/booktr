import sys, json
import pdfplumber, pypdfium2 as pdfium
from booktr.engine import ingest
from booktr.engine.document import extract_layout, without_running_margins
path = sys.argv[1]
pdf = pdfium.PdfDocument(path); lp = pdfplumber.open(path)
margins = ingest._running_margins(pdf)
print("margins:", margins)
for i, page in enumerate(lp.pages):
    chars = without_running_margins(page.chars, page.height, margins)
    lay = extract_layout(chars, page.width, page.height, i + 1, [], [], None)
    print(f"--- page {i+1}: {len(lay['blocks'])} blocks, footnotes={[(n['label'], n['text'][:60]) for n in lay['footnotes']]} warnings={lay['warnings']}")
    for b in lay["blocks"][:4]:
        print("   ", b["type"], b["text"][:230])
