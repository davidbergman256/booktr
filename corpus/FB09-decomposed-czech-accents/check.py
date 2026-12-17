"""Oracle for FB09-decomposed-czech-accents.

Source: an English pdfTeX paper (OT1 Charter, no /ToUnicode) by Czech and
Slovak authors; every Czech/Slovak letter is a spacing accent glyph
(caron/acute/ring/circumflex) drawn over a plain letter, raised over
ascenders (ď ľ ť) and capitals.  A correct app composes them back into
Ř Š Ž ď ť ľ ů á í ..., keeps every paragraph whole, and never prints stray
spacing accents.  Mock is `pseudo`: ASCII words get a trailing "š",
accented words are returned verbatim, every paragraph starts with "CZ:".
"""
import json
import re
import sys
import unicodedata
from pathlib import Path

STRAY = "\u02c7\u00b4\u02da\u02c6\u02d8\u00a8\u0131`"
# token -> minimum occurrences in the output (= occurrences in the source)
TOKENS = {
    "Řehák": 3, "Šťastná": 3, "Ľubomír": 2, "Ďurčo": 3, "Přírodovědecká": 1, "Ústav": 2,
    "Žďár": 3, "Žďárské": 1, "Žďáru": 1, "Žďárských": 2, "Křižánky": 2, "Třebíč": 1,
    "Švařec": 1, "Kněžek": 2, "Šindelář": 2, "Ždírec": 1, "Přibyslav": 2, "Světlá": 1,
    "Chotěboř": 1, "Žákova": 2, "Škrdlovice": 2, "Dářko": 1, "Řeka": 1, "Vojnův": 1, "Městec": 1,
    "Ďáblov": 1, "Loďenice": 1, "Český": 2, "ČHMÚ": 1, "Liptovská": 1, "Šlakhamry": 1,
    "Účelná": 1, "Řásná": 1, "Šťáhlavy": 1, "doplňování": 2, "Českomoravské": 1,
    "Bilančný": 1, "pôdnej": 1, "Ľ.": 1, "ČR": 1, "vrších": 1,
}
# forms that only appear when an accent was dropped
BROKEN = ["Zdár", "Zdárské", "Zdáru", "Zdárských", "Sťastná", "Stastná", "Sťáhlavy", "Dáblov",
          "Lodenice", "Rehák", "Lubomír", "Durčo", "Zákova"]
# sentences that must stay in one paragraph (pseudo "š" removed, whitespace collapsed)
PHRASES = [
    "covers 302 square kilometres between Žďár, Hlinsko and Chotěboř",
    "horizons in the valley bottoms near Ďáblov and Loďenice",
    "Water managers in Žďár nad Sázavou and Jihlava",
    "near Žďár nad Sázavou using fourteen years",
    "fell by a third after the drought of 2015",
    "povodí Sázavy u Žďáru nad Sázavou",
    "po suchu v roce 2015 však kleslo",
    "Řehák, J., Šťastná, P. (2017): Odezva pramenů na sucho v Žďárských vrších",
    "Jiří Řehák, Pavla Šťastná and Ľubomír Ďurčo",
]


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


def main():
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if not report.get("success"):
        exc = report.get("exception") or {}
        fail(f"app did not succeed on a clean digital paper: {exc.get('type')} {exc.get('code')} {exc.get('message')}")
    out = report.get("output_pdf")
    if not out or not Path(out).is_file():
        fail("no output PDF")
    import pdfplumber
    with pdfplumber.open(out) as pdf:
        raw = "\n".join(page.extract_text() or "" for page in pdf.pages)
    text = unicodedata.normalize("NFC", raw)
    problems = []
    stray = [ch for ch in text if ch in STRAY or unicodedata.combining(ch)]
    if stray:
        problems.append(f"{len(stray)} stray spacing accents/dotless i in output, e.g. "
                        + repr([m.group(0) for m in re.finditer(r".{0,25}[" + STRAY + r"].{0,25}", text)][:4]))
    flat = re.sub(r"(?<=\w)-\n(?=[^\W\d_])(?=[^A-ZÀ-Þ])", "", text)
    flat = re.sub(r"(?<=[A-Za-z])š\b", "", flat)  # undo pseudo-translation marker
    flat = re.sub(r"\s+", " ", flat)
    for token, need in TOKENS.items():
        have = len(re.findall(r"(?<!\w)" + re.escape(token) + (r"(?!\w)" if token[-1].isalpha() else ""), flat))
        if have < need:
            problems.append(f"Czech word {token!r} appears {have}x, source has {need}x")
    broken = [b for b in BROKEN if re.search(r"(?<!\w)" + re.escape(b) + r"(?!\w)", flat)]
    if broken:
        problems.append(f"names with dropped háček/čárka in output: {broken}")
    for phrase in PHRASES:
        if phrase not in flat:
            problems.append(f"sentence not intact in output: {phrase!r}")
    paras = re.findall(r"CZ:\s*(\S)", text)
    # the generated title page carries the file name ("sazava ot1"), not a paragraph
    bad_starts = [m.group(0)[:30] for m in re.finditer(r"CZ:\s*(\S).{0,25}", text)
                  if (m.group(1) in STRAY or m.group(1).islower()) and not m.group(0)[3:].strip().startswith("sazava")]
    if bad_starts:
        problems.append(f"paragraphs split mid-sentence / accent-only paragraphs: {bad_starts[:5]}")
    if len(paras) > 28:
        problems.append(f"{len(paras)} translated paragraphs, source has 25 (+ title page)")
    if problems:
        fail("; ".join(problems))
    print("OK: Czech diacritics composed, paragraphs intact")


if __name__ == "__main__":
    main()
