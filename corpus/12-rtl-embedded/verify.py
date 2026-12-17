"""Verify the niche property of the case PDF (pikepdf + pymupdf + pdfplumber)."""
import re, sys, collections, unicodedata as ud
import pikepdf, pymupdf, pdfplumber
f = sys.argv[1]
pdf = pikepdf.open(f)
print("producer:", str(pdf.docinfo.get("/Producer")), "pages:", len(pdf.pages))
# 1. ActualText / ToUnicode carry bidi controls
acts = collections.Counter()
for page in pdf.pages:
    for tok in re.findall(rb"/ActualText\s*<([0-9A-Fa-f]+)>", page.Contents.read_bytes()):
        acts.update(bytes.fromhex(tok.decode()).decode("utf-16-be", "replace"))
tu = collections.Counter()
for page in pdf.pages:
    for name, font in page.Resources.Font.items():
        if "/ToUnicode" in font:
            data = font.ToUnicode.read_bytes().decode("latin-1")
            for hexs in re.findall(r"<([0-9A-Fa-f]{4,})>\s*$", data, re.M):
                try: tu.update(bytes.fromhex(hexs).decode("utf-16-be"))
                except Exception: pass
ctl = {"\u200e": "LRM", "\u202b": "RLE", "‬": "PDF", "‏": "RLM", "‮": "RLO", "‪": "LRE"}
print("bidi controls via ToUnicode:", {ctl[c]: n for c, n in tu.items() if c in ctl}, " via ActualText:", {ctl[c]: n for c, n in acts.items() if c in ctl})
# 2. Scripts present in text layer (pymupdf)
doc = pymupdf.open(f)
text = "".join(p.get_text() for p in doc)
def cls(c):
    if "֐" <= c <= "׿": return "hebrew" + ("-mark" if ud.category(c) == "Mn" else "")
    if "؀" <= c <= "ۿ": return "arabic-digit" if ud.category(c) == "Nd" else ("arabic" + ("-mark" if ud.category(c) == "Mn" else ""))
    if c in ctl: return "bidi-control"
    return None
print("script census:", dict(collections.Counter(filter(None, map(cls, text)))))
# 3. Visual glyph order: pdfplumber chars of an RTL run sorted by x read RIGHT-TO-LEFT
with pdfplumber.open(f) as p:
    chars = p.pages[1].chars
    heb = [c for c in chars if "א" <= c["text"] <= "ת" and c["text"] in "שלומעיכ"]
    line = sorted([c for c in chars if abs(c["top"] - heb[0]["top"]) < 2 and "א" <= c["text"] <= "ת"], key=lambda c: c["x0"])
    print("Hebrew run on p2 in x order (left->right):", "".join(c["text"] for c in line))
