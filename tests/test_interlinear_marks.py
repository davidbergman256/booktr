"""Scansion tiers, interlinear glosses and overstruck Greek accents.

Classics books made with Word overstrike/ruby fields draw every metrical
mark, gloss word and diacritic as a separate, smaller glyph on a raised
baseline. When the tier sits tight above the verse its boxes overlap the
verse line, and it must not be read as the line's superscripts.
"""
from __future__ import annotations

from booktr.engine.document import _line_text, _lines, extract_layout

WIDTH = 5.5  # advance of every 11 pt glyph in these synthetic lines


def _glyph(text: str, x0: float, baseline: float, size: float = 11.0, width: float = WIDTH,
           font: str = "Serif-Italic") -> dict:
    return {"text": text, "x0": x0, "x1": x0 + width, "top": baseline - size, "bottom": baseline,
            "size": size, "fontname": font}


def _words(text: str, x: float, baseline: float) -> tuple[list[dict], list[float]]:
    """Glyphs of a line (words 4.5 pt apart) and the centre of every glyph."""
    chars, centres = [], []
    for ch in text:
        if ch == " ":
            x += 4.5
            centres.append(x)
            continue
        chars.append(_glyph(ch, x, baseline))
        centres.append(x + WIDTH / 2)
        x += WIDTH
    return chars, centres


def _scanned_verse(verse: str, baseline: float, lift: float = 8.5) -> list[dict]:
    """A verse with a long/short mark over every vowel, 8 pt, `lift` above it."""
    chars, centres = _words(verse, 108, baseline)
    marks = []
    for n, ch in enumerate(verse):
        if ch.lower() in "aeiouāēīōū":
            mark = "\u2013" if n % 3 == 0 else "\u23d1"
            marks.append(_glyph(mark, centres[n] - 2, baseline - lift, size=8, width=4, font="FreeSerif"))
    return chars + marks


def _prose(baseline: float) -> list[dict]:
    text = "The marks printed above each verse show long and short syllables."
    return _words(text, 72, baseline)[0]


VERSES = ["Arma virumque cano Troiae qui primus ab oris",
          "Italiam fato profugus Laviniaque venit"]


def test_tight_scansion_tier_is_its_own_line_not_spliced_into_the_verse():
    chars = _prose(400) + _scanned_verse(VERSES[0], 430) + _scanned_verse(VERSES[1], 452)
    lines = [_line_text(line) for line in _lines(chars)]
    for verse in VERSES:
        assert verse in lines, lines
    mark_lines = [text for text in lines if text and set(text) <= set("\u2013\u23d1 ")]
    assert len(mark_lines) == 2, lines
    assert not any("^" in text for text in lines), lines

    text = "\n".join(block["text"] for block in extract_layout(chars, 595, 842, 2)["blocks"])
    assert "^" not in text
    for verse in VERSES:
        assert verse in text, text


def test_tight_interlinear_gloss_words_stay_off_the_latin_line():
    latin, centres = _words("Arma virumque cano", 108, 300)
    gloss = []
    for word, at in (("arms", 1), ("and-the-man", 8), ("I-sing", 16)):
        x = centres[at] - len(word) * 1.6
        for ch in word:
            gloss.append(_glyph(ch, x, 292, size=6.5, width=3.2, font="Serif"))
            x += 3.2
    lines = [_line_text(line) for line in _lines(latin + gloss)]
    assert "Arma virumque cano" in lines, lines
    assert not any("^" in text for text in lines), lines


def test_footnote_markers_and_exponents_after_words_stay_on_their_line():
    chars, centres = _words("one two three and x", 72, 200)
    raised = []
    for n in (2, 6, 12, 18):  # after "one", "two", "three" and the exponent of x
        raised.append(_glyph(str(n % 9), centres[n] + WIDTH / 2 + .2, 196, size=7, width=3.5))
    lines = _lines(chars + raised)
    assert len(lines) == 1
    assert _line_text(lines[0]) == "one2two6three3and x\u2070"


def test_overstruck_greek_breathings_and_accents_compose():
    base = "μηνιν αειδε θεα Πηληιαδεω Αχιληος"
    chars, centres = _words(base, 108, 260)
    marks = {1: ["\u1fc0"], 6: ["\u1fbf", "\u00b4"], 14: ["`"], 20: ["\u00a8"], 21: ["\u00b4"], 30: ["\u1fc0"]}
    for n, glyphs in marks.items():
        for mark in glyphs:
            chars.append(_glyph(mark, centres[n] - 1.5, 258.5, size=8, width=3, font="FreeSerif"))
    # a breathing before a capital (Ἀ) is set in front of the letter
    chars.append(_glyph("\u1fbf", centres[26] - WIDTH / 2 - 2.7, 257.8, size=8, width=2.4, font="FreeSerif"))
    lines = _lines(chars)
    assert len(lines) == 1
    text = _line_text(lines[0])
    assert text.replace("\u1fbf\u0391", "\u1f08") == "μῆνιν ἄειδε θεὰ Πηληϊάδεω Ἀχιλῆος", text
