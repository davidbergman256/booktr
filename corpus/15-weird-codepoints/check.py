"""Oracle for 15-weird-codepoints (run with --mock pseudo).

Source: a 4-page Word-exported family book. Its text layer carries Word Symbol
bullets/checkmarks as PUA U+F0B7/U+F0FC, curly quotes and a dash as C1 controls
U+0091-U+0096 (cp1252 bytes taken as Unicode), NUL/VT/FF/ESC where the page
prints a space, BOM and zero-width spaces, an emoji ZWJ family, math
alphanumerics (surrogate pairs) and visible U+FFFD mojibake. Chapter headings
and a whole letter page (page 4) use a symbol-flagged font whose text layer is
PUA U+F020-U+F0FF (= ASCII + 0xF000).

A correct app translates the whole book: every page's prose reaches the
translator (PUA symbol-font text mapped back to ASCII, or that page OCR'd),
nothing prints as tofu/hex boxes (no PUA, C0/C1 controls, BOM, noncharacters
in the output text layer), dialogue quotes survive, glyph gaps stay word gaps,
emoji/math letters are preserved, and no line runs off the page.
"""
import json
import re
import sys
import unicodedata

import pdfplumber

# Distinctive words of each source page; the pseudo mock appends "š".
MARKERS = {
    1: ["Screen", "Holloway", "phones"],
    2: ["Night", "router", "parenting", "sticky", "engineer", "Rules", "charging",
        "library", "exception"],
    3: ["Children", "twelve", "Grandma", "printer", "basket"],
    4: ["Letter", "Dear", "pancakes", "photographs", "notice"],
}
FAMILY = "\U0001F468\u200d\U0001F469\u200d\U0001F467"


def bad_codepoint(c):
    o = ord(c)
    if c in "\t\n\r":
        return None
    if o < 0x20 or 0x7f <= o <= 0x9f:
        return "control"
    if 0xE000 <= o <= 0xF8FF or 0xF0000 <= o:
        return "private-use"
    if o in (0xFEFF, 0xFFFE, 0xFFFF) or 0xD800 <= o <= 0xDFFF:
        return "BOM/noncharacter/surrogate"
    return None


def main(path):
    report = json.load(open(path, encoding="utf-8"))
    fails = []
    exc = report.get("exception")
    if not report.get("success") or exc:
        detail = (exc or {}).get("message") or (exc or {}).get("type")
        print(f"FAIL: app did not finish a fully processable book: {detail}")
        return 1

    with pdfplumber.open(report["output_pdf"]) as pdf:
        pages = []
        for number, page in enumerate(pdf.pages, 1):
            chars = page.chars
            pages.append(page.extract_text() or "")
            off = [c for c in chars if c["x1"] > page.width + 1 or c["x0"] < -1]
            if off:
                fails.append(f"output page {number}: {len(off)} glyphs run off the page "
                             f"(e.g. {''.join(c['text'] for c in off[:12])!r})")
            bad = {}
            for c in "".join(ch["text"] for ch in chars):
                kind = bad_codepoint(c)
                if kind:
                    bad.setdefault(kind, set()).add(f"U+{ord(c):04X}")
            for kind, codes in bad.items():
                fails.append(f"output page {number}: {kind} characters print as tofu/garbage: "
                             f"{sorted(codes)[:8]}")
    raw = "\n".join(pages)
    text = re.sub(r"\s+", " ", raw.replace("\u00ad", "").replace("-\n", ""))

    ocr_scans = report.get("api_calls", {}).get("OCR", 0)
    ocr_text = len(re.findall(r"Scanned\S* paragraph", text))
    missing_pages = []
    for page, words in MARKERS.items():
        missing = [w for w in words if not re.search(re.escape(w) + r"š", text)]
        if missing:
            missing_pages.append(page)
            fails.append(f"source page {page}: translated text missing for {missing}")
    # A page may legitimately be OCR'd instead (mock OCR text replaces its prose).
    if missing_pages and ocr_scans >= len(missing_pages) and ocr_text >= len(missing_pages):
        fails = [f for f in fails if not f.startswith("source page ")]

    if not re.search(r"rulesš?\s+sheet", text):
        fails.append("a printed word gap (NUL glyph) was lost: 'rules sheet' glued together")
    if not re.search(r"andš?\s+myš?\s+laptop", text):
        fails.append("a printed word gap (ESC glyph) was lost: 'and my' glued together")
    quotes = sum(text.count(q) for q in "“”‘’„‚\"«»‹›")
    if quotes < 5:
        fails.append(f"dialogue quotation marks lost (only {quotes} quote characters in the "
                     "output; source prints 6 cp1252 quotes plus o'clock)")
    for keep in ["\U0001F415", "\U0001F644", "\U0001F4DD", "\u2764", "\U0001D465", "\U0001D466",
                 "\U0001D4D5"]:
        if keep not in raw:
            fails.append(f"symbol {keep!r} (U+{ord(keep):04X}) lost from the output")
    book = " ".join(report.get("book", {}).get("first_paragraphs", []))
    if FAMILY not in book:
        got = re.search("\U0001F468[^a-z]{0,8}", book)
        fails.append("emoji ZWJ family sequence broken during extraction: "
                     f"{got.group(0) if got else None!r}")

    if fails:
        for f in fails:
            print("FAIL:", f)
        return 1
    print("OK: whole book translated, no tofu/control characters, symbols preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
