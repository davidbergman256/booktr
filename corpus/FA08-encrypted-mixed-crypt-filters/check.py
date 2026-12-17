"""Oracle for FA08-encrypted-mixed-crypt-filters (run: toolsvenv/bin/python check.py report.json).

Input (make_pdfs.py): "The Orchard Year", a 4-page A5 Word-style booklet (title page, three
chapters, one JPEG illustration of an orchard, bookmarks, a web link, the Czech place name
"Třeboň" in the prose) encrypted with the standard security handler V4/R4 (AES-128, AESV2) and
an EMPTY user password, but with valid, unusual crypt-filter choices (ISO 32000-1 7.6.5):

  e_identity_crypt_image.pdf  (CASE PDF) /StmF /StdCF /StrF /StdCF, but the illustration stream
        opts out of encryption with its own crypt filter: /Filter [/Crypt /ASCII85Decode
        /DCTDecode], /DecodeParms [<</Type /CryptFilterDecodeParms /Name /Identity>> null null].
        MuPDF/Acrobat show the picture; PDFium ignores the /Crypt filter, AES-"decrypts" the clear
        JPEG and draws nothing.
  f_identity_crypt_image_tounicode.pdf  as (e), the fonts' /ToUnicode CMaps opt out too.
  a_strings_only_aes.pdf      /StmF /Identity /StrF /StdCF (streams clear, strings AES).
  b_streams_only_aes.pdf      /StmF /StdCF /StrF /Identity (streams AES, strings clear).
  c_eff_attachment.pdf        StdCF everywhere + /EFF /AttCF with an embedded Answers.txt (control).
  d_attachments_only.pdf      Acrobat "Encrypt only file attachments": Identity/Identity, /EFF
                              /StdCF, user password protects only the attachment (control).

Variants a, b, c, e, f open in MuPDF/qpdf/Acrobat without any password; d opens in PDFium/Acrobat
without one (its pages, strings and image are clear; only the attachment needs "garden"). Each holds
a perfectly readable book, so the only correct outcome (pseudo mock) is a full translation:
  * success, job 'done', output PDF, no exception; in particular NOT the "encrypted" refusal
    ("Tato kniha je zamčená heslem") for a book that has no open password;
  * the title page (title + author), the three chapter headings and all nine body paragraphs
    present and pseudo-translated (each starts "CZ:" and its words carry "š");
  * "Třeboň" survives (mixed-script letters);
  * the orchard illustration appears exactly once, intact: about 3:2, >= 300x200 px, and really
    the picture (sky blue, green crowns, red apples), not a blank/white or noise rectangle;
  * the Czech output is not encrypted.
"""
import json
import re
import sys
from pathlib import Path

TITLE = "The Orchard Year"
AUTHOR = "by Margaret Hollis"
HEADINGS = ["Chapter 1: Pruning in February", "Chapter 2: Blossom and Frost", "Chapter 3: The Autumn Harvest"]
BODY = [
    "An apple tree that is never pruned becomes a tangle of thin branches",
    "Choose a dry, still morning in February, when the buds are swelling",
    "Next cut out the branches that cross through the middle of the tree",
    "The first blossom opens in late April, and for two weeks the whole",
    "My uncle, who grew apples near Třeboň in southern Bohemia, kept a",
    "If a late frost does catch the open flowers, their centres turn black",
    "An apple is ready when it comes away from the branch with a gentle",
    "Store only perfect fruit, wrapped one by one in newspaper, on slatted",
    "By Christmas the cellar smells sweet, and the last of the late keepers",
]


def norm(text: str) -> str:
    text = text.replace("\u00ad\n", "").replace("\u00ad", "").replace("-\n", "")
    return re.sub(r"\s+", " ", text)


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    problems = []
    exc = report.get("exception") or {}
    if not report.get("success"):
        code = exc.get("code")
        hint = (" - the book has NO open password (empty user password, opens in Acrobat/MuPDF); the user is "
                "told it is locked with a password") if code == "encrypted" else ""
        print(f"FAIL: not translated: {exc.get('type')} {code!r}: {str(exc.get('detail'))[:160]}{hint}")
        sys.exit(1)
    status = (report.get("job_status") or {}).get("status")
    if status != "done":
        problems.append(f"job status {status!r}, expected 'done'")
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        print(f"FAIL: success reported but no output PDF ({out!r})")
        sys.exit(1)

    import pymupdf

    doc = pymupdf.open(out)
    if doc.is_encrypted or doc.needs_pass:
        problems.append("the Czech output PDF is itself encrypted")
    raw = "\n".join(page.get_text() for page in doc)
    text = norm(raw)
    plain = text.replace("š", "")
    paragraphs = [TITLE, AUTHOR] + HEADINGS + BODY
    for para in paragraphs:
        words = para.split()
        if norm(para) not in plain:
            # allow a line break / hyphenation difference: require the first 6 words in order
            pat = r"\W+".join(re.escape(w.strip(",.:")) for w in words[:6])
            if not re.search(pat, plain):
                problems.append(f"missing from the output: {para[:60]!r}")
                continue
        first = re.escape(words[0].rstrip(",.:"))
        if not re.search(r"CZ:\s*" + first + r"š", text):
            problems.append(f"not translated (no 'CZ: {words[0]}š…'): {para[:60]!r}")
    if "Třeboň" not in text:
        problems.append("mixed-script place name 'Třeboň' lost or mangled")
    if "\ufffd" in text:
        problems.append("replacement characters (U+FFFD) in the output text")

    # The illustration: once, intact, really the orchard picture.
    found = []
    for pno, page in enumerate(doc):
        for info in page.get_image_info(xrefs=True):
            bbox = pymupdf.Rect(info["bbox"])
            if bbox.width < 40 or bbox.height < 40:
                continue
            found.append((pno, info))
    if len(found) != 1:
        problems.append(f"expected the orchard illustration exactly once, found {len(found)} pictures "
                        f"(pages {[p + 1 for p, _ in found]})")
    for pno, info in found[:3]:
        xref = info.get("xref")
        w, h = info.get("width"), info.get("height")
        if not w or not h or w < 300 or h < 200 or not 1.35 <= w / h <= 1.65:
            problems.append(f"page {pno + 1}: picture {w}x{h} px is not the intact 3:2 illustration")
        if not xref:
            continue
        pix = pymupdf.Pixmap(doc, xref)
        if pix.n - pix.alpha < 3:
            pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
        small = pymupdf.Pixmap(pix, 60, 40, None) if pix.width > 60 else pix
        stride = small.n
        samples = small.samples
        pixels = [tuple(samples[i:i + 3]) for i in range(0, len(samples) - 2, stride)]
        sky = sum(1 for r, g, b in pixels if b > 200 and 190 < g < 245 and r < 230)
        green = sum(1 for r, g, b in pixels if g > r + 30 and g > b + 20)
        red = sum(1 for r, g, b in pixels if r > 150 and g < 90 and b < 90)
        n = max(1, len(pixels))
        if sky / n < 0.15 or green / n < 0.15 or red == 0:
            problems.append(f"page {pno + 1}: the illustration is blank or garbled (sky {sky / n:.0%}, "
                            f"green {green / n:.0%}, red px {red}) - the picture was lost while decrypting")

    if problems:
        for p in problems:
            print("FAIL:", p)
        sys.exit(1)
    print("OK: full translation, illustration intact")


if __name__ == "__main__":
    main()
