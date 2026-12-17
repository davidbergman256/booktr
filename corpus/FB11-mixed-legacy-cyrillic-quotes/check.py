"""Oracle for FB11-mixed-legacy-cyrillic-quotes (run: check.py report.json).

borrowed_voices.pdf is an English essay (A5, 4 pages, digital text layer,
mock "pseudo") whose short Russian/Greek quotations are set in legacy fonts:
  * TimesNewRomanCyr(-Italic): Cyrillic glyphs at Windows-1251 positions of
    a Latin-1 font -> extractors read "Ìîñêâà" for "Москва";
  * TimesNewRomanGreek-Italic: same with Windows-1253 Greek;
  * embedded Word "Symbol" font: Greek at U+F020-U+F0FF (Adobe Symbol
    encoding), e.g. U+F06C U+F06F U+F067 U+F06F U+F056 = "λογος";
  * page 3 is set entirely in TimesNewRomanCyr (English ASCII + Russian in
    ONE font), plus a 3-letter italic "«Нет»".
The pages print correctly, so a correct app must succeed with every
paragraph translated AND the quotations preserved as real Cyrillic/Greek in
the Czech PDF (never mojibake, never Word bullet shapes). A page the app
chose to OCR instead (mock OCR text, no mojibake left) is also accepted,
since the mock OCR cannot reproduce the quotes. A refusal is not acceptable:
the input is an ordinary, fully printable digital book.
"""
import json
import re
import sys
import unicodedata

PAGES = {
    1: {"english": ["Every translator of Russian prose", "Pushkin is harder still",
                    "Tyutchev gave the skeptics", "My grandmother kept a notebook"],
        "quotes": ["Все счастливые семьи похожи друг на друга", "Москва! Как много в этом звуке",
                   "Умом Россию не понять", "Я помню чудное мгновенье"]},
    2: {"english": ["The Greeks were no easier", "Beside it was carved", "Heraclitus, as his later readers",
                    "The Gospel of John opens with", "Bulgakov answered all of them"],
        "quotes": ["Γνώθι σεαυτόν", "Μηδέν άγαν", "τα πάντα ρει", "εν οίδα ότι ουδέν οίδα",
                   "Εν αρχη ην ο λογος", "Рукописи не горят"]},
    3: {"english": ["In the winter of 1993", "My colleague Natasha", "On my last day she gave me",
                    "The dictionary itself was a gift", "When I asked whether I could keep"],
        "quotes": ["Бюро переводов", "так не говорят", "Счастливого пути", "Другу и коллеге", "Нет"]},
    4: {"english": ["lonely sail is the poem", "My version rhymed", "Translation, she told me"],
        "quotes": ["Белеет парус одинокой", "В тумане моря голубом", "А где же голубое"]},
}
_SYM = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
                "ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖαβχδεφγηιϕκλμνοπθρστυϖωξψζ"))
_SYM_INV = {g: l for l, g in _SYM.items()}


def norm(text):
    text = unicodedata.normalize("NFC", text).replace("\u00ad\n", "").replace("\u00ad", "")
    text = text.replace("š", "").replace("ς", "σ").replace("’", "'")
    return re.sub(r"\s+", " ", text)


def mojibake_forms(quote):
    """How the quote reads when the legacy font is not decoded."""
    forms = set()
    for cp in ("cp1251", "cp1253"):
        try:
            forms.add(quote.encode(cp).decode("cp1252"))
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    if all(ch in _SYM_INV or ch == " " for ch in quote):
        forms.add("".join(_SYM_INV.get(ch, " ") for ch in quote))  # Symbol read as Latin
    # Latin readings are matched as whole words of >= 4 letters ("logoV").
    return [w for f in forms for w in f.split()
            if (not w.isascii() and len(w) >= 3) or (w.isascii() and len(w) >= 4 and f != quote)]


def main(path):
    report = json.load(open(path))
    problems = []
    if not report.get("success"):
        exc = report.get("exception") or {}
        print(f"FAIL: app did not succeed on a printable digital book: {exc.get('type')} "
              f"{exc.get('code')} {exc.get('message') or exc.get('detail')}")
        return 1
    pages = (report.get("output") or {}).get("pages") or []
    raw = "\n".join(p.get("text") or "" for p in pages)
    try:
        import pymupdf
        doc = pymupdf.open(report["output_pdf"])
        raw = "\n".join(page.get_text() for page in doc)
    except Exception as exc:  # fall back to the harness summary
        print(f"note: could not reopen output PDF ({exc}); using report text")
    text = norm(raw)
    ocr_calls = (report.get("api_calls") or {}).get("OCR", 0)
    ocr_text = "recovered by OCR" in text

    shapes = sorted(set(re.findall("[\u25a0-\u25ff\u2751\u2756\u27a2\u2794\ue000-\uf8ff]", raw)))
    if shapes:
        problems.append(f"output contains bullet/box or private-use glyphs never printed in the source: {shapes}")
    if text.count("CZ:") < 15:
        problems.append(f"only {text.count('CZ:')} translated ('CZ:') paragraphs; expected >= 15 of 20")

    ocr_pages = 0
    for number, page in PAGES.items():
        missing_en = [s for s in page["english"] if norm(s) not in text]
        missing_q = [q for q in page["quotes"] if norm(q) not in text]
        words = set(re.findall(r"[^\s«»,.!?:;]+", text))
        moji = sorted({w for q in page["quotes"] for w in mojibake_forms(q)
                       if (w in text if not w.isascii() else w in words)})
        if moji:
            problems.append(f"source page {number}: legacy-font quotation left as mojibake in the Czech PDF: {moji[:6]}")
        if not missing_en and not missing_q:
            continue
        if missing_en and not moji and ocr_calls and ocr_text:
            ocr_pages += 1   # page read by OCR instead; the mock cannot reproduce quotes
            continue
        if missing_en:
            problems.append(f"source page {number}: English paragraphs missing from output: {missing_en}")
        if missing_q:
            problems.append(f"source page {number}: Russian/Greek quotations not preserved as real "
                            f"Cyrillic/Greek: {missing_q}")
    if ocr_pages > ocr_calls:
        problems.append(f"{ocr_pages} pages look OCRed but only {ocr_calls} OCR calls were made")

    if problems:
        print("FAIL (app reported success):")
        for p in problems:
            print(" -", p)
        return 1
    print("OK: all paragraphs translated and every Russian/Greek quotation preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
