"""Build the case PDF: pages 1-2 from v_flip.pdf (dvips coords, standard glyph names) + page 3 from
v_opaque.pdf (same layout, Ghostscript-style opaque glyph names /a1../aN, first-use codes), as when a
preprint and its final page/appendix from another dvips+ps2pdf run are merged. Also writes expected.json."""
import json, sys
import pikepdf
sys.path.insert(0, ".")
from make_pdf import PAGES
out = pikepdf.new()
a, b = pikepdf.open("v_flip.pdf"), pikepdf.open("v_opaque.pdf")
out.pages.append(a.pages[0]); out.pages.append(a.pages[1]); out.pages.append(b.pages[2])
for k, v in a.docinfo.items():
    out.docinfo[k] = v
out.save("type3-dvips-preprint.pdf")
exp = [[{"kind": k, "text": t} for k, t in page] for page in PAGES]
json.dump({"pages": exp, "native_pages": [1, 2], "undecodable_pages": [3]}, open("expected.json", "w"), ensure_ascii=False, indent=1)
print("ok")
