"""Repair text layers of legacy 8-bit Cyrillic ("Cyr") fonts.

Many 1990s/2000s Russian, Ukrainian and Bulgarian PDFs use fonts such as
"Times New Roman Cyr" whose Cyrillic glyphs sit in the Windows-1251 code
positions of a WinAnsi (Windows-1252) font. The page renders correctly,
but every extractor maps those codes to Western letters: "Ãëàâà ïåðâàÿ"
instead of "Глава первая". Real Western text never consists mostly of
U+00C0-U+00FF letters, so a font whose letters do, and which decodes to
Cyrillic with a natural share of vowels, is re-read as Windows-1251.
"""
from __future__ import annotations

from collections import defaultdict

_VOWELS = set("аеёиоуыэюяіїєўАЕЁИОУЫЭЮЯІЇЄЎ")
# Western letters that legacy Cyrillic text decodes from; × and ÷ are symbols.
_WESTERN_HIGH = {chr(code) for code in range(0xC0, 0x100)} - {"×", "÷"}


def _cp1251(ch: str) -> str | None:
    """The Windows-1251 reading of one Windows-1252 character, if any."""
    if ord(ch) < 0x80:
        return ch
    try:
        return ch.encode("cp1252").decode("cp1251")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return None


def _is_cyrillic_letter(ch: str | None) -> bool:
    return bool(ch) and "\u0400" <= ch <= "\u04ff" and ch.isalpha()


def _legacy_cyrillic(texts: list[str]) -> bool:
    """True when these strings are Windows-1251 Cyrillic read as Windows-1252."""
    candidates = vowels = other_letters = 0
    for text in texts:
        for ch in text:
            if ord(ch) < 0x80:
                other_letters += ch.isalpha()
                continue
            decoded = _cp1251(ch)
            if _is_cyrillic_letter(decoded):
                candidates += 1
                vowels += decoded in _VOWELS
            elif ch.isalpha():
                other_letters += 1
    if candidates < 4 or candidates < .7 * (candidates + other_letters):
        return False
    # Other code pages (Greek, Turkish ...) also come out as Latin-1 letters,
    # but decoded as Cyrillic they have implausibly few or many vowels.
    return candidates < 20 or .25 <= vowels / candidates <= .6


def _decode(text: str) -> str:
    return "".join(_cp1251(ch) or ch for ch in text)


def decode_legacy_cyrillic(chars: list[dict]) -> list[dict]:
    """Re-read glyphs of legacy Cyrillic fonts; other fonts stay untouched.

    The decision is made per font, so Latin text in another face on the same
    page (names, French quotations) is never converted.
    """
    by_font: dict[object, list[str]] = defaultdict(list)
    for char in chars:
        by_font[char.get("fontname")].append(char.get("text") or "")
    legacy = {font for font, texts in by_font.items()
              if any(ord(ch) >= 0x80 for text in texts for ch in text) and _legacy_cyrillic(texts)}
    if not legacy:
        return chars
    return [{**char, "text": _decode(char["text"])}
            if char.get("fontname") in legacy and char.get("text") else char
            for char in chars]


def looks_garbled(text: str) -> bool:
    """Prose made mostly of U+00C0-U+00FF letters is a mis-mapped 8-bit font."""
    letters = [ch for ch in text if ch.isalpha()]
    high = sum(ch in _WESTERN_HIGH for ch in letters)
    return high >= 20 and high >= .6 * len(letters)
