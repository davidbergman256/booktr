import sys, pymupdf, pdfplumber
for f in sys.argv[1:]:
    d = pymupdf.open(f)
    print(f)
    for p in d:
        imgs = p.get_image_info(xrefs=True)
        areas = sorted(((i['bbox'][2]-i['bbox'][0])*(i['bbox'][3]-i['bbox'][1]))/(p.rect.width*p.rect.height) for i in imgs)
        widths = sorted(round(i['bbox'][2]-i['bbox'][0]) for i in imgs)
        print(f"  p{p.number+1}: text={len(p.get_text().strip())} images={len(imgs)} maxarea={areas[-1]:.3f} widths={widths[:3]}..{widths[-3:]} fonts={p.get_fonts()}")
    with pdfplumber.open(f) as pl:
        print("  plumber chars:", sum(len(pg.chars) for pg in pl.pages))
