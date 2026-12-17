import sys, pikepdf, pdfplumber, pypdfium2 as pdfium
for f in sys.argv[1:]:
    print("=====", f)
    pdf = pikepdf.open(f)
    for k, font in pdf.pages[0].Resources.Font.items():
        d = font.get("/DescendantFonts")
        print(k, font.Subtype, font.get("/BaseFont"), "ToUnicode" in font, font.get("/Encoding") if not isinstance(font.get("/Encoding"), pikepdf.Dictionary) else "dictEnc")
    with pdfplumber.open(f) as p:
        print("PLUMBER p1:", repr(p.pages[0].extract_text()[:200]))
    d = pdfium.PdfDocument(f)
    tp = d[1].get_textpage()
    print("PDFIUM p2:", repr(tp.get_text_bounded()[:200]))
