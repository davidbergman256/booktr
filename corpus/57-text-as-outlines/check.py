"""Oracle for 57-text-as-outlines (run: toolsvenv/bin/python check.py report.json).

Input (see make_pdf.py): a 3-page academic article whose text was converted
to vector outlines ("Create Outlines" print-shop proof / gs -dNoOutputFonts):
every glyph is a filled path, the pages have no fonts, no text operators and
no images. Page 2 has a vector bar chart (blue bars, outlined tick labels)
and an outlined caption. It looks like an ordinary typeset article.
  outlined.pdf        (case PDF, --mock normal) every page outlined
  outlined-spaced.pdf same, 14 pt paragraph spacing (--mock normal)
  outlined-mixed.pdf  pages 1 and 3 native text, page 2 outlined
                      (--mock pseudo; native prose needs pseudo translation)
The same oracle judges every variant: which pages are outlined is read from
the source PDF (no text, many filled paths); paragraphs from
source-paragraphs.json.

Mock OCR: legacy plain text, "Scanned paragraph number N recovered by OCR."
+ "Second scanned paragraph N." per call, no figure boxes.

A correct Windows app, judged as the end user:
  * success (the article is perfectly readable; outlined text is printed text
    that only OCR can read, exactly like a scan);
  * each outlined page is OCR'd once and both OCR paragraphs of every call
    appear translated ("CZ: ...") exactly once; page 1 is not lost;
  * each native paragraph (mixed variant) appears translated;
  * the English text is never reprinted: no picture of outlined paragraphs,
    headings or captions in the Czech book (that is untranslated English);
  * the vector bar chart is printed exactly once and intact (one picture with
    the blue bars, at least 250x120 pt), not dropped or cut into strips;
  * no empty output pages.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BAR = (89, 115, 153)  # chart bar fill (.35, .45, .6)


def outlined_pages(path: str) -> list[int]:
    import pymupdf

    doc = pymupdf.open(path)
    return [p.number + 1 for p in doc
            if not p.get_text().strip() and not p.get_images() and len(p.get_drawings()) > 100]


def norm(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    text = text.replace("\u0161", "")  # pseudo mock marks every Latin word with a trailing "š"
    return re.sub(r"\s+", " ", text)


def blue_share(doc, xref) -> float:
    import pymupdf
    from PIL import Image

    pix = pymupdf.Pixmap(doc, xref)
    if pix.n - pix.alpha != 3:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples if not pix.alpha else
                          pymupdf.Pixmap(pix, 0).samples).resize((200, max(1, 200 * pix.height // pix.width)))
    data = img.tobytes()
    px = [data[i:i + 3] for i in range(0, len(data), 3)]
    hits = sum(1 for r, g, b in px if abs(r - BAR[0]) < 30 and abs(g - BAR[1]) < 30 and abs(b - BAR[2]) < 30)
    return hits / max(1, len(px))


def main() -> int:
    report = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: the app refused a readable typeset article: {exc.get('type')} "
              f"code={exc.get('code')} detail={exc.get('detail')!r}")
        return 1
    fail: list[str] = []
    src = report["pdf"]
    outlined = outlined_pages(src)
    paragraphs = json.loads((HERE / "source-paragraphs.json").read_text("utf-8"))
    if not outlined:
        print("FAIL: oracle could not find outlined pages in the source (wrong PDF?)")
        return 2

    calls = (report.get("api_calls") or {}).get("OCR", 0)
    if calls != len(outlined):
        fail.append(f"{calls} OCR calls for {len(outlined)} outlined (text-as-paths) pages {outlined} "
                    f"(want one per outlined page; outlined text is only readable by OCR)")

    import pymupdf

    doc = pymupdf.open(report["output_pdf"])
    texts, empty, chart, english_pictures = [], [], [], []
    for page in doc:
        text = page.get_text()
        texts.append(text)
        infos = page.get_image_info(xrefs=True)
        if not re.sub(r"[\d\s]", "", text) and not infos:
            empty.append(page.number + 1)
        for info in infos:
            x0, y0, x1, y1 = info["bbox"]
            entry = (page.number + 1, info["width"], info["height"], x1 - x0, y1 - y0)
            if info.get("xref") and blue_share(doc, info["xref"]) >= .05:
                chart.append(entry)
            else:
                english_pictures.append(entry)
    flat = norm("\n".join(texts))

    for n in range(1, calls + 1):
        for para in (f"Scanned paragraph number {n} recovered by OCR.", f"Second scanned paragraph {n}."):
            count = flat.count("CZ: " + para)
            if count != 1:
                fail.append(f"OCR paragraph printed translated {count}x (want 1): {para!r}")

    for page_no, paras in enumerate(paragraphs, 1):
        if page_no in outlined:
            continue
        for para in paras:
            head = norm(para)[:40]
            if ("CZ: " + head) not in flat:
                fail.append(f"native paragraph of source page {page_no} missing or untranslated: {head!r}")
    for page_no in outlined:
        for para in paragraphs[page_no - 1]:
            if len(para.split()) >= 6 and norm(para)[:40] in flat:
                fail.append(f"English text of outlined page {page_no} printed untranslated: {para[:40]!r}")

    for page_no, w, h, pw, ph in english_pictures:
        fail.append(f"output page {page_no}: picture {w}x{h} px ({pw:.0f}x{ph:.0f} pt) without chart content: "
                    f"outlined English text reprinted as an image")
    if len(chart) != 1:
        fail.append(f"bar chart printed {len(chart)}x (want exactly once): "
                    + ", ".join(f"p{p} {pw:.0f}x{ph:.0f}pt" for p, _, _, pw, ph in chart))
    for page_no, w, h, pw, ph in chart:
        if pw < 250 or ph < 120:
            fail.append(f"output page {page_no}: bar chart printed as a {pw:.0f}x{ph:.0f} pt fragment")
    if empty:
        fail.append(f"empty output pages: {empty}")
    if doc.page_count > 2 * len(paragraphs) + 1:
        fail.append(f"{doc.page_count} output pages for a {len(paragraphs)}-page article")

    if fail:
        for line in fail:
            print("FAIL:", line)
        return 1
    print(f"OK: {len(outlined)} outlined pages OCR'd and translated, chart once, no English pictures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
