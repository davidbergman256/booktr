"""Turn glyph text that prints fine but is not readable Unicode into text.

Word and other office tools write text layers that viewers display but
that are not the printed characters:

* fonts flagged "symbolic" (decorative headings, handwriting faces, Symbol,
  Wingdings) put every glyph code at U+F020-U+F0FF in the private use
  area, so "Chapter" arrives as U+F043 U+F068 ...;
* bullets and check boxes from Symbol/Wingdings arrive as U+F0B7, U+F0FC;
* curly quotes and dashes of old fonts arrive as C1 controls U+0091-U+0096,
  Windows-1252 bytes read as Unicode;
* space-like glyphs carry NUL/ESC, and BOMs or lone surrogates come from
  pasted web text or broken /ActualText.

None of these may reach the translator or Typst, which prints them as hex
boxes. Text of a symbol font is read back from its codes when the codes
spell words; known Word bullets become their Unicode symbols; other private
use glyphs, controls and noncharacters are dropped (a space-like glyph
keeps its gap, which the line reader turns into a word space).
"""
from __future__ import annotations

import re

from .fontsubst import _SYMBOL

# Bullets and boxes Word inserts from Symbol and Wingdings (code + 0xF000).
_WORD_SYMBOLS = {
    0xF0B7: "\u2022", 0xF0A7: "\u25aa", 0xF06C: "\u25cf", 0xF06E: "\u25a0", 0xF06F: "\u25a1",
    0xF071: "\u2751", 0xF075: "\u25c6", 0xF076: "\u2756", 0xF0A8: "\u25fb", 0xF0D8: "\u27a2",
    0xF0E8: "\u2794", 0xF0FB: "\u2717", 0xF0FC: "\u2713", 0xF0FD: "\u2612", 0xF0FE: "\u2611",
}
# Fonts whose codes are pictures or Greek letters, never Latin text.
_PICTURE_FONTS = re.compile(r"symbol|wingding|webding|dingbat|mt ?extra", re.I)
_PRIVATE_USE = re.compile("[\ue000-\uf8ff\U000f0000-\U0010ffff]")
_WORD = re.compile(r"[^\W\d_]{2,}")


def _byte(code: int) -> str:
    """The Windows-1252 character of one byte; "" where it has none."""
    try:
        return bytes([code]).decode("cp1252")
    except UnicodeDecodeError:
        return ""


def _symbol_code(ch: str) -> int | None:
    code = ord(ch)
    return code - 0xF000 if 0xF020 <= code <= 0xF0FF else None


def _spelling_fonts(chars: list[dict]) -> set:
    """Fonts whose U+F0xx codes spell words, i.e. Latin text of a symbol font.

    A bullet or check mark stands alone between glyphs of other fonts;
    a decorative heading or letter typeface yields runs of letters.
    """
    streams: dict[object, list[str]] = {}
    previous: dict | None = None
    for char in chars:
        font = char.get("fontname")
        stream = streams.setdefault(font, [])
        # A word continues only in the same font along the same baseline.
        if (previous is None or font != previous.get("fontname")
                or abs(float(char.get("bottom", 0)) - float(previous.get("bottom", 0))) > 1
                or float(char.get("x0", 0)) < float(previous.get("x0", 0))):
            stream.append("\n")
        previous = char
        for ch in char.get("text") or "":
            code = _symbol_code(ch)
            stream.append("\n" if code is None else _byte(code) or "\n")
    spelling = set()
    for font, stream in streams.items():
        if font is not None and _PICTURE_FONTS.search(str(font)):
            continue
        text = "".join(stream)
        codes = sum(not ch.isspace() for ch in text)
        letters = sum(map(len, _WORD.findall(text)))
        if letters >= 4 and letters >= .4 * codes:
            spelling.add(font)
    return spelling


def _clean(text: str, spelling: bool) -> str:
    if text.isascii() and text.isprintable():
        return text
    # Join surrogate pairs split by /ActualText and drop lone halves.
    text = text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")
    out = []
    for ch in text:
        code = ord(ch)
        symbol = _symbol_code(ch)
        if symbol is not None:
            out.append(_byte(symbol) if spelling else _WORD_SYMBOLS.get(code, ch))
        elif 0x80 <= code <= 0x9F:
            out.append(_byte(code))            # cp1252 quotes and dashes
        elif (code < 0x20 and ch not in "\t\n\r") or code == 0x7F:
            continue
        elif code in (0xFEFF, 0xFFFE, 0xFFFF) or 0xFDD0 <= code <= 0xFDEF:
            continue
        else:
            out.append(ch)
    return "".join(out)


_SYMBOL_FONT = re.compile(r"symbol", re.I)


def _symbol_greek(chars: list[dict]) -> dict[int, str]:
    """Greek typed in Word's Symbol font: U+F0xx codes of the Symbol encoding.

    A run of two or more letter codes along one baseline ("Εν αρχη") is
    Greek text; a lone code stays a bullet or box.
    """
    def greek(ch: str) -> str | None:
        code = _symbol_code(ch)
        letter = _SYMBOL[code - 0x20] if code is not None else ""
        return letter if letter.isalpha() else None

    result: dict[int, str] = {}
    run: list[int] = []
    previous = None

    def close():
        letters = [i for i in run if greek(chars[i]["text"])]
        if len(letters) >= 2:
            for i in run:
                result[i] = greek(chars[i]["text"]) or " "
        run.clear()

    for index, char in enumerate(chars):
        text = char.get("text") or ""
        font = char.get("fontname")
        if (len(text) != 1 or font is None or not _SYMBOL_FONT.search(str(font))
                or not (greek(text) or text == "\uf020")):
            close()
            previous = None
            continue
        if previous is not None and (font != previous.get("fontname") or abs(
                float(char.get("bottom", 0)) - float(previous.get("bottom", 0))) > 1
                or float(char.get("x0", 0)) < float(previous.get("x0", 0))):
            close()
        run.append(index)
        previous = char
    close()
    return result


def decoded_texts(chars: list[dict]) -> list[str]:
    """Readable text of each glyph; unmapped private-use characters remain."""
    spelling = _spelling_fonts(chars)
    greek = _symbol_greek(chars) if any("\uf020" < (c.get("text") or " ")[:1] <= "\uf0ff" for c in chars) else {}
    return [greek[i] if i in greek else _clean(char.get("text") or "", char.get("fontname") in spelling)
            for i, char in enumerate(chars)]


def unmapped(text: str) -> bool:
    """The text still holds private-use characters no font mapping explains."""
    return bool(_PRIVATE_USE.search(text))


def readable_glyphs(chars: list[dict]) -> list[dict]:
    """Glyphs with readable text; glyphs whose text is unreadable are dropped."""
    result = []
    for char, text in zip(chars, decoded_texts(chars)):
        if text != char.get("text") or unmapped(text):
            text = _PRIVATE_USE.sub("", text)
            if not text:
                continue
            char = {**char, "text": text}
        result.append(char)
    return result
