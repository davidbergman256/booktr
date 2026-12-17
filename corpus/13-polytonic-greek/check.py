"""Oracle for 13-polytonic-greek.

A Classics commentary (English prose, polytonic Greek block quotations and
Latin with macrons/breves, Greek stored decomposed NFD, scansion marks stacked
over breathings and accents) is an ordinary, fully processable digital book.
The correct Windows app translates it and keeps every Greek and Latin word
with all of its diacritics. Run: python check.py report.json
"""
import json
import os
import re
import sys
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from content import BODY  # noqa: E402

GREEK = re.compile(r"[\u0370-\u03ff\u1f00-\u1fff\u0300-\u036f]+")
LATIN = re.compile(r"[A-Za-z\u00c0-\u024f\u0300-\u036f]+")


def fail(msg):
    print("FAIL:", msg)
    sys.exit(1)


def clusters(text):
    out = []
    for ch in text:
        if out and unicodedata.combining(ch):
            out[-1] += ch
        else:
            out.append(ch)
    return out


def dedupe(text):
    """Collapse an accented cluster printed twice in a row ("ō̆ō̆"): a known
    text-extraction artefact of multi-glyph clusters, invisible to the reader."""
    out = []
    for c in clusters(unicodedata.normalize("NFD", text)):
        if out and c == out[-1] and len(c) > 1:
            continue
        out.append(c)
    return unicodedata.normalize("NFC", "".join(out))


def skeleton(text):
    return "".join(c for c in unicodedata.normalize("NFD", text).casefold()
                   if c.isalnum())


def pseudo(text):  # the harness "pseudo" translation mock
    return re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)


def main():
    report = json.load(open(sys.argv[1], encoding="utf-8"))
    if not report.get("success"):
        exc = report.get("exception") or {}
        fail(f"valid commentary refused: {exc.get('type')} {exc.get('code')}: {exc.get('detail')}")
    out = report.get("output_pdf")
    if not out or not os.path.isfile(out):
        fail("no output PDF")
    import pymupdf

    doc = pymupdf.open(out)
    raw = "\n".join(page.get_text() for page in doc)
    text = unicodedata.normalize("NFC", raw).replace("\u00ad", "")
    text = re.sub(r"-\s*\n\s*", "", text)
    text = dedupe(text)
    if "`" in text or "\ufffd" in text:
        fail(f"garbage characters in output: {sorted(set(c for c in text if c in '`\ufffd'))}")
    glued = re.findall(r"\S*(?:[\u0370-\u03ff\u1f00-\u1fff][A-Za-z]|[A-Za-z][\u0370-\u03ff\u1f00-\u1fff])\S*", text)
    if glued:
        fail(f"Greek words corrupted by stray Latin letters: {glued[:6]}")

    greek, latin, prose = set(), set(), []
    for kind, value in BODY:
        items = [value] if isinstance(value, str) else value
        for item in items:
            nfc = unicodedata.normalize("NFC", item)
            greek.update(GREEK.findall(nfc))
            if kind in ("l", "p"):
                latin.update(w for w in LATIN.findall(nfc)
                             if any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", w)))
            if kind in ("p", "h"):
                prose.append(item)
    greek = {w for w in greek if any(c.isalpha() for c in w)}
    out_greek = set(GREEK.findall(text))
    out_latin = set(LATIN.findall(text))
    missing = sorted(greek - out_greek)
    if missing:
        near = sorted(w for w in out_greek - greek)[:8]
        fail(f"{len(missing)}/{len(greek)} Greek words lost or altered, e.g. {missing[:8]}; "
             f"output has instead {near}")
    missing = sorted(latin - out_latin)
    if missing:
        fail(f"{len(missing)}/{len(latin)} Latin words with macrons/breves lost or altered: {missing[:8]}")

    body = skeleton(text)
    lost = [p[:60] for p in prose if skeleton(pseudo(p)) not in body]
    if lost:
        fail(f"{len(lost)}/{len(prose)} English paragraphs/headings not fully present as translated "
             f"text: {lost[:3]}")
    if text.count("CZ:") < len([k for k, _ in BODY if k == "p"]):
        fail(f"only {text.count('CZ:')} translated paragraphs in output")
    print(f"OK: {len(prose)} prose blocks translated, {len(greek)} Greek and {len(latin)} "
          f"Latin diacritic words preserved")


if __name__ == "__main__":
    main()
