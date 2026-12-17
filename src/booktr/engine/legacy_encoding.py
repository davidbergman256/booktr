"""Repair text layers of legacy 8-bit Cyrillic ("Cyr") fonts.

Many 1990s/2000s Russian, Ukrainian and Bulgarian PDFs use fonts such as
"Times New Roman Cyr" whose Cyrillic glyphs sit in the Windows-1251 code
positions of a WinAnsi (Windows-1252) font. The page renders correctly,
but every extractor maps those codes to Western letters: "Ãëàâà ïåðâàÿ"
instead of "Глава первая". Real Western text never consists mostly of
U+00C0-U+00FF letters, so a font whose letters do, and which decodes to
Cyrillic with a natural share of vowels, is re-read as Windows-1251.

Short quotations in such a font inside English prose (or a "Cyr" font that
also sets the English text) are decided per word: words made only of
U+00C0-U+00FF letters are re-read as Windows-1251, or Windows-1253 when
the font is named "Greek"; Greek in an unnamed font cannot be told apart
safely and sends the page to OCR (``has_legacy_words``).
"""
from __future__ import annotations

import re
from collections import defaultdict

_VOWELS = set("аеёиоуыэюяіїєўАЕЁИОУЫЭЮЯІЇЄЎ")
# Western letters that legacy Cyrillic text decodes from; × and ÷ are symbols.
_WESTERN_HIGH = {chr(code) for code in range(0xC0, 0x100)} - {"×", "÷"}
# Windows-1252 bytes of each language's most frequent letters, which are
# rare letters in the other code page (Russian о а и; Greek α ο ι τ).
_MARKERS = {"cp1251": set(b"\xee\xe0\xe8\xce\xc0\xc8"), "cp1253": set(b"\xe1\xef\xe9\xf4\xc1\xcf\xc9\xd4")}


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


def _markers(texts: list[str], codepage: str) -> int:
    return sum(ord(ch) < 0x100 and ord(ch) in _MARKERS[codepage] for text in texts for ch in text)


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
    # but decoded as Cyrillic they have implausibly few or many vowels; a
    # short Greek quotation has more of Greek's most frequent letters.
    if candidates < 20:
        return _markers(texts, "cp1251") >= _markers(texts, "cp1253")
    return .25 <= vowels / candidates <= .6


def _decode(text: str) -> str:
    return "".join(_cp1251(ch) or ch for ch in text)


# Quotations in a legacy font inside English prose: the font (or the page)
# is mostly ASCII, so only its words made entirely of U+0080-U+00FF are read
# again, as Windows-1251 Cyrillic or Windows-1253 Greek.
_CODEPAGES = {"cp1251": ("\u0400", "\u04ff"), "cp1253": ("\u0370", "\u03ff")}
_HINTS = {"cp1251": re.compile(r"cyr", re.I), "cp1253": re.compile(r"greek|grk", re.I)}

def _word_reading(word: str, codepage: str) -> str | None:
    """The word in ``codepage`` if it is a legacy-font word of that script."""
    if any(ch.isascii() and ch.isalnum() for ch in word):
        return None
    low, high = _CODEPAGES[codepage]
    out, letters = [], 0
    for ch in word:
        if ch.isascii():
            out.append(ch)
            continue
        try:
            decoded = ch.encode("cp1252").decode(codepage)
        except (UnicodeEncodeError, UnicodeDecodeError):
            return None
        if low <= decoded <= high and decoded.isalpha():
            letters += 1
        elif decoded != ch or ch.isalpha():
            return None   # a symbol or a letter of no script: not this code page
        out.append(decoded)
    return "".join(out) if letters else None


def _words(chars: list[dict]) -> list[list[int]]:
    """Indices of each word's glyphs: one font, one baseline, no space or gap."""
    words: list[list[int]] = []
    previous = None
    for index, char in enumerate(chars):
        text = char.get("text") or ""
        if not text.strip():
            previous = None
            continue
        size = float(char.get("size") or 10)
        if (previous is None or char.get("fontname") != previous.get("fontname")
                or abs(float(char.get("bottom", 0)) - float(previous.get("bottom", 0))) > .2 * size
                or not -.1 * size <= float(char.get("x0", 0)) - float(previous.get("x1", 0)) <= .15 * size):
            words.append([])
        words[-1].append(index)
        previous = char
    return words


def _plausible_cyrillic(words: list[str]) -> bool:
    """Words of an unnamed font read as Russian rather than Greek or noise."""
    readable = [_word_reading(text, "cp1251") or "" for text in words]
    letters = sum(ch.isalpha() for text in readable for ch in text)
    if letters < 4 or not all(readable):
        return False
    vowels = sum(ch in _VOWELS for text in readable for ch in text)
    return (_markers(words, "cp1251") > _markers(words, "cp1253")
            and (letters < 20 or .25 <= vowels / letters <= .6))


def _legacy_words(chars: list[dict], skip: set) -> dict[int, str]:
    """New text of the glyphs of legacy-font words in otherwise readable fonts."""
    by_font: dict[object, list[tuple[list[int], str]]] = defaultdict(list)
    for word in _words(chars):
        font = chars[word[0]].get("fontname")
        text = "".join(chars[i].get("text") or "" for i in word)
        if font not in skip and any(ch in _WESTERN_HIGH for ch in text):
            by_font[font].append((word, text))
    result: dict[int, str] = {}
    for font, words in by_font.items():
        # Words of two or more high letters are never English, French or
        # German; a single letter ("è" = "и") only beside such words.
        long_words = [text for _, text in words if sum(ch in _WESTERN_HIGH for ch in text) >= 2]
        codepage = next((cp for cp, pattern in _HINTS.items() if pattern.search(str(font or ""))), None)
        if codepage is None:
            if not _plausible_cyrillic(long_words):
                continue  # Greek, Hebrew ... in an unnamed font: not safely decodable
            codepage = "cp1251"
        for word, text in words:
            reading = _word_reading(text, codepage)
            if reading is None or reading == text:
                continue
            for index in word:
                original = chars[index].get("text") or ""
                result[index] = "".join(_word_reading(ch, codepage) or ch if not ch.isascii() else ch
                                        for ch in original)
    return result


def decode_legacy_cyrillic(chars: list[dict]) -> list[dict]:
    """Re-read glyphs of legacy Cyrillic/Greek fonts; other text stays untouched.

    A font whose letters are mostly legacy Cyrillic is decoded as a whole.
    Elsewhere only words made entirely of U+00C0-U+00FF letters are read
    again (quotations in a "Cyr"/"Greek" face inside English prose), so
    Latin text such as names or French quotations is never converted.
    """
    by_font: dict[object, list[str]] = defaultdict(list)
    for char in chars:
        by_font[char.get("fontname")].append(char.get("text") or "")
    legacy = {font for font, texts in by_font.items()
              if any(ord(ch) >= 0x80 for text in texts for ch in text) and _legacy_cyrillic(texts)
              and not _HINTS["cp1253"].search(str(font or ""))}
    words = _legacy_words(chars, legacy)
    if not legacy and not words:
        return chars
    return [{**char, "text": _decode(char["text"])}
            if char.get("fontname") in legacy and char.get("text")
            else {**char, "text": words[index]} if index in words else char
            for index, char in enumerate(chars)]


def has_legacy_words(text: str) -> bool:
    """Plain text holds words made only of U+00C0-U+00FF letters.

    Such words (at least four letters in all) are legacy 8-bit text that
    no font name or statistics could decode: never prose of a Latin script.
    """
    letters = 0
    for word in text.split():
        high = sum(ch in _WESTERN_HIGH for ch in word)
        if high >= 2 and not word.isascii() and _word_reading(word, "cp1251"):
            letters += high
    return letters >= 4


def looks_garbled(text: str) -> bool:
    """Prose made mostly of U+00C0-U+00FF letters is a mis-mapped 8-bit font."""
    letters = [ch for ch in text if ch.isalpha()]
    high = sum(ch in _WESTERN_HIGH for ch in letters)
    return high >= 20 and high >= .6 * len(letters)
