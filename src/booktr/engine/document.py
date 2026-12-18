"""Geometry-aware book interchange data, independent of translation providers.

Assets and note bodies have stable IDs. Only prose changes during translation;
note anchors remain opaque tokens until the renderer resolves them.
"""
from __future__ import annotations

import bisect
import math
import re
import statistics
import unicodedata
from collections import Counter

from .codepoints import decoded_texts, readable_glyphs, unmapped
from .legacy_encoding import decode_legacy_cyrillic

SCHEMA_VERSION = 2
NOTE_TOKEN = re.compile(r"\[\[FN:([\w.-]+)\]\]")
# Kana, CJK ideographs and punctuation, full-width forms (no word spaces).
_CJK = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef]")
# Chicago/LaTeX symbol labels: * † ‡ § ‖ ¶ (doubled when they run out), #.
_NOTE_START = re.compile(r"^(\d{1,3}|[*†‡§‖¶]+|#{1,2}(?=\s))(?:[.)]?\s+|(?=[A-Za-zÀ-ž]))(.+)$")
# A raised marker in the prose whose note is not on its own page (endnotes);
# ingest links it to its note later or prints the marker again.
REF_TOKEN = re.compile(r"\[\[REF:([A-Za-z]{1,4}|\d{1,3}|[*†‡§‖¶#]{1,3})\]\]")


def note_tokens(text: str) -> list[str]:
    return NOTE_TOKEN.findall(text)


def footnote_id(page: int, number: int) -> str:
    return f"fn-p{page:04d}-{number:03d}"


def without_overprints(chars: list[dict]) -> list[dict]:
    """Read overprinted copies of a glyph once, as PDF viewers do.

    Fake bold draws each run twice a fraction of a point apart, and drop
    shadows draw a lighter copy offset a little right and down. Either would
    otherwise interleave into "TThhee" letter salad. A genuine repeated
    letter ("ll", "ee") sits a full advance further along the same
    baseline, so a copy counts as overprint only when it overlaps most of
    the glyph on the baseline, or sits on a slightly lower or higher
    baseline (a shadow) within one advance. The topmost copy is kept.
    Whole-run copies at a larger constant offset (hard shadows, echoes) are
    dropped first by _shadow_runs.
    """
    shadows = _shadow_runs(chars)
    if shadows:
        chars = [char for n, char in enumerate(chars) if n not in shadows]
    kept: list[dict] = []
    cells: dict[tuple, list[int]] = {}
    for char in reversed(chars):
        text = char.get("text")
        if not text or text in ("\r", "\n", "\t"):
            kept.append(char)
            continue
        size = max(float(char.get("size") or 0), 1.0)
        width = max(float(char["x1"]) - float(char["x0"]), size * .1)
        gx, gy = int(float(char["x0"]) // size), int(float(char["bottom"]) // size)
        duplicate = False
        for cx in (gx - 1, gx, gx + 1):
            for cy in (gy - 1, gy, gy + 1):
                for index in cells.get((text, round(size * 2), cx, cy), ()):
                    other = kept[index]
                    dx = abs(float(char["x0"]) - float(other["x0"]))
                    dy = abs(float(char["bottom"]) - float(other["bottom"]))
                    if dy > size * .3:
                        continue
                    # Accents of neighbouring letters (Šť) stand one
                    # letter apart at differing heights: no shadow.
                    if dx < width * .6 if dy < .5 or text in _SPACING_ACCENTS else dx < width:
                        duplicate = True
                        break
                if duplicate:
                    break
            if duplicate:
                break
        if duplicate:
            continue
        cells.setdefault((text, round(size * 2), gx, gy), []).append(len(kept))
        kept.append(char)
    kept.reverse()
    return kept


def _shadow_runs(chars: list[dict]) -> set[int]:
    """Indices of glyphs in runs drawn again later at one constant offset.

    Office "Offset" shadows, Canva "Echo" and similar effects draw a whole
    run (a heading, each line of a box) once more, a few points right
    and/or down, behind the real text. Per glyph such a copy can look like
    a separate letter ("Spriing") or a separate line. A run here is a
    stretch of the content stream in one font, colour and size along one
    baseline. An earlier run with the same letters as a later run, every
    glyph displaced by the same vector of at most 0.6 em, is its shadow;
    the topmost (last drawn) copy is kept. Real text repeated on the next
    line sits at least a line's leading away, and repeated words on one
    line a word's width plus a space.
    """
    runs: list[list[int]] = []
    spaces: dict[int, list[int]] = {}  # word spaces inside each run go with it
    for n, char in enumerate(chars):
        text = char.get("text")
        if not text or not text.strip():
            if runs and text == " " and n - runs[-1][-1] <= 3:
                spaces.setdefault(len(runs) - 1, []).append(n)
            continue  # spaces neither start nor break a run
        if runs:
            last = chars[runs[-1][-1]]
            size = max(float(char.get("size") or 0), 1.0)
            if (n - runs[-1][-1] <= 3
                    and abs(float(char.get("size") or 0) - float(last.get("size") or 0)) < .01
                    and abs(float(char["bottom"]) - float(last["bottom"])) < .05 * size
                    and float(char["x0"]) >= float(last["x0"]) - .1 * size
                    and all(char.get(k) == last.get(k) for k in ("fontname", "non_stroking_color", "stroking_color"))):
                runs[-1].append(n)
                continue
        runs.append([n])
    by_text: dict[tuple, list[tuple[int, list[int]]]] = {}
    dropped: set[int] = set()
    for index, run in enumerate(runs):
        if sum(chars[n]["text"].isalnum() for n in run) < 2:
            continue
        size = max(float(chars[run[0]].get("size") or 0), 1.0)
        key = (round(size * 2), "".join(chars[n]["text"] for n in run))
        for earlier_index, earlier in by_text.get(key, ()):
            if earlier[0] in dropped:
                continue
            first, copy = chars[run[0]], chars[earlier[0]]
            dx = float(first["x0"]) - float(copy["x0"])
            dy = float(first["bottom"]) - float(copy["bottom"])
            if math.hypot(dx, dy) > .6 * size:
                continue
            tolerance = max(.15, .02 * size)
            if all(abs(float(chars[a]["x0"]) - float(chars[b]["x0"]) - dx) <= tolerance
                   for a, b in zip(run, earlier)):
                dropped.update(earlier)
                dropped.update(n for n in spaces.get(earlier_index, ()) if earlier[0] < n < earlier[-1])
        by_text.setdefault(key, []).append((index, run))
    return dropped


def _lines(chars: list[dict], *, ltr_base: bool = False, near: bool = False) -> list[dict]:
    """Group baselines before small superscripts, preserving positioned markers.

    ltr_base: the text was laid out with a left-to-right paragraph direction
    (BookTr's own Czech output), so no line is read as a right-to-left line.
    near: smaller type joins a line only beside or among its glyphs. Without
    it, smaller type anywhere on (or raised over) the baseline joins and the
    line is marked "far" (a margin note or pull quote may be mixed into it).
    """
    lines: list[dict] = []
    # Glyphs sharing an x0 (zero-advance joiners and marks) keep their
    # content-stream order, so emoji ZWJ sequences stay intact.
    order = {id(char): n for n, char in enumerate(chars)}
    # Spacing accents go last: placed by their letters, a háček raised over
    # an ascender (ď, ť, ľ) never starts a line of accents of its own.
    for char in sorted(chars, key=lambda c: (c.get("text") in _SPACING_ACCENTS, -float(c["size"]), c["top"], c["x0"])):
        if not char.get("text") or char["text"] in ("\r", "\n", "\t"):
            continue
        size = float(char["size"])
        if char["text"] in _SPACING_ACCENTS and (line := _accented_line(char, lines)):
            line["chars"].append(char)
            line["top"] = min(line["top"], char["top"])
            continue
        matches = [line for line in lines if (
            abs(char["bottom"] - line["baseline"]) <= max(1.8, size * 0.22)
            or (size < line["size"] * .85
                and char["bottom"] >= line["top"]
                and char["top"] <= line["baseline"] - line["size"] * .25
                # A lone initial several lines tall is a drop cap: text
                # beside it is body lines, never its superscripts. Nor
                # is a line of text level with a bullet or an icon glyph's
                # upper half: a superscript rises less than half its base.
                and not (len(line["chars"]) == 1 and (size < line["size"] * .5 or
                                                      char["bottom"] < line["baseline"] - line["size"] * .5)))
        ) and not (near and _apart(char, line))]
        if matches:
            line = min(matches, key=lambda line: abs(char["bottom"] - line["baseline"]))
            if _apart(char, line):
                line["far"] = True
            line["chars"].append(char)
            line["top"] = min(line["top"], char["top"])
            line["bottom"] = max(line["bottom"], char["bottom"])
            line["x0"] = min(line["x0"], char["x0"])
            line["x1"] = max(line["x1"], char["x1"])
        else:
            lines.append({"chars": [char], "baseline": char["bottom"], "size": size,
                          "top": char["top"], "bottom": char["bottom"], "x0": char["x0"], "x1": char["x1"]})
    lines = [part for line in lines for part in _split_mark_tiers(line)]
    for line in lines:
        line["chars"] = _with_composed_accents(sorted(line["chars"], key=lambda c: (c["x0"], order[id(c)])))
    # Accents left hovering over a line without a letter are no text: as a
    # line of their own they would split the paragraph below them.
    lines = [line for line in lines if not (
        all(c["text"] in _SPACING_ACCENTS or not c["text"].strip() for c in line["chars"])
        and any(c["text"] in _SPACING_ACCENTS for c in line["chars"])
        and any(0 < other["baseline"] - line["baseline"] <= .75 * max(line["size"], other["size"])
                for other in lines if other is not line))]
    for line in lines:
        line["x0"] = min(c["x0"] for c in line["chars"])
        line["x1"] = max(c["x1"] for c in line["chars"])
        _rebase_big_operators(line)
    lines = _with_drop_caps(sorted(lines, key=lambda line: (line["top"], line["x0"])))
    for line in lines:
        logical = reading_order(line["chars"], line["size"], _tracking(line), ltr_base=ltr_base)
        if logical is not line["chars"]:
            line["chars"], line["logical"] = logical, True
    return lines


def _accented_line(accent: dict, lines: list[dict]) -> dict | None:
    """The line of the letter a spacing accent is drawn over, if any.

    TeX's \\accent raises the accent by the letter's height above the
    x-height, so over an ascender or a capital (ď, ť, Ž) it can stand
    further above the baseline than grouping tolerates. Centred over the
    letter and raised less than half an em, it belongs to that letter.
    """
    size = max(float(accent["size"]), .1)
    center = (float(accent["x0"]) + float(accent["x1"])) / 2
    width = max(float(accent["x1"]) - float(accent["x0"]), .1)
    for line in lines:
        rise = line["baseline"] - float(accent["bottom"])
        if not 0 <= rise <= .5 * max(size, line["size"]):
            continue
        for base in line["chars"]:
            text = base.get("text", "")
            overlap = min(float(base["x1"]), float(accent["x1"])) - max(float(base["x0"]), float(accent["x0"]))
            if (len(text) == 1 and text.isalpha() and text not in _SPACING_ACCENTS
                    and .6 <= size / max(float(base["size"]), .1) <= 1.6
                    and float(base["x0"]) < center < float(base["x1"]) and overlap >= width * .5
                    and float(accent["bottom"]) <= float(base["bottom"])):
                return line
    return None


def _split_mark_tiers(line: dict) -> list[dict]:
    """Read a tier of small glyphs drawn over the letters as a line of its own.

    Grouping takes small glyphs whose boxes reach into a line's top as its
    superscripts. Footnote markers and exponents sit after a word; a
    scansion tier (– ⏑ | over the syllables) or interlinear gloss words
    printed tight above a verse sit over the letters. Merged into the line
    they would be spliced into its words ("A– rma⏑ vi⏑r|"). A tier is three
    or more small glyphs on one raised baseline, most of them centred over
    letters of the line; spacing accents (¯ ´ ῀) are left to be composed.
    """
    size = line["size"]

    def raised(char):
        small = float(char["size"])
        return small < size * .85 and line["baseline"] - char["bottom"] > max(1.8, small * .22)

    small = sorted((c for c in line["chars"] if raised(c)), key=lambda c: c["bottom"])
    if len(small) < 3:
        return [line]
    letters = [c for c in line["chars"] if not raised(c) and c["text"].strip()]
    tiers: list[list[dict]] = []
    for char in small:
        if tiers and char["bottom"] - tiers[-1][-1]["bottom"] <= max(1.0, float(char["size"]) * .15):
            tiers[-1].append(char)
        else:
            tiers.append([char])
    parts: list[dict] = []
    for tier in tiers:
        glyphs = [c for c in tier if c["text"].strip() and c["text"] not in _SPACING_ACCENTS]
        over = sum(1 for c in glyphs
                   if any(b["x0"] < (c["x0"] + c["x1"]) / 2 < b["x1"] for b in letters))
        if len(glyphs) >= 3 and over * 3 >= len(glyphs) * 2:
            parts.append({"chars": tier, "baseline": statistics.median(c["bottom"] for c in tier),
                          "size": max(float(c["size"]) for c in tier),
                          "top": min(c["top"] for c in tier), "bottom": max(c["bottom"] for c in tier)})
    if not parts or not letters:
        return [line]
    moved = {id(c) for part in parts for c in part["chars"]}
    rest = [c for c in line["chars"] if id(c) not in moved]
    line.update(chars=rest, top=min(c["top"] for c in rest), bottom=max(c["bottom"] for c in rest))
    return [*parts, line]


def _math_symbol(text: str) -> bool:
    return len(text) == 1 and unicodedata.category(text) in ("Sm", "Ps", "Pe")


def _big_operator(char: dict, line: dict) -> bool:
    """An enlarged operator or delimiter of displayed maths (∫, ∑, √, big brackets)."""
    return float(char["size"]) >= line["size"] * 1.15 and _math_symbol(char["text"])


def _rebase_big_operators(line: dict) -> None:
    """Measure a display-maths line by its text, not by its enlarged ∫ or ∑.

    Grouping starts each line at its largest glyph. An oversized operator
    would make the formula a heading-size line whose ordinary symbols all
    read as raised exponents.
    """
    glyphs = [c for c in line["chars"] if c["text"].strip()]
    rest = [c for c in glyphs if float(c["size"]) < line["size"] / 1.15]
    big = len(glyphs) - len(rest)
    if not rest or big > max(2, len(glyphs) // 4):
        return
    if not all(_math_symbol(c["text"]) for c in glyphs if float(c["size"]) >= line["size"] / 1.15):
        return
    size = max(float(c["size"]) for c in rest)
    line["size"] = size
    line["baseline"] = statistics.median(c["bottom"] for c in rest if float(c["size"]) == size)


# Spacing accents that TeX (OT1) and some DTP tools draw as separate glyphs.
_SPACING_ACCENTS = {"\u00b4": "\u0301", "`": "\u0300", "\u02c6": "\u0302", "\u02dc": "\u0303",
                    "\u00a8": "\u0308", "\u00b8": "\u0327", "\u02c7": "\u030c", "\u02d8": "\u0306",
                    "\u02dd": "\u030b", "\u02da": "\u030a", "\u00af": "\u0304", "\u02d9": "\u0307",
                    # Greek spacing breathings and accents (polytonic overstrike)
                    "\u1fc0": "\u0342", "\u1fbf": "\u0313", "\u1fbd": "\u0313", "\u1ffe": "\u0314",
                    "\u1fcd": "\u0313\u0300", "\u1fce": "\u0313\u0301", "\u1fcf": "\u0313\u0342",
                    "\u1fdd": "\u0314\u0300", "\u1fde": "\u0314\u0301", "\u1fdf": "\u0314\u0342",
                    "\u1fed": "\u0308\u0300", "\u1fee": "\u0308\u0301", "\u1fc1": "\u0308\u0342",
                    "\u1ffd": "\u0301", "\u1fef": "\u0300", "\u0384": "\u0301", "\u0385": "\u0308\u0301",
                    "\u037a": "\u0345"}
# Stacked marks compose in this order: breathing or diaeresis next to the
# letter, then the accent (ἄ is α + psili + oxia, ΐ is ι + dialytika + tonos).
_MARK_ORDER = {"\u0313": 0, "\u0314": 0, "\u0308": 1}


def _with_composed_accents(chars: list[dict]) -> list[dict]:
    """Merge an accent glyph positioned over (or under) a letter into it.

    "e" + "´" drawn on top of each other is "é"; read apart they become
    "e´tude", or "E´ tude" where the centred accent ends past the letter.
    An accent standing beside letters (a typed "don´t") stays as it is.
    """
    if not any(c.get("text") in _SPACING_ACCENTS for c in chars):
        return chars
    result = list(chars)
    applied: dict[int, tuple[str, str]] = {}  # composed glyph -> (letter, marks)
    for accent in [c for c in chars if c.get("text") in _SPACING_ACCENTS]:
        center = (float(accent["x0"]) + float(accent["x1"])) / 2
        width = max(float(accent["x1"]) - float(accent["x0"]), .1)
        position = next(n for n, c in enumerate(result) if c is accent)
        for n in (position - 1, position + 1, position - 2, position + 2):
            if not 0 <= n < len(result):
                continue
            base = result[n]
            text = base.get("text", "")
            overlap = min(float(base["x1"]), float(accent["x1"])) - max(float(base["x0"]), float(accent["x0"]))
            if (len(text) == 1 and text.isalpha() and text not in _SPACING_ACCENTS and float(base["x0"]) < center < float(base["x1"])
                    and overlap >= width * .5):
                letter, marks = applied.get(id(base), ({"\u0131": "i", "\u0237": "j"}.get(text, text), ""))
                marks = "".join(sorted(marks + _SPACING_ACCENTS[accent["text"]], key=lambda m: _MARK_ORDER.get(m, 2)))
                composed = unicodedata.normalize("NFC", letter + marks)
                if len(composed) == 1:
                    result[n] = {**base, "text": composed}
                    applied[id(result[n])] = (letter, marks)
                    del result[position]
                break
    return result


def _with_drop_caps(lines: list[dict]) -> list[dict]:
    """Read a drop cap as the first letter of the line it opens.

    A drop cap is a lone letter (possibly after an opening quote) at least
    twice the size of the two or more lines set beside it. Its top aligns
    with the first of them, so it joins that line's first word ("T" + "HE
    LAMP"), and the lines beside it start at the paragraph's real margin.
    """
    for cap in [line for line in lines if line["chars"]]:
        glyphs = [c for c in cap["chars"] if not c["text"].isspace()]
        if not (1 <= len(glyphs) <= 2 and glyphs[-1]["text"].isalpha()):
            continue
        width = cap["x1"] - cap["x0"]
        beside = [line for line in lines if line is not cap and line["chars"]
                  and line["size"] * 2 <= cap["size"]
                  and cap["x1"] - width * .2 <= line["x0"] <= cap["x1"] + cap["size"] * .5
                  and cap["top"] - line["size"] <= line["top"] < cap["bottom"] - line["size"] * .5]
        if len(beside) < 2:
            continue
        first = min(beside, key=lambda line: line["top"])
        if first["top"] > cap["top"] + (cap["bottom"] - cap["top"]) * .35:
            continue
        start = first["chars"][0]["x0"]
        joined = [{**glyph, "size": first["size"], "top": first["top"], "bottom": first["baseline"],
                   "x0": min(glyph["x0"], start - .1), "x1": start} for glyph in glyphs]
        first["chars"][:0] = joined
        cap["chars"] = []
        for line in beside:
            line["x0"] = cap["x0"]
    return [line for line in lines if line["chars"]]


def _apart(char: dict, line: dict) -> bool:
    """Smaller type well clear of a line's glyphs: text set beside it.

    Superscripts, indices and small capitals touch the text they belong to;
    a margin note or a pull quote in another size is separated from the
    body by a clear strip although their baselines may coincide.
    """
    size = float(char["size"])
    return (size < line["size"] * .85
            and (char["x0"] > line["x1"] + size * .6 or char["x1"] < line["x0"] - size * .6))


def _tracking(line: dict) -> float:
    """Uniform extra letter spacing (Tc/TJ tracking, "C H A P T E R"), else 0.

    Most gaps between adjacent letters of a line are inside words, so a
    lower quartile above the word-gap threshold is spacing added to every
    letter. Only gaps clearly wider than that separate words.
    """
    chars = line["chars"]
    gaps = sorted(b["x0"] - a["x1"] for a, b in zip(chars, chars[1:])
                  if a["text"].isalpha() and b["text"].isalpha())
    threshold = max(.7, line["size"] * .08)
    if len(gaps) < 4:
        # A short word on a line of its own, stretched across the measure
        # (Word's "Distributed" last line "g o n e ."), has too few letter
        # pairs for a quartile. Letters and punctuation all standing apart
        # by much the same gap are one tracked run, not one-letter words.
        gaps = sorted(b["x0"] - a["x1"] for a, b in zip(chars, chars[1:])
                      if _tracked_glyph(a["text"]) and _tracked_glyph(b["text"])
                      and (a["text"].isalpha() or b["text"].isalpha()))
        if (len(gaps) < 2 or sum(c["text"].isalpha() for c in chars) < 2
                or gaps[0] <= threshold
                or sum(gap <= gaps[0] * 1.25 for gap in gaps) * 2 < len(gaps)):
            return 0.0
        return gaps[0]
    quartile = gaps[len(gaps) // 4]
    return quartile if quartile > threshold else 0.0


def _tracked_glyph(text: str) -> bool:
    """A letter or closing/inner punctuation of a tracked word ("u s .")."""
    return text.isalpha() or (len(text) == 1 and text in ".,;:!?'\u2019-")


def _column_gutter(lines: list[dict], width: float, body_size: float,
                   span: tuple[float, float] | None = None) -> tuple[float, float] | None:
    """Return the x-range of a two-column gutter, or None for single-column pages.

    Justified columns often share one baseline grid, so a baseline line can
    contain both columns. A gutter is a central vertical strip that most
    lines do not touch, with column text reaching it from both sides. With
    ``span`` only the glyphs inside that x-range count (one side of a gutter
    already found, which may hold two more columns).
    """
    lo, hi = span or (0.0, width)
    rows = [[(c["x0"], c["x1"]) for c in line["chars"] if c["text"].strip()
             and c["x0"] >= lo and c["x1"] <= hi] for line in lines]
    rows = [row for row in rows if row]
    if len(rows) < 4 or width <= 0:
        return None
    if span:
        lo, hi = min(a for row in rows for a, _ in row), max(b for row in rows for _, b in row)
    strip = max(6.0, body_size * .8)
    centre = (lo + hi) / 2
    best = None
    x = lo + (hi - lo) * .3
    while x + strip <= lo + (hi - lo) * .7:
        crossing = sum(any(a < x + strip and b > x for a, b in row) for row in rows)
        if best is None or crossing < best[0] or (
                crossing == best[0] and abs(x + strip / 2 - centre) < abs(best[1] + strip / 2 - centre)):
            best = (crossing, x)
        x += 1
    if best is None:
        return None
    crossing, x = best
    left = [row for row in rows if not any(a < x + strip and b > x for a, b in row)
            and any(b <= x for a, b in row)]
    right = [row for row in rows if not any(a < x + strip and b > x for a, b in row)
             and any(a >= x + strip for a, b in row)]
    if len(left) < 4 or len(right) < 4 or crossing > min(len(left), len(right)) * .5:
        return None
    # Both columns must actually fill their measure: a list of short labels
    # beside values (a table, a contents page) is not running column text.
    left_x0 = statistics.median(min(a for a, b in row if b <= x) for row in left)
    left_x1 = statistics.median(max(b for a, b in row if b <= x) for row in left)
    right_x0 = statistics.median(min(a for a, b in row if a >= x + strip) for row in right)
    right_x1 = statistics.median(max(b for a, b in row if a >= x + strip) for row in right)
    if left_x1 < x - (x - left_x0) * .3 or right_x0 > x + strip + (right_x1 - x - strip) * .3:
        return None
    # Inside a column only word spaces separate glyphs. Table rows also put
    # wide gaps between their cells on each side of the strip: right-aligned
    # numbers end flush against it and resume right after it, so they fill
    # both "measures" although the page has a single text frame.
    sides = {id(row): row for row in left + right}
    if sum(_cell_gaps(row, x, strip, body_size) for row in sides.values()) * 2 > len(sides):
        return None
    return x, x + strip


def _cell_gaps(row: list[tuple[float, float]], x: float, strip: float, body_size: float) -> bool:
    """Whether a line has a gap of two ems or more beside a column strip."""
    for part in ([g for g in row if g[1] <= x], [g for g in row if g[0] >= x + strip]):
        part.sort()
        reach = None
        for a, b in part:
            if reach is not None and a - reach >= body_size * 2:
                return True
            reach = b if reach is None else max(reach, b)
    return False


def _margin_marks(lines: list[dict], width: float) -> set[int]:
    """Revision asterisks set apart in the right margin of a shooting script.

    The mark shares the changed line's baseline, far right of its text; read
    as part of the line it lands mid-sentence once wrapped lines are joined.
    Returns the ids of the mark glyphs (and of spaces around them).
    """
    marks: set[int] = set()
    for line in lines:
        visible = sorted((c for c in line["chars"] if c["text"].strip()), key=lambda c: c["x0"])
        tail = len(visible)
        while tail and visible[tail - 1]["text"] == "*":
            tail -= 1
        if tail == len(visible) or len(visible) - tail > 2 or visible[tail]["x0"] < width * .8:
            continue
        if tail and visible[tail]["x0"] - visible[tail - 1]["x1"] < line["size"] * 3:
            continue
        reach = visible[tail - 1]["x1"] if tail else float("-inf")
        marks.update(id(c) for c in visible[tail:])
        marks.update(id(c) for c in line["chars"] if c["x0"] >= reach - .1 and not c["text"].strip())
    return marks


def _side_by_side(lines: list[dict]) -> list[dict]:
    """Read two texts printed side by side on a single-column page whole.

    A screenplay's dual dialogue sets two speeches next to each other under
    their character cues; read across, the rows interleave both speeches.
    A run of consecutive lines that opens with two upper-case cues and whose
    rows hold running text on both sides of one shared clear strip is read
    as the left text, then the right one. A table (figures, short labels
    beside their values) does not fill both sides with words.
    """
    def parts(line):
        """Visible glyph runs of a line, split at gaps of two ems or more."""
        runs: list[list[dict]] = []
        for char in sorted((c for c in line["chars"] if c["text"].strip()), key=lambda c: c["x0"]):
            if runs and char["x0"] - max(c["x1"] for c in runs[-1]) < line["size"] * 2:
                runs[-1].append(char)
            else:
                runs.append([char])
        return runs

    def words(line, chars):
        return len(_line_text({**line, "chars": chars}).split())

    result: list[dict] = []
    n = 0
    while n < len(lines):
        first = parts(lines[n])
        texts = [_line_text({**lines[n], "chars": run}) for run in first]
        if not (len(first) == 2 and all(re.fullmatch(r"[A-Z][A-Z0-9 .'’()\-]{0,40}", t) for t in texts)):
            result.append(lines[n])
            n += 1
            continue
        strip = [max(c["x1"] for c in first[0]), min(c["x0"] for c in first[1])]
        rows, end = [first], n + 1
        while end < len(lines):
            line, previous = lines[end], lines[end - 1]
            if not 0 < line["baseline"] - previous["baseline"] <= line["size"] * 1.6:
                break
            runs = parts(line)
            if len(runs) == 2:
                low, high = max(strip[0], max(c["x1"] for c in runs[0])), min(strip[1], min(c["x0"] for c in runs[1]))
                if high - low < line["size"]:
                    break
                strip = [low, high]
            elif not (len(runs) == 1 and len(rows) >= 3
                      and (max(c["x1"] for c in runs[0]) <= strip[0] or min(c["x0"] for c in runs[0]) >= strip[1])):
                break
            rows.append(runs)
            end += 1
        sides = [[(line, [c for run in runs for c in run if (c["x0"] < strip[0]) == (side == 0)])
                  for line, runs in zip(lines[n + 1:end], rows[1:])] for side in (0, 1)]
        filled = [[(line, chars) for line, chars in side if chars] for side in sides]
        if not (len(rows) >= 3 and all(len(side) >= 2 and sum(words(*row) for row in side) >= 3 * len(side)
                                       for side in filled)):
            result.append(lines[n])
            n += 1
            continue
        middle = sum(strip) / 2
        for side in (0, 1):
            opening = True
            for line in lines[n:end]:
                chars = [c for c in line["chars"] if ((c["x0"] + c["x1"]) / 2 < middle) == (side == 0)
                         and not (c["x1"] > strip[0] and c["x0"] < strip[1] and not c["text"].strip())]
                if any(c["text"].strip() for c in chars):
                    # The right-hand text starts a block of its own.
                    result.append({**_sub_line(line, chars), "restart": bool(side and opening)})
                    opening = False
        n = end
    return result


def _column_gutters(lines: list[dict], width: float, body_size: float) -> list[tuple[float, float]]:
    """Gutters between the columns of a page, left to right (none: one column).

    The central gutter of a two-column page is found first; a pocket
    dictionary or a newspaper sets three columns, so each side of it is
    searched once more for a gutter of its own. Without a central gutter,
    two clear strips that divide the text into three equal columns are
    each tested as the gutter of their own two columns.
    """
    gutter = _column_gutter(lines, width, body_size)
    if gutter is None:
        # Seen from one gutter of three equal columns, the other gutter
        # looks like the gap between table cells: test each gutter on its
        # own pair of columns.
        rows = [[(c["x0"], c["x1"]) for c in line["chars"] if c["text"].strip()] for line in lines]
        rows = [row for row in rows if row]
        if len(rows) < 8:
            return []
        lo, hi = min(a for row in rows for a, _ in row), max(b for row in rows for _, b in row)
        clear: list[list[float]] = []
        x = lo + (hi - lo) * .15
        while x < lo + (hi - lo) * .85:
            if sum(any(a < x + 1 and b > x for a, b in row) for row in rows) <= len(rows) * .05:
                if clear and clear[-1][1] >= x - 1:
                    clear[-1][1] = x + 1
                else:
                    clear.append([x, x + 1])
            x += 1
        if len(clear) != 2:
            return []
        parts = [clear[0][0] - lo, clear[1][0] - clear[0][1], hi - clear[1][1]]
        if min(parts) < max(parts) * .75:
            return []
        pair = [_column_gutter(lines, width, body_size, (0.0, clear[1][0])),
                _column_gutter(lines, width, body_size, (clear[0][1], width))]
        if None in pair or pair[0][1] > pair[1][0]:
            return []
        return sorted(pair)
    gutters = [gutter]
    for span in ((0.0, gutter[0]), (gutter[1], width)):
        inner = _column_gutter(lines, width, body_size, span)
        if inner is not None:
            gutters.append(inner)
    return sorted(gutters)


_ALPHABETIC_WORD = re.compile(r"[A-Za-z\u00c0-\u024f\u0370-\u03ff\u0400-\u04ff]+")


def _parallel_columns(lines: list[dict]) -> bool:
    """Whether the two columns of a page hold one text in two languages.

    A parallel (facing-language) edition sets the original in one column and
    its translation in the other. Two columns of one language share their
    common words (articles, prepositions, pronouns): most running words of
    one column also occur in the other. Two languages share little beyond
    names. Both columns must hold running prose in an alphabetic script:
    sentences, whose commonest words recur, unlike the terms of an index.
    """
    sides: tuple[list[str], list[str]] = ([], [])
    stops = [0, 0]
    for line in lines:
        if line.get("column") in (0, 1):
            text = _line_text(line)
            sides[line["column"]].extend(w.casefold() for w in _ALPHABETIC_WORD.findall(text))
            stops[line["column"]] += len(re.findall(r"[.!?…](?=[\s”“\"'’»«)]|$)", text))
    if min(len(side) for side in sides) < 60:
        return False
    for side, other, ends in ((*sides, stops[0]), (*sides[::-1], stops[1])):
        vocabulary = set(other)
        common = sum(count for _, count in Counter(side).most_common(5))
        if (sum(word in vocabulary for word in side) > len(side) * .25 or common < len(side) * .1
                or ends < len(side) / 40):
            return False
    return True


def _asides(lines: list[dict], body_size: float) -> bool:
    """Mark text set beside the body in another size (pull quote, margin note).

    A sidebar, pull quote or margin note shares the height of some body
    lines but not their baselines: read row by row the two texts interleave,
    and paragraphs of body text are cut where the box lines fall between.
    A band of consecutive lines that all lie on one side or the other of a
    clear vertical strip, both sides holding running text and one side set
    at least 10% larger or smaller than the other, is such a box. Its lines
    get ``aside`` (the band) and are read on their own; the body lines
    beside it get ``measure``, the edges of their narrowed text frame.
    """
    def extent(line):
        visible = [c for c in line["chars"] if c["text"].strip()]
        return (min(c["x0"] for c in visible), max(c["x1"] for c in visible)) if visible else None

    def size_of(side):
        return Counter(round(float(c["size"]), 1) for line in side for c in line["chars"]
                       if c["text"].strip()).most_common(1)[0][0]

    def running(side):
        words = sum(len(_line_text(line).split()) for line in side)
        return words >= 5 and words >= len(side) * 2.5

    order = sorted((line for line in lines if extent(line)), key=lambda line: line["top"])
    spans = [extent(line) for line in order]
    taken: set[int] = set()
    bands = 0
    for i, a in enumerate(order):
        for j in range(i + 1, len(order)):
            b = order[j]
            if b["top"] > a["bottom"] + max(a["size"], b["size"]):
                break
            (l0, l1), (r0, r1) = sorted((spans[i], spans[j]))
            if r0 - l1 < body_size * .5 or i in taken or j in taken:
                continue
            middle = (l1 + r0) / 2

            def apart(k):
                return spans[k][1] <= middle or spans[k][0] >= middle

            if not all(apart(k) for k in range(i, j + 1)):
                continue
            start, end = i, j
            while start > 0 and apart(start - 1):
                start -= 1
            while end + 1 < len(order) and apart(end + 1):
                end += 1
            band = range(start, end + 1)
            left = [order[k] for k in band if spans[k][1] <= middle]
            right = [order[k] for k in band if spans[k][0] >= middle]
            sizes = size_of(left), size_of(right)
            # The body is the side set in the page's text size.
            body, aside = (left, right) if abs(sizes[0] - body_size) <= abs(sizes[1] - body_size) else (right, left)
            ratio = size_of(aside) / size_of(body)
            if (len(body) < 2 or .9 < ratio < 1 / .9 or not running(body) or not running(aside)
                    or max(extent(line)[1] for line in left) >= min(extent(line)[0] for line in right)):
                continue
            taken.update(band)
            for line in aside:
                # A heading set beside the box in the margin is no part of it.
                if abs(line["size"] - size_of(aside)) <= abs(line["size"] - size_of(body)):
                    line["aside"] = bands + 1
            edges = [extent(line) for line in body]
            for line in body:
                line["measure"] = (min(x0 for x0, _ in edges), max(x1 for _, x1 in edges))
            bands += 1
    return bool(bands)


def _column_lines(chars: list[dict], width: float,
                  body_size: float) -> tuple[list[dict], list[tuple[float, float]]]:
    """Build lines in reading order, column by column on multi-column pages.

    Full-width lines (title, abstract, spanning captions) divide the page into
    bands; within each band the columns are read from left to right.
    """
    lines = _lines(chars)
    marks = _margin_marks(lines, width)
    if marks:
        chars = [char for char in chars if id(char) not in marks]
        lines = _lines(chars)
    gutters = _column_gutters(lines, width, body_size)
    if not gutters:
        if any(line.get("far") for line in lines):
            near = _lines(chars, near=True)
            if _asides(near, body_size):
                lines = near
        else:
            _asides(lines, body_size)
        return _side_by_side(lines), []
    middles = [(a + b) / 2 for a, b in gutters]
    spanning: list[dict] = []
    columns: list[list[dict]] = [[] for _ in range(len(gutters) + 1)]
    for line in lines:
        # A box set across two of three columns shares its baselines with
        # the third column's prose: a clear strip over a gutter divides them.
        glyphs = sorted((c for c in line["chars"] if c["text"].strip()), key=lambda c: c["x0"])
        cuts = [b["x0"] for a, b in zip(glyphs, glyphs[1:]) if any(
            a["x1"] <= g0 and b["x0"] >= g1 and b["x0"] - a["x1"] >= line["size"] for g0, g1 in gutters)]
        for start, end in zip([float("-inf"), *cuts], [*cuts, float("inf")]):
            part = [c for c in line["chars"] if start <= c["x0"] < end] if cuts else line["chars"]
            if any(c["text"].strip() and c["x0"] < b and c["x1"] > a for c in part for a, b in gutters):
                spanning.extend(part)
                continue
            for char in part:
                columns[sum((char["x0"] + char["x1"]) / 2 >= m for m in middles)].append(char)
    ordered = []
    for column, group in ((None, spanning), *enumerate(columns)):
        for line in _lines(group):
            line["column"] = column
            ordered.append(line)
    for line in ordered:
        glyphs = [c for c in line["chars"] if c["text"].strip()]
        if line["column"] is None and glyphs and not all(any(c["x0"] < b and c["x1"] > a for c in glyphs)
                                                         for a, b in gutters):
            # Set across some of the columns only (a worksheet box over two
            # of three) it divides no band of the column beside it: it is
            # read in the first column it covers, or at the foot of the last
            # one when no text of the first goes on below it.
            first, last = (sum((c["x0"] + c["x1"]) / 2 >= m for m in middles)
                           for c in (min(glyphs, key=lambda c: c["x0"]), max(glyphs, key=lambda c: c["x1"])))
            below = any(other["column"] == first and other["top"] > line["top"]
                        and sum(c["text"].isalnum() for c in other["chars"]) > 3 for other in ordered)
            line["column"] = first if below else last
    tops = sorted(line["top"] for line in ordered if line["column"] is None)

    def order(line):
        if line["column"] is None:
            return (tops.index(line["top"]), 2, line["top"], line["x0"])
        band = sum(top < line["top"] for top in tops)
        return (band, line["column"], line["top"], line["x0"])

    return sorted(ordered, key=order), gutters


_MIRRORED = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{", "<": ">", ">": "<",
             "\u00ab": "\u00bb", "\u00bb": "\u00ab", "\u2039": "\u203a", "\u203a": "\u2039"}


def _bidi_kind(text: str) -> str:
    """R (Hebrew/Arabic letter), L (other letter), D (digit) or N (neutral)."""
    for c in text:
        kind = unicodedata.bidirectional(c)
        if kind in ("R", "AL"):
            return "R"
        if kind == "L":
            return "L"
        if kind in ("EN", "AN"):
            return "D"
    return "N"


def _marks_of(char: dict) -> str:
    """Combining marks drawn by a glyph that has no letter of its own."""
    text = char["text"]
    marks = "".join(c for c in text if unicodedata.category(c) in ("Mn", "Me"))
    if marks == text or (marks and char["x1"] - char["x0"] < .01):
        return marks
    return ""


def reading_order(chars: list[dict], size: float, tracking: float = 0.0, *,
                  ltr_base: bool = False) -> list[dict]:
    """Put one printed line of Hebrew/Arabic glyphs back into reading order.

    PDF glyphs of right-to-left script are stored as displayed, left to
    right (Word, LibreOffice and Typst all export them this way), so sorted
    glyphs read Hebrew backwards. This inverts the Unicode bidi display rule
    for the line: right-to-left runs (with any numbers, spaces and brackets
    inside them) are reversed; numbers keep their own digit order and
    brackets are mirrored back. A line with more Hebrew/Arabic than other
    letters is a right-to-left line whose embedded Latin runs keep their
    order. Brackets from /ActualText are already logical and stay as they
    are. Word gaps become explicit spaces first, because neighbours in
    reading order are no longer neighbours on the page. Lines without
    right-to-left letters are returned unchanged (the same list).
    With ltr_base the paragraph direction is known to be left to right
    (a Czech book quoting Hebrew), so only the right-to-left runs reverse.
    """
    kinds = [_bidi_kind(c["text"]) for c in chars]
    if "R" not in kinds:
        return chars
    # A separately drawn vowel point or accent belongs to the letter it sits
    # on, not to its own place in the reversed run. A zero-advance glyph is
    # such a mark even when its ToUnicode entry repeats the letter as well
    # (Typst maps a point glyph to the whole cluster it first appeared in).
    marks = [_marks_of(c) for c in chars]
    bases = [dict(c) for c, mark in zip(chars, marks) if not mark]
    for char, mark in zip(chars, marks):
        if mark and bases:
            center = (char["x0"] + char["x1"]) / 2
            base = min(bases, key=lambda b: (not b["x0"] <= center <= b["x1"],
                                             abs((b["x0"] + b["x1"]) / 2 - center)))
            new = "".join(c for c in mark if c not in base["text"])
            base["text"] = unicodedata.normalize("NFC", base["text"] + new)
        elif mark:
            bases.append(dict(char))
    spaced: list[dict] = []
    for char in bases:
        previous = spaced[-1] if spaced else None
        if (previous and not previous["text"].isspace() and not char["text"].isspace()
                and float(char["size"]) >= size * .85
                and char["x0"] - previous["x1"] > max(.7, size * .08) + tracking):
            spaced.append({"text": " ", "x0": previous["x1"], "x1": char["x0"], "top": previous["top"],
                           "bottom": previous["bottom"], "size": previous["size"]})
        spaced.append(char)
    kinds = [_bidi_kind(c["text"]) for c in spaced]
    # Digits with separators inside them ("2,450", "1.5") form one number.
    atoms: list[list[int]] = []
    for n, kind in enumerate(kinds):
        text = spaced[n]["text"]
        if (kind == "D" and atoms and kinds[atoms[-1][0]] == "D") or (
                kind == "N" and len(text) == 1 and atoms and kinds[atoms[-1][-1]] == "D"
                and unicodedata.bidirectional(text) in ("CS", "ES", "ET")
                and n + 1 < len(kinds) and kinds[n + 1] == "D"):
            atoms[-1].append(n)
        else:
            atoms.append([n])
    kind = [kinds[atom[0]] for atom in atoms]
    letters = Counter(kinds)
    if letters["R"] > letters["L"] and not ltr_base:
        # Right-to-left line: Latin words and numbers are left-to-right
        # islands; everything else reads from the right edge.
        segments, n = [], 0
        while n < len(atoms):
            if kind[n] in ("L", "D"):
                end = n
                for m in range(n + 1, len(atoms)):
                    if kind[m] == "R":
                        break
                    if kind[m] in ("L", "D"):
                        end = m
                segments.append((False, atoms[n:end + 1]))
                n = end + 1
            else:
                segments.append((True, [atoms[n]]))
                n += 1
        ordered = [(mirror, atom) for mirror, group in reversed(segments) for atom in group]
    else:
        def strong(n, step):
            n += step
            while 0 <= n < len(atoms) and kind[n] in ("N", "D"):
                n += step
            return kind[n] if 0 <= n < len(atoms) else None

        rtl = [k == "R" for k in kind]
        for n, k in enumerate(kind):
            if k != "D":
                continue
            left, right = strong(n, -1), strong(n, 1)
            arabic = any(unicodedata.bidirectional(spaced[i]["text"][:1]) == "AN" for i in atoms[n])
            # A number between Hebrew/Arabic words belongs to that phrase.
            # Arabic-Indic digits beside one are displayed inside it too.
            rtl[n] = (left == "R" and right == "R") or (arabic and "R" in (left, right))
        ordered, n = [], 0
        while n < len(atoms):
            if not rtl[n]:
                ordered.append((False, atoms[n]))
                n += 1
                continue
            end = n
            for m in range(n + 1, len(atoms)):
                if kind[m] == "L" or (kind[m] == "D" and not rtl[m]):
                    break
                if rtl[m]:
                    end = m
            start = n
            # Brackets around a phrase belong to it ("(1902)" after Arabic).
            while True:
                inside = "".join(spaced[atoms[i][0]]["text"] for i in range(start, end + 1))
                before = spaced[atoms[start - 1][0]]["text"] if start and kind[start - 1] == "N" else ""
                after = spaced[atoms[end + 1][0]]["text"] if end + 1 < len(atoms) and kind[end + 1] == "N" else ""
                if before in _MIRRORED and inside.count(_MIRRORED[before]) > inside.count(before):
                    start -= 1
                    ordered.pop()
                elif after in _MIRRORED and inside.count(_MIRRORED[after]) > inside.count(after):
                    end += 1
                else:
                    break
            ordered.extend((True, atom) for atom in reversed(atoms[start:end + 1]))
            n = end + 1
    result = []
    for mirror, atom in ordered:
        for i in atom:
            char = spaced[i]
            if mirror and char["text"] in _MIRRORED and not char.get("actual_text"):
                char = {**char, "text": _MIRRORED[char["text"]]}
            result.append(char)
    return result


def _cluster_end(chars: list[dict], i: int, previous: dict) -> float:
    """Right edge of the letter before chars[i], with its combining marks.

    A zero-advance mark (Thai ั, a Latin combining accent) sits inside its base;
    the next letter follows the base, not the mark.
    """
    end = previous["x1"]
    k = i - 1
    if previous is chars[k]:
        while k > 0 and _combining_only(chars[k]["text"]):
            k -= 1
            end = max(end, chars[k]["x1"])
    return end


def _combining_only(text: str) -> bool:
    return bool(text) and all(unicodedata.category(c) in ("Mn", "Me") for c in text)


def _line_text(line: dict, labels: dict[str, str] | None = None, refs=False) -> str:
    parts: list[str] = []
    chars = line["chars"]
    tracking = _tracking(line)
    previous = None
    i = 0
    while i < len(chars):
        char = chars[i]
        # A raised, smaller run may contain multiple digits (10, 11, ...).
        raised = (bool(char.get("note_id")) or char.get("note_label") in (labels or {}) or (char["size"] < line["size"] * .85
                  and char["bottom"] < line["baseline"] - line["size"] * .12)
                  )
        # Some publishers separate adjacent linked notes with a superscript
        # comma. Retain literal baseline punctuation in the surrounding prose.
        if (raised and char["text"] == "," and previous and previous.get("note_id")
                and i + 1 < len(chars) and chars[i + 1].get("note_id")):
            i += 1
            continue
        lowered = not raised and _lowered(char, line)
        if ((raised and not char.get("note_id") and char.get("note_label") not in (labels or {})) or lowered) \
                and not char["text"].isspace():
            # Exponents and indices of inline maths (σ², x₁) are no note markers.
            j = _script_end(chars, i, line, lowered)
            script = "".join(c["text"] for c in chars[i:j]).strip()
            if _math_script(chars, i, j, line, lowered):
                parts.append(_script_text(script, lowered))
                previous = chars[j - 1]
                i = j
                continue
        if raised and (labels or char.get("note_id") or refs):
            j = i + 1
            while j < len(chars) and chars[j]["x0"] - chars[j - 1]["x1"] < line["size"] * .5:
                other = chars[j]
                # Linked, adjacent superscripts can be two independent notes,
                # including restarted numbering with two identical labels.
                if char.get("note_id") or other.get("note_id"):
                    if char.get("note_id") != other.get("note_id"):
                        break
                elif char.get("note_label") or other.get("note_label"):
                    if char.get("note_label") != other.get("note_label"):
                        break
                elif not (other["size"] < line["size"] * .85
                          and other["bottom"] < line["baseline"] - line["size"] * .12):
                    break
                j += 1
            label = "".join(c["text"] for c in chars[i:j])
            ident = char.get("note_id") or (labels or {}).get(label)
            if ident:
                parts.append(f"[[FN:{ident}]]")
                previous = chars[j - 1]
                i = j
                continue
            if (refs and previous and not previous["text"].isspace() and REF_TOKEN.fullmatch(f"[[REF:{label}]]")
                    # Set smaller than the word it follows (not merely above a
                    # bullet or icon glyph's baseline); a raised numerator
                    # ("48¹/2 cents") is a fraction.
                    and char["size"] < previous["size"] * .85
                    and not (j < len(chars) and chars[j]["text"] in "/\u2044")):
                # Raised after a word with no note on this page: an endnote
                # reference, or a dangling one printed back as it was.
                if (not line.get("logical")
                        and char["x0"] - previous["x1"] > max(.7, line["size"] * .08) + tracking):
                    parts.append(" ")
                parts.append(f"[[REF:{label}]]")
                previous = chars[j - 1]
                i = j
                continue
        if (previous and not line.get("logical") and not previous["text"].isspace()
                and not char["text"].isspace()
                and char["x0"] - _cluster_end(chars, i, previous) > max(.7, line["size"] * .08) + tracking):
            parts.append(" ")
        parts.append(char["text"])
        previous = char
        i += 1
    text = plain_text("".join(parts).strip())
    if labels:
        for label, ident in labels.items():
            text = text.replace(f"[{label}]", f"[[FN:{ident}]]")
    return text


_SUPER = dict(zip("0123456789+-\u2212=()", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079"
                                             "\u207a\u207b\u207b\u207c\u207d\u207e"))
_SUB = dict(zip("0123456789+-\u2212=()ni", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089"
                                          "\u208a\u208b\u208b\u208c\u208d\u208e\u2099\u1d62"))
# What may follow a bracketed base raised to a power: (E[X])² = …, |X|³].
_AFTER_POWER = frozenset("=+-\u2212<>\u2264\u2265\u2248\u2260\u00d7\u00b7/)]}|")


def _raised(char: dict, line: dict) -> bool:
    return char["size"] < line["size"] * .85 and char["bottom"] < line["baseline"] - line["size"] * .12


def _lowered(char: dict, line: dict) -> bool:
    return char["size"] < line["size"] * .85 and char["bottom"] > line["baseline"] + line["size"] * .1


def _script_end(chars: list[dict], i: int, line: dict, lowered: bool) -> int:
    """End of the raised (or lowered) run of small glyphs starting at i."""
    shifted = _lowered if lowered else _raised
    j = i + 1
    while (j < len(chars) and chars[j]["x0"] - chars[j - 1]["x1"] < line["size"] * .5
           and (shifted(chars[j], line) or (chars[j]["text"].isspace() and j + 1 < len(chars)
                                             and shifted(chars[j + 1], line)))):
        j += 1
    return j


def _math_script(chars: list[dict], i: int, j: int, line: dict, lowered: bool) -> bool:
    """A raised or lowered run belongs to a formula: x², σ², E[X²], (E[X])², X₁.

    Note markers follow words or punctuation. A math exponent follows a lone
    (italic or Greek) letter, an index, or a closing bracket followed by an
    operator; a negative exponent starts with a minus. Indices are rewritten
    only when Unicode has subscript forms for them.
    """
    if not i or chars[i - 1]["text"].isspace() or chars[i]["x0"] - chars[i - 1]["x1"] > line["size"] * .3:
        return False
    script = "".join(c["text"] for c in chars[i:j]).strip()
    base = chars[i - 1]
    if lowered and not (script and all(c in _SUB for c in script)):
        return False
    if base["size"] < line["size"] * .85:
        # σᵢ², σ²ᵢ: an exponent right after an index, or the other way round
        return _raised(base, line) if lowered else _lowered(base, line)
    if lowered:
        return True
    after = next((c["text"] for c in chars[j:] if not c["text"].isspace()), "")
    letter = base["text"]
    if script[:1] in ("-", "\u2212") and (letter.isalnum() or letter in ")]"):
        return True
    if len(letter) == 1 and letter.isalpha():
        if i >= 2 and chars[i - 2]["text"].isalpha() and base["x0"] - chars[i - 2]["x1"] < line["size"] * .3:
            return False  # the end of a word: "integral¹"
        return (unicodedata.name(letter, "").startswith(("GREEK", "MATHEMATICAL")) or after[:1] in _AFTER_POWER
                or bool(re.search(r"Italic|Oblique|Math|-It$", str(base.get("fontname", "")))))
    return letter in ")]|" and after[:1] in _AFTER_POWER


def _script_text(script: str, lowered: bool) -> str:
    """σ² and X₁ in Unicode forms; other exponents in linear notation, e^(−z2/2)."""
    table = _SUB if lowered else _SUPER
    if all(c in table for c in script):
        return "".join(table[c] for c in script)
    return "^" + script if len(script) == 1 else f"^({script})"


# Typographic ligature glyphs (ff fi fl ffi ffl ſt st) are presentation forms;
# prose for translation, glossary and narration needs the plain letters.
_LIGATURES = str.maketrans({"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
                            "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st"})
_WRAP_HYPHENS = ("-", "\u2010")  # ASCII and U+2010 HYPHEN (Quartz/Pages ToUnicode)
_CJK_HANGING = "\u3001\u3002\uff0c\uff0e"
_CJK_OPENING = "\u2018\u201c\u3008\u300a\u300c\u300e\u3010\u3014\u3016\u3018\u301a\u301d\uff08\uff3b\uff5b"
# Chinese and Japanese characters (with their punctuation) are written without
# spaces; two of them carry about as much as one English word.
_CJK_UNIT = re.compile(r"[\u3001-\u303f\u3040-\u30ff\u3100-\u312f\u31a0-\u31ff\u3400-\u4dbf\u4e00-\u9fff"
                       r"\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef]")
WORD_UNIT = re.compile(_CJK_UNIT.pattern + r"|[^\s" + _CJK_UNIT.pattern[1:-1] + r"]+")


def word_count(text: str) -> int:
    """Whitespace words, with Chinese and Japanese characters at half a word each."""
    cjk = len(_CJK_UNIT.findall(text))
    if not cjk:
        return len(text.split())
    return len(_CJK_UNIT.sub(" ", text).split()) + math.ceil(cjk / 2)


def plain_text(text: str) -> str:
    """Expand ligatures; a soft hyphen inside a printed line was a visible hyphen."""
    return re.sub("\u00ad(?!\\s*$)", "-", text.translate(_LIGATURES))


def join_wrapped(text: str, line: str, *, typst_text=False) -> str:
    """Append the next printed line (or page) of one paragraph.

    A word broken at a line end is rejoined without its hyphen. A compound
    broken at its own hyphen before a capital ("pre-|Victorian") keeps the
    hyphen and gets no space.
    """
    if not text:
        return line
    if not typst_text and text[-1:] in ("\u00ad", *_WRAP_HYPHENS) and text[-2:-1].isalpha() and line[:1].isupper():
        return text[:-1] + ("-" if text.endswith("\u00ad") else text[-1]) + line
    # Fraktur double hyphens (U+2E17) rejoin words too; before a capital
    # they stay a visible compound hyphen.
    if text.endswith("\u00ad") or (not typst_text and text.endswith((*_WRAP_HYPHENS, "\u2e17"))
                                    and line[:1].islower()):
        return text[:-1] + line
    # Chinese and Japanese wrap between characters, also next to a curly
    # quote or a Latin word run into them ("。" + "“外", "GPS" + "の電波");
    # a Japanese title inside English prose keeps its spaces.
    before, after = text[-64:].split()[-1:], line[:64].split()[:1]
    if before and after and _CJK.search(before[0]) and _CJK.search(after[0]):
        return text + line
    return text + " " + line


_TOKEN_MARK = re.compile(r"://|[/\\?&=_@#%~]")
_TOKEN_TAIL = ",;!)]}»\"”’'"
_HEX = re.compile(r"(?=[0-9a-f]*\d)[0-9a-f]+|(?=[0-9A-F]*\d)[0-9A-F]+")


def _token_piece(word: str) -> bool:
    """A piece of a URL, path, address, digest or other run that is no word."""
    return bool(re.fullmatch(r"[\x21-\x7e]+", word)) and bool(
        _TOKEN_MARK.search(word) or len(word) >= 25
        or len(word) >= 6 and re.fullmatch(r"[A-Za-z0-9.]+", word)
        and re.search(r"\d", word) and re.search(r"[A-Za-z]", word))


def token_break(text: str, line: str, *, whole_line=False) -> bool:
    """A full-measure line that stopped inside a token with no space in it.

    Word and other layout engines wrap a URL, digest or path that does not
    fit by characters, without a hyphen. Rejoined with a space, the link or
    checksum is broken. Called only when the line before reached the measure:
    the break is inside a token when both sides look like token pieces, or
    the line before was nothing but one unbroken run.
    """
    before, after = text[-200:].split()[-1:], line[:200].split()[:1]
    if not before or not after or text[-1:].isspace() or before[0][-1] in _TOKEN_TAIL:
        return False
    if whole_line and len(before[0]) >= 20 and re.fullmatch(r"[\x21-\x7e]+", before[0]) \
            and re.match(r"[\x21-\x7e]", after[0]):
        return True
    word, rest = before[0], after[0].rstrip(_TOKEN_TAIL + ".:?")
    scheme = re.compile(r"(?:https?://|www\.)\S")
    if scheme.match(word + rest) and not scheme.match(rest) and not re.search(r"[^\w:/]", word):
        return True  # "htt" + "ps://…", "https" + "://…"
    if re.match(r"[:?&=\\][^\s.,;:!?]", rest) and word[-1:].isalnum() and _token_piece(rest):
        return True  # "C" + ":\\Users\\…", "record.aspx" + "?session=…"
    if _HEX.fullmatch(word) and len(rest) >= 16 and _HEX.fullmatch(rest) and re.search(r"[a-fA-F]", rest):
        return True  # a digest wrapped after its first characters
    return _token_piece(word) and _token_piece(rest)


def ends_wrapped(text: str) -> bool:
    """The text stops at a hyphen or soft hyphen right after a letter."""
    return text.endswith("\u00ad") or (text[-1:] in (*_WRAP_HYPHENS, "\u2e17") and text[-2:-1].isalpha())


def _join_lines(lines: list[str], *, typst_text=False) -> str:
    text = ""
    for line in lines:
        text = join_wrapped(text, line, typst_text=typst_text)
    return text


def _raised_runs(line: dict) -> list[tuple[int, str]]:
    """Read actual smaller, raised glyph runs, never ordinary words starting a/i."""
    runs = []
    chars = line["chars"]

    def raised(char):
        return (char["size"] < line["size"] * .85
                and char["bottom"] < line["baseline"] - line["size"] * .12)

    index = 0
    while index < len(chars):
        if not raised(chars[index]) or chars[index]["text"].isspace():
            index += 1
            continue
        end = index + 1
        while (end < len(chars) and raised(chars[end]) and not chars[end]["text"].isspace()
               and chars[end]["x0"] - chars[end - 1]["x1"] < line["size"] * .5):
            end += 1
        runs.append((index, "".join(char["text"] for char in chars[index:end])))
        index = end
    return runs


def _plain_mark(label: str) -> str:
    """A symbol note label printed on the baseline right after the word it marks ("income*")."""
    return r"(?<=[^\s*†‡§‖¶])" + re.escape(label) + r"(?![*†‡§‖¶])"


def _glued_mark(before: dict, mark: dict) -> bool:
    """A raised glyph set smaller right after the glyph it marks (a note reference)."""
    return (not before["text"].isspace() and mark["size"] < before["size"] * .85
            and mark["x0"] - before["x1"] < before["size"] * .25)


def _original_note_start(line: dict, definition: dict | None, raised_labels: set[str]) -> tuple[str, str] | None:
    text = _line_text(line)
    label = definition.get("footnote_label") if definition else None
    if label and text.startswith(label):
        body = re.sub(r"^[.)]?\s*", "", text[len(label):])
        return (label, body) if body.strip() else None
    legacy = _NOTE_START.match(text)
    if legacy:
        return legacy[1], legacy[2]
    # Alphabetic/Roman labels without reciprocal links need a raised marker both
    # in the body and at the beginning of this small note-region line.
    for start, label in _raised_runs(line):
        if start == 0 and label in raised_labels and re.fullmatch(r"[A-Za-z]{1,8}", label) and text.startswith(label):
            body = re.sub(r"^[.)]?\s*", "", text[len(label):])
            return (label, body) if body.strip() else None
    return None


def _continues_sentence_above(lines: list[dict], n: int, note_lines: set[int], separator: float) -> bool:
    """The line carries on a sentence of small type that the line above left open.

    A wrapped bibliography or caption line can start with a number ("48
    (1941), 436-452." under "... Fizikai Lapok"). A note starts its own
    sentence: after the separator rule, the body text or an earlier note,
    never mid-sentence in the same block of small type.
    """
    line = lines[n]
    above = [(m, other) for m, other in enumerate(lines[:n])
             if other.get("column") == line.get("column") and other["chars"]
             and 0 < line["baseline"] - other["baseline"] <= line["size"] * 1.6
             and other["x0"] < line["x1"] and other["x1"] > line["x0"]]
    if not above:
        return False
    m, previous = max(above, key=lambda item: item[1]["baseline"])
    if m in note_lines or abs(previous["size"] - line["size"]) > .5 or previous["bottom"] < separator < line["top"]:
        return False
    return not re.search(r"[.!?:;][\"')\]\u2019\u201d]*$", _line_text(previous).rstrip())


_UNDECODABLE = re.compile(r"\(cid:\d+\)|[\x00-\x08\x0b\x0c\x0e-\x1f\ufffd]")


def undecodable_share(chars: list[dict]) -> float:
    """Fraction of visible glyphs whose text layer maps to no character.

    Type3 or subset fonts with opaque glyph names and no ToUnicode map yield
    "(cid:N)" or control characters although the page renders perfectly.
    """
    visible = [(c["text"], text) for c, text in zip(chars, decoded_texts(chars)) if c.get("text", "").strip()]
    return (sum(bool(_UNDECODABLE.search(raw)) or unmapped(text) for raw, text in visible) / len(visible)
            if visible else 0.0)


def repair_type3_sizes(chars: list[dict]) -> list[dict]:
    """Give glyphs whose reported size is not their em a size from their widths.

    pdfminer measures a Type3 glyph by the Tf size alone. Bitmap fonts from
    dvips/Ghostscript use `Tf 1` with a FontMatrix in device pixels, so 10 pt
    type is reported as 0.24 pt while every glyph advances tens of "ems".
    Font sizes of runs follow from advances of the same glyphs elsewhere on
    the page; the absolute em from the usual average advance of text.
    """
    def bogus(char):
        return char.get("text", "").strip() and char["x1"] - char["x0"] > 3 * max(float(char["size"]), .01)

    if not any(bogus(c) for c in chars):
        return chars
    widths: dict[str, Counter] = {}
    for char in chars:
        if bogus(char):
            widths.setdefault(char["text"], Counter())[round(char["x1"] - char["x0"], 2)] += 1
    reference = {text: counts.most_common(1)[0][0] for text, counts in widths.items()}
    runs: list[list[int]] = []
    for n, char in enumerate(chars):
        if not bogus(char):
            continue
        last = chars[runs[-1][-1]] if runs else None
        if (last is not None and runs[-1][-1] == n - 1 and abs(last["bottom"] - char["bottom"]) < .5
                and tuple(last.get("matrix") or ())[:4] == tuple(char.get("matrix") or ())[:4]):
            runs[-1].append(n)
        else:
            runs.append([n])
    scales = {}
    for run in runs:
        scale = statistics.median((chars[n]["x1"] - chars[n]["x0"]) / reference[chars[n]["text"]] for n in run)
        scales.update((n, scale) for n in run)
    body = [chars[n]["x1"] - chars[n]["x0"] for n, scale in scales.items() if abs(scale - 1) < .05]
    em = statistics.median(body or [chars[n]["x1"] - chars[n]["x0"] for n in scales]) / .48
    repaired = list(chars)
    for n, scale in scales.items():
        size = round(em * scale, 2)
        repaired[n] = {**chars[n], "size": size, "height": size, "top": chars[n]["bottom"] - size}
    return repaired


# A printed page number on its own: arabic, lowercase roman (front matter),
# "- 7 -", "7 / 120", Word's "Page 7 of 120" field or Chinese "第 7 页".
# Uppercase roman is left alone: a lone "IV" near the top of a page is
# usually a chapter number.
_FOLIO_RE = re.compile(
    r"(?:(?:page|p\.|strana|str\.|stránka|seite|página|pagina)\s*)?"
    r"(?:\d{1,4}|(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3}))"
    r"(?:\s*(?:/|of|z|ze|von|de|di)\s*\d{1,4})?"
    r"|[-–—]\s*(?:\d{1,4}|(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3}))\s*[-–—]"
    r"|第\s*\d{1,4}\s*[页頁]",
    re.IGNORECASE,
)


# Screenplay pagination. "(MORE)" under a speech and "(CONTINUED)" under a
# scene end a page; "CONTINUED:" (between scene numbers) and the speaker's
# "NAME (CONT'D)" open the next one, whose top margin may hold the page
# number as "12.".
_PAGE_END_FURNITURE = re.compile(r"\((?:MORE|CONTINUED)\)|CONTINUED")
_PAGE_TOP_FURNITURE = re.compile(r"(?:[A-Z]?\d{1,4}[A-Z]?\s+)?(?:\(CONTINUED\)|CONTINUED:?)(?:\s*\(\d{1,3}\))?"
                                 r"(?:\s+[A-Z]?\d{1,4}[A-Z]?)?")
_CONTINUED_CUE = re.compile(r"[A-Z][A-Z0-9 .'’-]*(?:\([A-Z0-9 .'’]+\)\s*)*\(CONT['’]?D\)")
_SCRIPT_FOLIO = re.compile(r"\d{1,4}\.")
_DECORATED_FOLIO = re.compile(r"[-–—]\s*\d{1,4}\s*[-–—]|第\s*\d{1,4}\s*[页頁]")


def is_folio(text: str) -> bool:
    """Whether a line holds nothing but a page number (page furniture)."""
    text = re.sub(r"\s+", " ", text.strip())
    if not text or not _FOLIO_RE.fullmatch(text):
        return False
    # Roman folios are lowercase; a bare word such as "Page" is no folio.
    return not re.search(r"(?<![A-Za-z])[IVXLC]+(?![A-Za-z])", text) and bool(re.search(r"\d|[ivxlc]", text))


_ROMAN_RE = re.compile(r"(?=[ivxlc])c{0,3}(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})")
# A lowercase roman folio at either end of a front-matter running head
# ("viii   PREFACE", "PREFACE   ix"), letterspaced or not ("x i i").
_ROMAN_END = re.compile(r"^[ivxlc](?: ?[ivxlc])*(?= \S)|(?<=\S )[ivxlc](?: ?[ivxlc])*$")


def folio_number(text: str) -> int | None:
    """The value of a bare arabic or lowercase roman folio ("12", "xiv", "x i v")."""
    text = text.strip()
    if re.fullmatch(r"\d{1,4}", text):
        return int(text)
    text = text.replace(" ", "")
    if not _ROMAN_RE.fullmatch(text):
        return None
    values = [{"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}[c] for c in text]
    return sum(-v if v < w else v for v, w in zip(values, values[1:] + [0]))


def head_folio(text: str) -> int | None:
    """The folio printed at either end of a running head ("12 TITLE", "PREFACE ix")."""
    text = re.sub(r"\s+", " ", text.strip())
    match = re.fullmatch(r"(\d{1,4}) (?=\S*[^\W\d])\S.*|\S.*?[^\W\d]\S* (\d{1,4})", text)
    if match:
        return int(match[1] or match[2])
    match = _ROMAN_END.search(text)
    rest = text[:match.start()] + text[match.end():] if match else ""
    return folio_number(match[0]) if match and re.search(r"[^\W\d]{2}", rest) else None


def margin_key(text: str) -> str:
    text = re.sub(r"\s+", " ", text.strip())
    text = _ROMAN_END.sub(lambda m: "#" if _ROMAN_RE.fullmatch(m[0].replace(" ", "")) else m[0], text)
    key = re.sub(r"\d+", "#", text).casefold()
    # Facing pages print the folio at alternating ends of the same header.
    return re.sub(r"^# (?=.*\D)|(?<=\D) #$", "", key)


def _margin_runs(line: dict) -> list[str]:
    """The whole margin line, then each run set apart by a wide gap.

    A running header that pairs the book title with the current chapter
    name on one baseline is recognised by its constant run; the rest of
    the line (the chapter name) is the same page furniture.
    """
    texts = [_line_text(line)]
    spans: list[list[float]] = []
    for char in sorted((c for c in line["chars"] if c.get("text", "").strip()), key=lambda c: c["x0"]):
        if spans and char["x0"] - spans[-1][1] <= max(float(char.get("size") or 0), 1.0):
            spans[-1][1] = max(spans[-1][1], char["x1"])
        else:
            spans.append([char["x0"], char["x1"]])
    if len(spans) > 1:
        for x0, x1 in spans:
            run = [c for c in line["chars"] if x0 <= (c["x0"] + c["x1"]) / 2 <= x1]
            texts.append(_line_text({**line, "chars": run}))
    return texts


def without_running_margins(chars: list[dict], height: float,
                            repeated: set[str]) -> list[dict]:
    if not repeated:
        return chars
    lines = _lines(chars)
    sizes = Counter(round(float(c["size"]), 1) for c in chars if c.get("text", "").strip())
    body_size = sizes.most_common(1)[0][0] if sizes else 0
    # PDFium's stream-order text keeps the gaps of letter-spaced small caps
    # ("C O N S T I T U T I O N"), while _line_text closes them up: compare
    # the keys without spaces so such a running head or footer still matches.
    compact = {key.replace(" ", "") for key in repeated}
    omitted = set()
    for line in lines:
        # The same bands as ingest._running_margins: PDFium places a line by
        # its middle, so a footer that rises a little above the band counts.
        middle = (line["top"] + line["bottom"]) / 2
        in_margin = middle < height * .085 or middle > height * .94
        # Repeated keys come from PDFium's stream-order text. A line drawn
        # glyph by glyph from right to left (an LTR line written backwards)
        # reads mirrored there but in visual order here: accept either.
        if in_margin and line["size"] <= body_size * 1.1 and any(
                margin_key(variant).replace(" ", "") in compact
                for text in _margin_runs(line) for variant in (text, text[::-1])):
            omitted.update(id(char) for char in line["chars"])
    return [char for char in chars if id(char) not in omitted]


def text_orientation(char: dict) -> int:
    """Counter-clockwise quarter turns of a glyph's writing direction.

    A sideways landscape table or appendix is often printed with a rotated
    text matrix instead of a page /Rotate entry. Skewed text stays 0.
    """
    matrix = char.get("matrix") or (1, 0)
    a, b = float(matrix[0]), float(matrix[1])
    if abs(b) <= abs(a) * .09:
        return 2 if a < 0 else 0
    if abs(a) <= abs(b) * .09:
        return 1 if b > 0 else 3
    return 0


def vertical_writing(char: dict) -> bool:
    """An upright glyph of a vertical (tategaki, Identity-V) CJK font.

    Such glyphs keep an upright text matrix, so text_orientation reads them
    as horizontal, but the font advances them down the page: pdfminer
    reports the negative vertical displacement as the glyph's advance.
    """
    return float(char.get("adv") or 0) < 0 and text_orientation(char) == 0


def _turned_form(char: dict) -> str | None:
    """The horizontal character of a vertical presentation form turned onto a line.

    Vertical fonts draw brackets and dashes as their vertical forms (U+FE35
    for "("); set into a horizontal line they are turned a quarter.
    """
    text = char.get("text", "")
    if len(text) != 1 or float(char.get("adv") or 0) >= 0 or text_orientation(char) not in (1, 3):
        return None
    form = unicodedata.decomposition(text).split()
    return "".join(chr(int(code, 16)) for code in form[1:]) if form[:1] == ["<vertical>"] else None


def with_line_boxes(chars: list[dict]) -> list[dict]:
    """Read vertical-font glyphs that a page sets along lines as horizontal text.

    Word on Windows can print ordinary horizontal text in a font loaded with
    the Identity-V CMap: each glyph keeps the vertical font's negative
    advance and its em-square box centred on its origin, but is placed
    upright by its own text matrix along a normal line. Read as tategaki
    columns, such a page became letter salad; with em-wide boxes repeated
    letters read as overprints. Glyphs drawn one after another to the right
    on one baseline are a line, not a column: they get a horizontal box from
    their origin to the next glyph's, and turned vertical forms on the line
    become the brackets they show. A few side by side among stacked glyphs
    (a tate-chu-yoko number in a column) stay vertical unless most of the
    page's vertical-font glyphs run along lines.

    Returns the glyphs in the same order; line glyphs are copies.
    """
    marked = [c for c in chars if vertical_writing(c) or _turned_form(c)]
    if len(marked) < 2:
        return chars
    chains: list[list[dict]] = [[marked[0]]]
    counts: list[list[int]] = [[0, 0]]  # steps along a line, steps down a column
    for prev, char in zip(marked, marked[1:]):
        size = max(float(prev.get("size") or 0), float(char.get("size") or 0), 1.0)
        dx, dy = char["x0"] - prev["x0"], char["top"] - prev["top"]
        overlap = min(prev["bottom"], char["bottom"]) - max(prev["top"], char["top"])
        step = None
        if abs(float(prev.get("size") or 0) - float(char.get("size") or 0)) <= size * .1:
            if overlap >= size * .6 and 0 < dx <= size * 2:
                step = 0
            elif abs(dx) <= size * .2 and 0 < dy <= size * 2:
                step = 1
        if step is None:
            chains.append([char])
            counts.append([0, 0])
        else:
            chains[-1].append(char)
            counts[-1][step] += 1
    along = sum(a for a, _ in counts) > sum(d for _, d in counts)
    fixed: dict[int, dict] = {}
    for chain, (across, down) in zip(chains, counts):
        upright = [c for c in chain if vertical_writing(c)]
        if not upright or not (across >= down and (along or across >= 3 and across > down)):
            continue
        # The vertical box hangs about 0.88 em below the baseline; a
        # horizontal one stands about 0.8 em above it.
        size = statistics.median(float(c.get("size") or 0) or c["x1"] - c["x0"] for c in upright)
        shift = size * .68
        top = statistics.median(c["top"] for c in upright) - shift
        origins = [(c["x0"] + c["x1"]) / 2 for c in chain]
        steps = sorted(b - a for a, b in zip(origins, origins[1:]))
        for n, char in enumerate(chain):
            end = (origins[n + 1] if n + 1 < len(chain)
                   else origins[n] + min(steps[len(steps) // 2] if steps else size * .5, size))
            end = max(end, origins[n] + .01)
            box = {"x0": origins[n], "x1": end, "top": top, "bottom": top + size, "adv": (end - origins[n]) / size}
            if "y1" in char:
                box["y1"] = char["y1"] + char["top"] - top
                box["y0"] = box["y1"] - size
            if "doctop" in char:
                box["doctop"] = char["doctop"] - char["top"] + top
            turned = _turned_form(char)
            if turned:
                matrix = char.get("matrix") or (size, 0, 0, size, 0, 0)
                scale = math.hypot(float(matrix[0]), float(matrix[1]))
                box.update(text=turned, upright=True, matrix=(scale, 0, 0, scale, *matrix[4:]))
            fixed[id(char)] = {**char, **box}
    return [fixed.get(id(char), char) for char in chars] if fixed else chars


_RUBY_GLYPH = re.compile(r"[\u3041-\u30ff\u31f0-\u31ff\u3100-\u312f\u31a0-\u31bf]")  # kana, bopomofo
_IDEOGRAPH = re.compile(r"[\u3005-\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def _without_ruby(chars: list[dict]) -> list[dict]:
    """Drop horizontal ruby (furigana): small kana set right above kanji.

    Ruby is a pronunciation aid, not text. Kept, each ruby line became a
    paragraph of its own and cut the line below it off the paragraph.
    """
    smalls = [c for c in chars if _RUBY_GLYPH.fullmatch(c.get("text", ""))]
    if not smalls:
        return chars
    bases = sorted((c for c in chars if _IDEOGRAPH.fullmatch(c.get("text", ""))), key=lambda c: -float(c["size"]))
    ruby = set()
    for small in smalls:
        size = float(small["size"])
        for base in bases:
            if float(base["size"]) < size * 1.5:
                break
            gap = base["top"] - small["bottom"]
            if (-size * .5 <= gap <= size * .8
                    and small["x0"] < base["x1"] + size * 2 and small["x1"] > base["x0"] - size * 2):
                ruby.add(id(small))
                break
    return [c for c in chars if id(c) not in ruby] if ruby else chars


def _vertical_blocks(chars: list[dict], width: float, height: float) -> list[dict]:
    """Read vertical CJK as columns, top to bottom and right to left.

    Ruby (furigana) is a pronunciation aid printed in a narrow column beside
    the characters it reads; it is dropped rather than interleaved. Columns
    of one size and pitch that share their vertical extent form a paragraph.
    """
    glyphs = [c for c in chars if c.get("text", "").strip()]
    bases = sorted(glyphs, key=lambda c: -float(c["size"]))
    ruby = set()
    for small in glyphs:
        size = float(small["size"])
        if re.match(r"[\u3400-\u9fff\uf900-\ufaff]", small["text"]):
            continue
        for base in bases:
            if float(base["size"]) < size * 1.5:
                break
            gap = max(small["x0"] - base["x1"], base["x0"] - small["x1"])
            if -size * .25 <= gap <= size * .6 and small["top"] < base["bottom"] and small["bottom"] > base["top"]:
                ruby.add(id(small))
                break
    # In the frame of text read top to bottom, each column is a "line" and
    # successive columns run from the right edge of the page leftwards.
    lines = _lines(to_text_frame([c for c in glyphs if id(c) not in ruby], 3, width, height))
    columns: list[list[dict]] = []
    for line in sorted(lines, key=lambda line: line["baseline"]):
        size = line["size"]
        block = next((block for block in reversed(columns)
                      if abs(block[-1]["size"] - size) < size * .1
                      and 0 < line["baseline"] - block[-1]["baseline"] <= size * 2.5
                      and line["x0"] < max(c["x1"] for c in block) and line["x1"] > min(c["x0"] for c in block)),
                     None)
        if block is None:
            columns.append([line])
        else:
            block.append(line)
    blocks = []
    for block in columns:
        text = _join_lines([_line_text(line) for line in block])
        if text:
            box = [min(c["x0"] for c in block), min(c["top"] for c in block),
                   max(c["x1"] for c in block), max(c["bottom"] for c in block)]
            blocks.append({"type": "paragraph", "text": text, "bbox": _from_text_frame(box, 3, width, height),
                           "vertical": True})
    return sorted(blocks, key=lambda block: (block["bbox"][1], -block["bbox"][2]))


def _mirrored(char: dict) -> bool:
    """A glyph drawn mirror-wise (its text matrix flips handedness)."""
    matrix = char.get("matrix") or ()
    if len(matrix) < 4:
        return False
    a, b, c, d = (float(v) for v in matrix[:4])
    return a * d - b * c < -1e-6


def without_reflections(chars: list[dict]) -> list[dict]:
    """Drop mirrored "reflection" copies of text runs printed nearby.

    WordArt, Publisher and Canva reflections draw a heading again flipped
    about the line below it (text matrix d < 0), faded. A reader sees
    upside-down decoration, but its glyphs carry the heading's text, so it
    would be read as a second copy of the heading (or merged into it when
    the reflection touches the line). A run of mirrored glyphs is dropped,
    with its word spaces, only when an upright run with the same letters
    lies within a few ems beside or below/above it on an overlapping
    span; mirrored text with no upright twin is left alone.
    """
    if not any(_mirrored(char) for char in chars if (char.get("text") or "").strip()):
        return chars

    def runs(mirror: bool) -> list[list[int]]:
        found: list[list[int]] = []
        for n, char in enumerate(chars):
            if not (char.get("text") or "").strip() or _mirrored(char) != mirror:
                continue
            if found:
                last = chars[found[-1][-1]]
                size = max(float(last.get("size") or 0), 1.0)
                if (n - found[-1][-1] <= 3 and char.get("fontname") == last.get("fontname")
                        and abs(float(char["bottom"]) - float(last["bottom"])) < .3 * size
                        and abs(float(char["x0"]) - float(last["x1"])) < 2 * size):
                    found[-1].append(n)
                    continue
            found.append([n])
        return found

    def box(run: list[int]) -> tuple[float, float, float, float]:
        return (min(float(chars[n]["x0"]) for n in run), min(float(chars[n]["top"]) for n in run),
                max(float(chars[n]["x1"]) for n in run), max(float(chars[n]["bottom"]) for n in run))

    upright: dict[str, list[tuple]] = {}
    for run in runs(False):
        text = "".join(chars[n]["text"] for n in run)
        if sum(ch.isalnum() for ch in text) >= 2:
            upright.setdefault(text, []).append(box(run))
    dropped: set[int] = set()
    for run in runs(True):
        text = "".join(chars[n]["text"] for n in run)
        x0, top, x1, bottom = box(run)
        for ux0, utop, ux1, ubottom in upright.get(text, ()):
            reach = 3 * (ubottom - utop)
            across = min(x1, ux1) - max(x0, ux0) >= .5 * min(x1 - x0, ux1 - ux0)
            down = min(bottom, ubottom) - max(top, utop) >= .5 * min(bottom - top, ubottom - utop)
            if (across and max(top - ubottom, utop - bottom) <= reach
                    or down and max(x0 - ux1, ux0 - x1) <= reach):
                dropped.update(range(run[0], run[-1] + 1))
                break
    return [char for n, char in enumerate(chars)
            if not (n in dropped and _mirrored(char))]


def _column_glyphs(chars: list[dict]) -> tuple[list[dict], set[int]]:
    """Glyphs of vertical CJK columns drawn with upright text matrices.

    Word and LibreOffice export a vertical text box in an @-font glyph by
    glyph: each CJK character upright with its own text matrix one em below
    the last, a two-digit number (tate-chu-yoko) upright side by side in one
    em cell, and Latin words turned on their side (quarter 3). GDI printer
    drivers turn the CJK as well but keep the numbers upright. Read by page
    baselines, every row of such a box became a line of one glyph per column
    spliced into the body text beside it, and its turned words and numbers
    were cut out of the column. A column is a stack of narrow cells on one
    axis, drawn one after another and holding CJK; the box's neighbouring
    columns of the same size come with it.

    Returns the column glyphs (an upright cell as one glyph) and the ids of
    the page glyphs they stand for.
    """
    if not any(_CJK_UNIT.search(c.get("text", "")) for c in chars):
        return [], set()
    upright = [c for c in chars if c.get("text") and text_orientation(c) == 0 and not vertical_writing(c)]
    members: list[dict] = []
    run: list[dict] = []
    for n, char in enumerate(upright + [None]):
        size = float(run[-1]["size"]) if run else 0.0
        if (char is not None and run and abs(float(char["size"]) - size) <= size * .1
                and abs(char["top"] - run[-1]["top"]) <= size * .2
                and -size * .1 <= char["x0"] - run[-1]["x1"] <= size * .15):
            run.append(char)
            continue
        if run and len(run) <= 4:
            em = max(float(c["size"]) for c in run)
            x0, x1 = min(c["x0"] for c in run), max(c["x1"] for c in run)
            if 0 < x1 - x0 <= em * 1.25:
                members.append({"chars": run, "em": em, "cx": (x0 + x1) / 2, "x0": x0, "x1": x1,
                                "top": min(c["top"] for c in run), "bottom": max(c["bottom"] for c in run),
                                "first": n - len(run), "last": n - 1})
        run = [char] if char is not None else []
    if not members:
        return [], set()
    for char in chars:
        if text_orientation(char) == 3 and char["x1"] > char["x0"]:
            members.append({"chars": [char], "em": char["x1"] - char["x0"], "cx": (char["x0"] + char["x1"]) / 2,
                            "x0": char["x0"], "x1": char["x1"], "top": char["top"], "bottom": char["bottom"]})
    members.sort(key=lambda m: m["cx"])
    axes = [m["cx"] for m in members]
    parent = list(range(len(members)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(members):
        reach = a["em"] * .3
        for j in range(bisect.bisect_left(axes, a["cx"] - reach), bisect.bisect_right(axes, a["cx"] + reach)):
            b = members[j]
            if j <= i or abs(a["em"] - b["em"]) > max(a["em"], b["em"]) * .25:
                continue
            upper, lower = (a, b) if a["top"] <= b["top"] else (b, a)
            if not -upper["em"] * .3 <= lower["top"] - upper["bottom"] <= upper["em"] * .75:
                continue
            # Two upright cells of a column are drawn one after the other;
            # stacked cells of a table are drawn row by row.
            if "first" in upper and "first" in lower and lower["first"] != upper["last"] + 1:
                continue
            parent[find(i)] = find(j)
    groups: dict[int, list[dict]] = {}
    for i, member in enumerate(members):
        groups.setdefault(find(i), []).append(member)
    def isolated(group):
        # A cell of a column has no other upright glyph beside it on its row.
        own = {id(c) for m in group for c in m["chars"]}
        return not any(id(c) not in own and c["text"].strip()
                       and min(c["bottom"], m["bottom"]) - max(c["top"], m["top"]) > m["em"] * .5
                       and max(c["x0"] - m["x1"], m["x0"] - c["x1"]) < m["em"] * .5
                       for m in group if "first" in m for c in upright)

    def summary(group):
        return {"em": statistics.median(m["em"] for m in group), "cx": statistics.median(m["cx"] for m in group),
                "top": min(m["top"] for m in group), "bottom": max(m["bottom"] for m in group),
                "cjk": any(_CJK_UNIT.search(c.get("text", "")) for m in group for c in m["chars"])}

    found = [g for g in groups.values()
             if len(g) >= 3 and any("first" in m for m in g) and summary(g)["cjk"] and isolated(g)]
    rest = [g for g in groups.values() if not any(g is f for f in found)]
    # The other columns of the box: same size, next to a found column, and
    # starting at its top or lying within its length.
    grown = True
    while grown and found and rest:
        grown = False
        columns = [summary(f) for f in found]
        for group in list(rest):
            s = summary(group)
            if not any(abs(s["em"] - f["em"]) <= f["em"] * .15 and abs(s["cx"] - f["cx"]) <= f["em"] * 2.5
                       and (abs(s["top"] - f["top"]) <= f["em"]
                            or f["top"] - f["em"] <= s["top"] and s["bottom"] <= f["bottom"] + f["em"])
                       for f in columns) or not isolated(group):
                continue
            found.append(group)
            rest.remove(group)
            grown = True
    glyphs, replaced = [], set()
    for group in found:
        for m in group:
            replaced.update(id(c) for c in m["chars"])
            if "first" in m:
                # One glyph a full em wide: digits squeezed side by side
                # read across the column as one cell.
                half = max(m["x1"] - m["x0"], m["em"]) / 2
                glyphs.append({**m["chars"][0], "text": "".join(c["text"] for c in m["chars"]),
                               "x0": m["cx"] - half, "x1": m["cx"] + half, "top": m["top"], "bottom": m["bottom"],
                               "size": m["em"], "adv": 2 * half})
            else:
                glyphs.append({**m["chars"][0], "size": m["em"]})
    return glyphs, replaced


def to_text_frame(items: list[dict], quarter: int, width: float, height: float) -> list[dict]:
    """Copy top-down page boxes into the upright reading frame of turned text."""
    framed = []
    for item in items:
        x0, x1, top, bottom = item["x0"], item["x1"], item["top"], item["bottom"]
        if quarter == 1:  # reads bottom to top
            x0, x1, top, bottom = height - bottom, height - top, x0, x1
        elif quarter == 2:  # upside down
            x0, x1, top, bottom = width - x1, width - x0, height - bottom, height - top
        elif quarter == 3:  # reads top to bottom
            x0, x1, top, bottom = top, bottom, width - x1, width - x0
        copy = {**item, "x0": x0, "x1": x1, "top": top, "bottom": bottom}
        if quarter and "size" in item:
            # pdfminer reports a sideways glyph's advance as its size.
            copy["size"], copy["upright"] = bottom - top, True
        framed.append(copy)
    return framed


def _from_text_frame(box: list[float], quarter: int, width: float, height: float) -> list[float]:
    x0, top, x1, bottom = box
    if quarter == 1:
        return [top, height - x1, bottom, height - x0]
    if quarter == 2:
        return [width - x1, height - bottom, width - x0, height - top]
    if quarter == 3:
        return [width - bottom, x0, width - top, x1]
    return box


def _opaque_boxes(rules: list[dict]) -> list[dict]:
    return [rule for rule in rules if rule.get("opaque_box")]


def _with_boxed_ends(body: list[tuple[dict, str]], boxes: list[dict]) -> list[tuple[dict, str]]:
    """Count a black box at the start or end of a line as part of the line.

    Applying a redaction removes the words and paints a box where they were:
    a line that starts after one is no indented paragraph opening, a line that
    ends at one did not end short.
    """
    if not boxes:
        return body
    result = []
    for line, text in body:
        x0, x1, size = line["x0"], line["x1"], line["size"]
        height = max(line["bottom"] - line["top"], size * .5)
        beside = [box for box in boxes
                  if min(box["bottom"], line["bottom"]) - max(box["top"], line["top"]) >= height * .6
                  and box["bottom"] - box["top"] <= max(height, size) * 2]
        grown = True
        while grown:
            grown = False
            for box in beside:
                if box["x0"] < x0 - 1 and x0 - size * .8 <= box["x1"] <= x0 + size * .3:
                    x0, grown = box["x0"], True
                elif box["x1"] > x1 + 1 and x1 - size * .3 <= box["x0"] <= x1 + size * .8:
                    x1, grown = box["x1"], True
        if (x0, x1) != (line["x0"], line["x1"]):
            line = {**line, "x0": x0, "x1": x1, "boxed": True}
        result.append((line, text))
    return result


def note_separators(rules: list[dict], width: float) -> list[tuple]:
    """Short horizontal rules as (y, x0, x1); the x-range tells which column a note rule serves.

    Word separates a note continued from the previous page with a rule as
    wide as the text block; such wider rules come as (y, x0, x1, True) and
    only ever open a continuation.
    """
    found = []
    for rule in rules:
        span = rule["x1"] - rule["x0"]
        if abs(rule["bottom"] - rule["top"]) < 2 and width * .08 < span < width * .95:
            found.append((rule["top"], rule["x0"], rule["x1"]) + ((True,) if span >= width * .7 else ()))
    return found


def extract_oriented_layout(chars: list[dict], rules: list[dict], width: float, height: float, page: int,
                            annotations: list[dict] | None = None, previous_note: dict | None = None,
                            **options) -> dict:
    """Read each text direction on the page in its own upright frame.

    Grouping sideways glyphs by page baselines turns every printed column of
    letters into a one-letter "line". Block boxes stay in page coordinates.
    """
    chars = without_reflections(with_line_boxes(chars))
    vertical = [char for char in chars if vertical_writing(char)]
    column, replaced = _column_glyphs(chars)
    if vertical or column:
        layout = extract_oriented_layout([char for char in chars if not vertical_writing(char)
                                          and id(char) not in replaced], rules, width,
                                         height, page, annotations, previous_note, **options)
        layout = {"footnote_continuations": [], "external_footnotes": [], **layout}
        for block in _vertical_blocks(vertical + column, width, height):
            # Set into the page between the paragraphs above and below it; a
            # sidebar beside the text follows the text it stands next to.
            x0, top, x1, bottom = block["bbox"]
            at = next((n for n, other in enumerate(layout["blocks"])
                       if other["bbox"][1] >= bottom - 2 and other["bbox"][0] < x1 and other["bbox"][2] > x0),
                      len(layout["blocks"]))
            layout["blocks"].insert(at, block)
        layout["text"] = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in layout["blocks"])
        return layout
    groups: dict[int, list[dict]] = {}
    for char in chars:
        groups.setdefault(text_orientation(char), []).append(char)
    if set(groups) <= {0}:
        return extract_layout(repair_type3_sizes(chars), width, height, page, note_separators(rules, width),
                              annotations, previous_note, boxes=_opaque_boxes(rules), **options)
    visible = {q: sum(bool(c.get("text", "").strip()) for c in group) for q, group in groups.items()}
    dominant = max(groups, key=lambda q: (visible[q], q == 0))
    merged: dict | None = None
    for quarter in sorted(groups, key=lambda q: (q != dominant, q)):
        w, h = (height, width) if quarter % 2 else (width, height)
        main = quarter == dominant
        framed = to_text_frame(rules, quarter, width, height)
        layout = extract_layout(repair_type3_sizes(to_text_frame(groups[quarter], quarter, width, height)),
                                w, h, page, note_separators(framed, w),
                                to_text_frame(annotations or [], quarter, width, height) if main else None,
                                previous_note if main else None, boxes=_opaque_boxes(framed), **options)
        for block in layout["blocks"]:
            block["bbox"] = _from_text_frame(block["bbox"], quarter, width, height)
        if merged is None:
            merged = layout
            continue
        # Keep generated note IDs unique across the page's text directions.
        used, renamed = {note["id"] for note in merged["footnotes"]}, {}
        for note in layout["footnotes"]:
            number = len(used) + 1
            while footnote_id(page, number) in used:
                number += 1
            renamed[note["id"]] = note["id"] = footnote_id(page, number)
            used.add(note["id"])
        for block in layout["blocks"]:
            block["text"] = NOTE_TOKEN.sub(lambda m: f"[[FN:{renamed.get(m[1], m[1])}]]", block["text"])
        merged["blocks"].extend(layout["blocks"])
        merged["footnotes"].extend(layout["footnotes"])
        merged["warnings"].extend(layout["warnings"])
    merged["text"] = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in merged["blocks"])
    return merged


# A chapter label or number ("CHAPTER ONE", "Part 2", "XIV") is a heading of
# its own even when the title below it is set in the same type.
_HEADING_LABEL = re.compile(
    r"(?:chapter|part|book|section|volume|act|kapitola|\u010d\u00e1st|d\u00edl|kapitel|chapitre|capitolo"
    r"|cap[i\u00ed]tulo|\u0433\u043b\u0430\u0432\u0430|rozdzia[\u0142l]|fejezet|hoofdstuk)\b.*|.*\d.*|[IVXLCDM]+\.?",
    re.IGNORECASE | re.DOTALL)


def _wrapped_title(previous: dict, line: dict, frame: float) -> bool:
    """Whether a heading line is a title wrapped from the heading line above.

    A typesetter breaks a title only because the next word did not fit:
    the first word of the continuation plus a space would overrun the text
    frame after the previous line. A short title above an author line or a
    subtitle leaves room for that word and stays a separate heading.
    """
    first = []
    for char in line["chars"]:
        if char["text"].isspace():
            break
        first.append(char)
    if not first:
        return False
    word = max(c["x1"] for c in first) - min(c["x0"] for c in first)
    return previous["x1"] - previous["x0"] + line["size"] * .25 + word > frame


def _inset_blocks(body: list[tuple[dict, str]], margins: dict, right_edges: dict, body_size: float,
                  leading: float) -> dict[int, tuple[int, float, float]]:
    """Lines of justified blocks inset from both text margins (block quotes).

    Every line of such a block starts right of the page margin, so measured
    against the page each line would look like a first-line indent. Returns
    body index -> (run, inner left edge, shared right edge) for runs of at
    least three consecutive same-size lines that share an inset left edge and
    whose lines mostly end at a shared inset right edge.
    """
    frame_right: dict = {}
    for line, _ in body:
        column = line.get("column")
        margin = margins.get(column, margins[None])
        if abs(line["size"] - body_size) < body_size * .05 and line["x0"] <= margin + body_size * .65:
            frame_right[column] = max(frame_right.get(column, line["x1"]), line["x1"])
    runs: list[list[int]] = []
    for n, (line, text) in enumerate(body):
        column = line.get("column")
        right = right_edges.get(column, frame_right.get(column))
        if (right is None or is_folio(text) or line["x0"] <= margins.get(column, margins[None]) + body_size * .65
                or line["x1"] >= right - body_size * .65):
            continue
        previous = body[n - 1][0] if n else None
        if (runs and runs[-1][-1] == n - 1 and previous.get("column") == column
                and abs(line["size"] - previous["size"]) < body_size * .10
                and 0 < line["baseline"] - previous["baseline"] <= leading * 1.4):
            runs[-1].append(n)
        else:
            runs.append([n])
    result = {}
    for run_id, run in enumerate(runs):
        if len(run) < 3:
            continue
        inner = min(body[n][0]["x0"] for n in run)
        right = max(body[n][0]["x1"] for n in run)
        at_inner = sum(1 for n in run if body[n][0]["x0"] - inner < 1)
        full = sum(1 for n in run if right - body[n][0]["x1"] < 1)
        if at_inner >= 2 and full >= max(2, len(run) // 2):
            result.update((n, (run_id, inner, right)) for n in run)
    return result


def _table_rows(body: list[tuple[dict, str]]) -> set[int]:
    """Body lines that are table rows: runs of three or more lines with cells.

    Word spaces stay under an em even in a loose justified line; table cells
    are set apart by wider gaps. Each row stays a line of its own instead of
    being run together with the caption and the other rows as one paragraph.
    """
    def cells(line):
        reach = None
        for char in sorted(line["chars"], key=lambda c: c["x0"]):
            if not char["text"].strip():
                continue
            if reach is not None and char["x0"] - reach >= line["size"] * 1.5:
                return True
            reach = char["x1"] if reach is None else max(reach, char["x1"])
        return False

    rows, run = set(), []
    for n, (line, _) in enumerate(body):
        if not cells(line):
            run = []
            continue
        previous = body[run[-1]][0] if run else None
        if previous is None or not (previous.get("column") == line.get("column")
                                    and 0 < line["baseline"] - previous["baseline"] <= line["size"] * 3):
            run = []
        run.append(n)
        if len(run) >= 3:
            rows.update(run)
    return rows


def _page_furniture(body: list[tuple[dict, str]]) -> tuple[set[int], bool, int | None]:
    """Screenplay pagination lines at the end and the top of a page.

    Returns the lines to drop, whether a speech goes on overleaf ("(MORE)")
    and the line of a "NAME (CONT'D)" cue opening the page: when the speech
    resumes there, the cue only repeats who is speaking.
    """
    texts = [re.sub(r"\s+", " ", text.strip()) for _, text in body]
    drop: set[int] = set()
    more = False
    for n in range(len(body) - 1, max(len(body) - 4, -1), -1):
        if _PAGE_END_FURNITURE.fullmatch(texts[n]):
            drop.add(n)
            more = more or texts[n] == "(MORE)"
        elif not is_folio(texts[n]):
            break
    n = 0
    while n < min(len(body), 3) and (_PAGE_TOP_FURNITURE.fullmatch(texts[n]) or is_folio(texts[n])
                                     or _SCRIPT_FOLIO.fullmatch(texts[n])):
        if _PAGE_TOP_FURNITURE.fullmatch(texts[n]):
            drop.add(n)
        n += 1
    cue = n if n < len(body) and n not in drop and _CONTINUED_CUE.fullmatch(texts[n]) else None
    return drop, more, cue


_GUIDE_SEPARATOR = re.compile(r"\s+[|\u2502\u00b7\u2022\u2013\u2014]\s+")


def _guide_words(body: list[tuple[dict, str]], height: float, body_size: float) -> set[int]:
    """Dictionary guide words in the running head ("abaft | anchor").

    They name the first and last headword of the page, so unlike a running
    head they change on every page and are never recognised as repeated.
    Header-band lines are dropped when each of their runs (split at a bar or
    dash, or at a wide gap; corner guide words may land in two columns)
    repeats the opening words of a longer line on the page.
    """
    band = [n for n, (line, _) in enumerate(body) if (line["top"] + line["bottom"]) / 2 < height * .085
            and line["size"] <= body_size * 1.3]
    if not band:
        return set()
    below = [re.sub(r"\s+", " ", text.strip()) for n, (line, text) in enumerate(body)
             if n not in band and (line["top"] + line["bottom"]) / 2 >= height * .085]
    runs = []
    for n in band:
        parts = _margin_runs(body[n][0])
        for part in parts[1:] or parts:
            runs += [r.strip() for r in _GUIDE_SEPARATOR.split(re.sub(r"\s+", " ", part)) if r.strip()]
    runs = [run for run in runs if not is_folio(run)]
    if not runs or any(len(run.split()) > 4 or not run[:1].isalpha() for run in runs):
        return set()
    if all(any(len(text) > len(run) + 1 and text.startswith(run) and not text[len(run)].isalpha()
               for text in below) for run in runs):
        return set(band)
    return set()


def _hard_breaks(body: list[tuple[dict, str]], leading: float, width: float) -> set[int]:
    """Lines that open a block although they follow at normal leading.

    A line breaker ends a line only when the next word does not fit the
    measure. When the first word of the next line would have fitted after
    the previous line, within the measure of the lines set like them, the
    previous line ended on purpose: a screenplay's character cue above its
    speech, a line of an address, a verse. A run of short lines that mostly
    end that way, or that each start a new phrase on a page without any line
    of running text (a title page's contact block), is read line by line.
    """
    lines = [line for line, _ in body]

    def contiguous(a, b):
        return (0 < b["baseline"] - a["baseline"] <= leading * 1.4
                and abs(a["size"] - b["size"]) < a["size"] * .1)

    def same_edge(a, b):
        return abs(a["x0"] - b["x0"]) < a["size"]

    def edge(line):
        """Right end of the measure: CJK punctuation may hang past it."""
        last = line["chars"][-1]
        if last["text"] and last["text"][-1] in _CJK_HANGING:
            return last["x1"] - (last["x1"] - last["x0"]) / len(last["text"])
        return line["x1"]

    breaks, eligible = set(), set()
    left = min((line["x0"] for line in lines), default=0)
    sparse = all(line["x1"] - line["x0"] < (width - 2 * left) * .65 for line in lines)
    for n in range(1, len(lines)):
        previous, line = lines[n - 1], lines[n]
        text = body[n][1].lstrip()
        if not contiguous(previous, line) or line.get("logical") or previous.get("logical") or not text:
            continue
        letters = [c for c in body[n - 1][1] if c.isalpha()]
        if (len(letters) >= 2 and all(c.isupper() for c in letters)
                and previous["x0"] - line["x0"] >= previous["size"] * 3):
            # An upper-case label set well right of the text below it: the
            # speaker's name above a speech.
            breaks.add(n)
            continue
        if text[:1].islower() or body[n - 1][1].rstrip().endswith(("-", "\u00ad", "\u2010", "\u2011")):
            continue
        eligible.add(n)
        first = []
        for char in line["chars"]:
            if char["text"].isspace() or (first and char["x0"] - first[-1]["x1"] > line["size"] * .2):
                break
            # Chinese and Japanese break between any two characters, but
            # never right after an opening bracket.
            if first and (_CJK.match(char["text"]) or _CJK.match(first[-1]["text"])) and (
                    first[-1]["text"] not in _CJK_OPENING):
                break
            first.append(char)
        if not first:
            continue
        room = first[-1]["x1"] - first[0]["x0"] + previous["size"] * .3
        if len(first[0]["text"]) > 1:  # a whole PDFium text line: share its width
            run = first[0]["text"]
            word = run.split()[0]
            word = word[:next((i for i, ch in enumerate(word) if i and (_CJK.match(ch) or _CJK.match(word[i - 1]))
                               and word[i - 1] not in _CJK_OPENING), len(word))]
            room = (first[0]["x1"] - first[0]["x0"]) * len(word) / len(run) + previous["size"] * .3
        group = [previous, line]
        k = n - 1
        while k > 0 and contiguous(lines[k - 1], lines[k]) and same_edge(lines[k - 1], previous):
            k -= 1
            group.append(lines[k])
        k = n
        while k + 1 < len(lines) and contiguous(lines[k], lines[k + 1]) and same_edge(lines[k + 1], line):
            k += 1
            group.append(lines[k])
        slack = previous["size"] * .1
        if "measure" in previous:
            # Beside a pull quote or margin note the frame is narrower.
            group = [member for member in group if "measure" in member]
        if (previous["x1"] + room < max(edge(member) for member in group) - slack
                and previous["x1"] - previous["x0"] + room < max(edge(m) - m["x0"] for m in group) - slack):
            breaks.add(n)
    start = 0
    while start < len(lines):
        end = start + 1
        while end < len(lines) and contiguous(lines[end - 1], lines[end]) and same_edge(lines[end], lines[start]):
            end += 1
        pairs = range(start + 1, end)
        if (end - start >= 3 and all(word_count(body[k][1]) <= 6 for k in range(start, end))
                and (sum(k in breaks for k in pairs) >= max(2, len(pairs) / 2)
                     or sparse and all(k in eligible for k in pairs))):
            breaks.update(k for k in pairs if k in eligible)
        start = end
    return breaks


_SENTENCE_END = re.compile("[.!?\u2026][\"'\u201d\u2019\u00bb)\\]]*$")
_LINE_END_MARK = re.compile("[,;:.!?\u2026\u2013\u2014][\"'\u201d\u2019\u00bb)\\]]*$")


def _first_word_width(line: dict) -> float:
    start = end = previous = None
    for char in line["chars"]:
        if not char["text"].strip():
            if start is not None:
                break
            continue
        if start is None and len(char["text"]) > 1:
            # A whole text run (PDFium's fast path): its first word's share.
            return (char["x1"] - char["x0"]) * len(char["text"].split()[0]) / len(char["text"])
        if previous is not None and char["x0"] - previous["x1"] > line["size"] * .2:
            break
        start = char["x0"] if start is None else min(start, char["x0"])
        end = char["x1"] if end is None else max(end, char["x1"])
        previous = char
    return end - start if start is not None else 0.0


def _hanging_indents(body: list[tuple[dict, str]], body_size: float, leading: float) -> dict:
    """Columns set with hanging indents: column -> x of the outdented edge.

    A glossary, dictionary, bibliography or index starts each entry at the
    column edge and indents its wrapped lines, with no space between
    entries. Those wrapped lines outnumber the entry starts, so the median
    line start (the text margin of ordinary prose) lands on the indent and
    the entries run together. Prose with first-line indents looks alike, but
    there the line before an indented line ended its paragraph, and the line
    before a line at the edge wrapped only because the next word did not
    fit. In a hanging layout it is the other way round.
    """
    result = {}
    for column in {line.get("column") for line, _ in body}:
        rows = [(n, line) for n, (line, text) in enumerate(body) if line.get("column") == column
                and abs(line["size"] - body_size) < body_size * .10 and not line.get("display")
                and not is_folio(text)]
        if len(rows) < 8:
            continue
        starts = sorted(line["x0"] for _, line in rows)
        edge = next((x for x in starts if sum(abs(y - x) <= body_size * .3 for y in starts) >= 3), None)
        if edge is None:
            continue
        right = sorted(line["x1"] for _, line in rows)[len(rows) * 3 // 4]
        wrapped = {"out": [], "in": []}
        for (m, previous), (n, line) in zip(rows, rows[1:]):
            if n != m + 1 or not 0 < line["baseline"] - previous["baseline"] <= leading * 1.4:
                continue
            if line["x0"] < edge + body_size * .3:
                kind = "out"
            elif edge + body_size * .65 < line["x0"] <= edge + body_size * 4:
                kind = "in"
            else:
                continue
            gap = max(_first_word_width(line), body_size) + body_size * .25
            wrapped[kind].append(previous["x1"] + gap > right)
        outdented, indented = wrapped["out"], wrapped["in"]
        if len(outdented) < 3 or len(indented) < 3:
            continue
        share_in = sum(indented) / len(indented)
        share_out = sum(outdented) / len(outdented)
        if share_in >= .7 and share_out <= share_in - .4:
            result[column] = edge
    return result


def _verse_lines(body: list[tuple[dict, str]], body_size: float, leading: float,
                 skip: set[int]) -> dict[int, tuple[int, float, bool]]:
    """Body lines set as verse: line breaks that are part of the text.

    Prose breaks a line only because the next word did not fit. A stanza (or
    a list, a centred dedication) breaks short ragged lines although the
    next word would have fitted, often after a comma or mid-sentence, and
    most lines of metrical verse end at a comma or stop. Runs of such lines
    between stanza gaps are verse. Only printed lines prove how much room a
    line had: the stanza's own longest line, or, once the page holds a
    poem, the page's longest line (the frame of a narrow ragged column or of
    text beside a picture is otherwise unknown). A run without such a break
    (one-sentence lines, a one-line stanza) is verse when its lines start
    where the lines of a neighbouring stanza do. Returns body index ->
    (run, indent in em from the poem's left edge, centred).
    """
    eligible = [n for n, (line, text) in enumerate(body)
                if n not in skip and line.get("column") is None and not is_folio(text) and not line.get("display")
                and abs(line["size"] - body_size) < body_size * .10 and re.search(r"[^\W\d_]", text)]
    if not eligible:
        return {}
    right = max(body[n][0]["x1"] for n in eligible)
    runs: list[list[int]] = []
    for n in eligible:
        line = body[n][0]
        if runs and runs[-1][-1] == n - 1:
            gap = line["baseline"] - body[n - 1][0]["baseline"]
            if 0 < gap <= leading * 1.4 and abs(line["size"] - body[n - 1][0]["size"]) < body_size * .10:
                runs[-1].append(n)
                continue
        runs.append([n])
    centred = []
    for run in runs:
        mids = [(body[n][0]["x0"] + body[n][0]["x1"]) / 2 for n in run]
        starts = [body[n][0]["x0"] for n in run]
        centred.append(len(run) >= 2 and max(mids) - min(mids) < body_size * .5
                       and max(starts) - min(starts) > body_size)

    def reach(r):
        return max(body[n][0]["x1"] for n in runs[r])

    def shaped(r):
        """Ragged lines (justified ones beside a picture are prose), and no
        centred body-size heading ("CHAPTER ONE" / "The Storm")."""
        lines = [body[n][0] for n in runs[r]]
        flush = sum(1 for line in lines[:-1] if line["x1"] >= reach(r) - 1)
        if not (centred[r] or flush < 2 or flush * 2 < len(lines) - 1):
            return False
        return not (centred[r] and any(_HEADING_LABEL.fullmatch(text) or text.upper() == text
                                       for text in (body[n][1].strip() for n in runs[r])))

    def judge(r, room_to=0.0):
        """'verse', 'candidate' (verse only beside a stanza) or None.

        room_to: the right end of printed lines elsewhere on a page that
        holds a poem, which proves that much room on each line.
        """
        run = runs[r]
        if len(run) == 1 or not shaped(r):
            return None  # a one-line stanza is judged beside its neighbours only
        lines = [body[n][0] for n in run]
        texts = [NOTE_TOKEN.sub("", REF_TOKEN.sub("", body[n][1])).strip() for n in run]
        widest = max(line["x1"] - line["x0"] for line in lines)
        longest = max(reach(r), room_to)
        sound = marked = unexplained = 0
        strong = False
        for i in range(len(run) - 1):
            line, following = lines[i], lines[i + 1]
            room = line["size"] * .25 + _first_word_width(following) + body_size * .25
            if centred[r]:
                fits = line["x1"] - line["x0"] + room < widest
            else:
                # Beside a pull quote or margin note the frame is narrower.
                fits = line["x1"] + room < min(longest, line.get("measure", (0, longest))[1])
            fits = fits and not ends_wrapped(texts[i])
            mark = bool(_LINE_END_MARK.search(texts[i]))
            sound += fits
            # A stop before a capital also ends short prose paragraphs.
            marked += mark and (not _SENTENCE_END.search(texts[i]) or texts[i + 1][:1].islower())
            unexplained += not (fits or mark)
            strong = strong or (fits and (not _SENTENCE_END.search(texts[i]) or texts[i + 1][:1].islower()))
        breaks = len(run) - 1
        if not unexplained and (sound * 2 >= breaks or room_to):
            # Two flush-left lines alone prove little: only beside a stanza.
            return "verse" if (strong or room_to) and (breaks > 1 or centred[r]) else "candidate"
        # Metrical verse with lines of similar length: half the lines end at
        # a comma or semicolon (prose lines rarely do) and some break
        # demonstrably early.
        if breaks >= 3 and sound and marked * 2 >= breaks and unexplained * 4 <= breaks:
            return "verse"
        return None

    status = [judge(r) for r in range(len(runs))]
    if "verse" in status:
        status = [old if old == "verse" else judge(r, right) or old for r, old in enumerate(status)]

    def aligned(r, s):
        """Every line of run r starts where a line of run s starts."""
        starts = [body[n][0]["x0"] for n in runs[s]]
        return all(any(abs(body[n][0]["x0"] - x) < 1 for x in starts) for n in runs[r])

    changed = True
    while changed:
        changed = False
        for r, run in enumerate(runs):
            if status[r] == "verse" or centred[r]:
                continue
            for s in (r - 1, r + 1):
                if not (0 <= s < len(runs) and status[s] == "verse" and not centred[s]
                        and (runs[s][0] == run[-1] + 1 or run[0] == runs[s][-1] + 1) and aligned(r, s)):
                    continue
                # Another stanza of the poem: one-sentence lines that break
                # early, lines sharing the neighbour's indents, or a one-line
                # stanza well short of the page's longest line.
                if (status[r] == "candidate" or len({round(body[n][0]["x0"]) for n in run}) >= 2 and shaped(r)
                        or len(run) == 1 and reach(r) <= max(reach(s) + body_size, right - body_size * 3)):
                    status[r] = "verse"
                    changed = True
                    break
    result: dict[int, tuple[int, float, bool]] = {}
    r = 0
    while r < len(runs):
        if status[r] != "verse":
            r += 1
            continue
        # A poem: stanzas that follow one another with nothing in between.
        group = [r]
        while (group[-1] + 1 < len(runs) and status[group[-1] + 1] == "verse"
               and runs[group[-1] + 1][0] == runs[group[-1]][-1] + 1):
            group.append(group[-1] + 1)
        flush_left = [g for g in group if not centred[g]]
        base = min(min(body[n][0]["x0"] for n in runs[g]) for g in flush_left) if flush_left else 0
        for g in group:
            for n in runs[g]:
                indent = 0.0 if centred[g] else min(12.0, round((body[n][0]["x0"] - base) / body_size * 2) / 2)
                result[n] = (g, indent, centred[g])
        r = group[-1] + 1
    return result


def _isolated_folio(body: list[tuple[dict, str]], n: int, height: float, leading: float,
                    body_size: float) -> bool:
    """A body-size number alone above or below all text in the outer tenth.

    Small formats (A5, pocket books) print folios 10-15 mm from the edge,
    farther in than the fixed 4.5%/5% bands allow for Letter/A4 pages, and
    so do Letter/A4 pages with wide (LaTeX, Word) margins. A word processor
    sets the footer's page field in its own style (Word: 12 pt "Footer")
    whatever size the body text has, so a number below all text may be a
    third larger than body type; above the text a larger lone number is
    more likely a chapter number and must stay within a tenth.
    """
    line = body[n][0]
    if line["bottom"] > height * .9 and n == len(body) - 1:
        return line["size"] <= body_size * 1.35 and (
            n == 0 or line["baseline"] - body[n - 1][0]["baseline"] > 1.5 * leading)
    if line["size"] > body_size * 1.1:
        return False
    if line["top"] < height * .1 and n == 0:
        if len(body) > 1 and body[1][0]["baseline"] - line["baseline"] <= 1.5 * leading:
            return False
        # A bold number at the head of a page is a heading (a year in a
        # diary, a chapter number), and so is any top number on a page whose
        # foot already carries the folio.
        if any(is_folio(text) and other["bottom"] > height * .9 for other, text in body[1:]):
            return False
        fonts = Counter(_font_family(c) for other, _ in body for c in other["chars"] if c["text"].strip())
        if fonts and _HEAVY_FONT.search(fonts.most_common(1)[0][0]):
            return True  # a bold body face says nothing about the number
        return not any(_HEAVY_FONT.search(_font_family(c)) for c in line["chars"] if c["text"].strip())
    return False


_HEAVY_FONT = re.compile(r"bold|black|heavy|demi(?!light)", re.IGNORECASE)


def _font_family(char: dict) -> str:
    """The font name without its subset tag ("ABCDEF+Garamond-Bold")."""
    return str(char.get("fontname") or "").split("+", 1)[-1]


def spread_gutter(chars: list[dict], width: float, height: float) -> float | None:
    """Locate the fold of a two-up sheet: two book pages side by side.

    Only landscape sheets qualify. Both halves must carry text and no glyph
    may enter a clear vertical band near the middle. Each book page is then
    read completely, instead of joining the two pages' shared baselines.
    """
    if width < height * 1.2:
        return None
    glyphs = [c for c in chars if c.get("text", "").strip()]
    low, high = width * .35, width * .65
    widest, gutter, cursor = 0.0, None, low
    for x0, x1 in sorted((c["x0"], c["x1"]) for c in glyphs if c["x1"] > low and c["x0"] < high):
        if x0 - cursor > widest:
            widest, gutter = x0 - cursor, (cursor + x0) / 2
        cursor = max(cursor, x1)
    if high - cursor > widest:
        widest, gutter = high - cursor, (cursor + high) / 2
    if (gutter is None or widest < max(18.0, width * .025)
            or not any(c["x1"] <= gutter for c in glyphs) or not any(c["x0"] >= gutter for c in glyphs)):
        return None
    return gutter


def _word_sizes(line: dict) -> list[float]:
    """The type size of each word of a line (its most common glyph size)."""
    words: list[list[float]] = [[]]
    previous = None
    for char in line["chars"]:
        text = char.get("text", "")
        if not text.strip():
            words.append([])
        else:
            size = float(char["size"])
            if previous is not None and char["x0"] - previous["x1"] > max(size, float(previous["size"])) * .2:
                words.append([])
            words[-1].append(round(size, 1))
        previous = char if text.strip() else None
    return [Counter(word).most_common(1)[0][0] for word in words if word]


def _even_word_fitted_sizes(lines: list[dict]) -> None:
    """Measure the lines of an OCR text layer fitted word by word by their usual size.

    Some OCR tools set every recognised word at the size that fits its box
    on the scan, so one line of prose holds words of 7 to 14 pt. Measured by
    its largest glyph, each such line read as a heading and the smaller
    words as raised note markers. On a page where most lines of several
    words are drawn so, a scattered line takes the page's usual word size,
    unless most of its own words are set clearly larger (a heading).
    """
    scattered = []
    wordy = 0
    for line in lines:
        sizes = _word_sizes(line)
        if len(sizes) < 4:
            continue
        wordy += 1
        changes = sum(a != b for a, b in zip(sizes, sizes[1:]))
        if len(set(sizes)) >= 3 and max(sizes) >= min(sizes) * 1.25 and changes * 5 >= (len(sizes) - 1) * 2:
            scattered.append((line, sizes))
    if not scattered or len(scattered) * 2 < wordy:
        return
    usual = statistics.median(size for _, sizes in scattered for size in sizes)
    for line, sizes in scattered:
        own = statistics.median(sizes)
        line["size"] = own if own >= usual * 1.24 else usual


def _prose_size(lines: list[dict], sizes: Counter) -> float:
    """The page's body type size, robust to heading-dense pages.

    Usually the most common glyph size. On an FAQ or reference page long
    questions or section headings can hold more characters than the one-line
    answers between them. Their size then occurs only in short runs (at most
    three lines, two on average) that alternate with full lines of a clearly
    smaller size: that smaller size is the prose, the runs are headings.
    """
    size = sizes.most_common(1)[0][0]
    smaller = [(count, value) for value, count in sizes.items() if value * 1.24 <= size]
    if not smaller:
        return size
    prose = max(smaller)[1]
    runs, run, prose_lines = [], 0, []
    for line in lines:
        if abs(line["size"] - size) < size * .05:
            run += 1
            continue
        if run:
            runs.append(run)
            run = 0
        if abs(line["size"] - prose) < prose * .05:
            prose_lines.append(len(_line_text(line).strip()))
    if run:
        runs.append(run)
    if (len(runs) >= 3 and max(runs) <= 3 and sum(runs) <= 2 * len(runs)
            and len(prose_lines) * 2 >= len(runs) and statistics.mean(prose_lines) >= 20):
        return prose
    return size


_EQUATION_NUMBER = re.compile(r"\(\d{1,3}(?:\.\d{1,3}){0,2}[a-z]?\)$")
_NARY = frozenset("\u2211\u220f\u2210\u222b\u222c\u222d\u222e\u222f\u2230\u22c0\u22c1\u22c2\u22c3\u221a")
_LIMIT_WORDS = frozenset({"lim", "max", "min", "sup", "inf", "limsup", "liminf", "det", "arg"})


def _sub_line(line: dict, chars: list[dict]) -> dict:
    return {**line, "chars": chars, "x0": min(c["x0"] for c in chars), "x1": max(c["x1"] for c in chars),
            "top": min(c["top"] for c in chars), "bottom": max(c["bottom"] for c in chars)}


def _display_equations(body: list[tuple[dict, str]], body_size: float, labels: dict | None,
                       refs: bool) -> list[tuple[dict, str]]:
    """Read each displayed formula as one line in linear notation.

    A display set apart from the prose and numbered flush right ("(3.1)"),
    or holding an enlarged ∫/∑, keeps its limits, numerators and
    denominators on baselines of their own. Read line by line they become
    stray paragraphs ("−∞", "i=1 i=1") or are printed after the number.
    They join the formula as ∫_(−∞)^∞, (a)/(b) and e^(…), left to right.
    """
    starts = sorted(line["x0"] for line, _ in body if abs(line["size"] - body_size) < body_size * .1)
    if not starts:
        return body
    margin = starts[len(starts) // 4]
    joined: dict[int, tuple[dict, str] | None] = {}
    for n, (line, text) in enumerate(body):
        if n in joined or line["size"] > body_size * 1.15 or line["x0"] < margin + body_size * 2:
            continue
        glyphs = [c for c in line["chars"] if c["text"].strip()]
        number = _EQUATION_NUMBER.search(text)
        right = line["x1"] + body_size
        if number:
            # A formula states a relation; a table row ending in "(1.2)" does not.
            digits = len(re.sub(r"\s", "", number[0]))
            if (len(glyphs) <= digits or glyphs[-digits]["x0"] - glyphs[-digits - 1]["x1"] < body_size * 2
                    or not re.search("[=<>\u2264\u2265\u2248\u2260\u2261\u221d\u2192]", text[:number.start()])):
                number = None
            else:
                right = glyphs[-digits]["x0"] - body_size * .5
        if not number and not any(_big_operator(c, line) and c["text"] in _NARY for c in glyphs):
            continue
        members = []
        for step in (-1, 1):
            k, edge = n + step, line
            while 0 <= k < len(body) and k not in joined:
                other = body[k][0]
                near = edge["top"] - other["bottom"] if step < 0 else other["top"] - edge["bottom"]
                if (near > body_size * .6 or other["size"] > body_size * 1.1 or other["x0"] < margin + body_size * 2
                        or other["x1"] > right or _EQUATION_NUMBER.search(body[k][1])
                        or abs(other["baseline"] - line["baseline"]) > body_size * 2.5):
                    break
                members.append(k)
                edge = other
                k += step
        if members:
            joined[n] = _linear_display(line, [body[k][0] for k in members], labels, refs)
            joined.update((k, None) for k in members)
    if not joined:
        return body
    merged = [joined.get(n, item) for n, item in enumerate(body)]
    return [item for item in merged if item is not None]


def _linear_display(main: dict, members: list[dict], labels: dict | None, refs: bool) -> tuple[dict, str]:
    size = main["size"]
    main_chars = sorted(main["chars"], key=lambda c: c["x0"])
    text_glyphs = [c for c in main_chars if c["text"].strip() and abs(c["size"] - size) < size * .05]
    middle = (statistics.median((c["top"] + c["bottom"]) / 2 for c in text_glyphs) if text_glyphs
              else main["baseline"] - size / 2)
    pieces = []  # (x0, x1, text, glued to the left)
    above, below = [], []
    for member in members:
        group: list[dict] = []
        for char in sorted((c for c in member["chars"] if c["text"].strip()), key=lambda c: c["x0"]):
            if group and char["x0"] - group[-1]["x1"] > size * .8:
                above.append(group)
                group = []
            group.append(char)
        if group:
            above.append(group)
    runs, above = above, []
    for group in runs:
        top = max(c["size"] for c in group)
        run = _sub_line({"size": top, "baseline": statistics.median(c["bottom"] for c in group if c["size"] == top)},
                        group)
        run["text"] = _line_text(run).strip()
        centre = (run["top"] + run["bottom"]) / 2
        if centre < middle - size * .25:
            above.append(run)
        elif centre > middle + size * .25:
            below.append(run)
        else:
            pieces.append((run["x0"], run["x1"], run["text"], False))
    # Limits stand over and under ∫, ∑, ∏ or lim.
    operators = [(c["x0"], c["x1"]) for c in main_chars if _big_operator(c, main)]
    words: list[list] = []
    for c in main_chars:
        letter = c["text"].isalpha()
        if letter and words and words[-1][2] and c["x0"] - words[-1][1] < size * .3:
            words[-1][1:] = [c["x1"], words[-1][2] + c["text"]]
        else:
            words.append([c["x0"], c["x1"], c["text"] if letter else ""])
    operators += [(x0, x1) for x0, x1, word in words if word in _LIMIT_WORDS]

    def overlap(run, x0, x1):
        return min(run["x1"], x1) - max(run["x0"], x0) > min(run["x1"] - run["x0"], x1 - x0) * .3

    def atom(text):
        return text if re.fullmatch(r"[\w.\u221e]+", text) else f"({text})"

    for x0, x1 in operators:
        under = next((run for run in below if overlap(run, x0, x1)), None)
        over = next((run for run in above if overlap(run, x0, x1)), None)
        if under or over:
            pieces.append((x1 - .01, x1, (f"_{atom(under['text'])}" if under else "")
                           + (f"^{atom(over['text'])}" if over else ""), True))
            below = [run for run in below if run is not under]
            above = [run for run in above if run is not over]
    # A numerator over a denominator is a fraction.
    for top in list(above):
        partner = max((run for run in below if overlap(run, top["x0"], top["x1"])),
                      key=lambda run: min(run["x1"], top["x1"]) - max(run["x0"], top["x0"]), default=None)
        if partner is not None:
            above.remove(top)
            below.remove(partner)
            pieces.append((min(top["x0"], partner["x0"]), max(top["x1"], partner["x1"]),
                           f"{atom(top['text'])}/{atom(partner['text'])}", False))
    # Anything else raised or lowered right after a symbol is its exponent or index.
    for run in above + below:
        lowered = any(run is other for other in below)
        compact = run["text"].replace(" ", "")
        glued = (any(0 <= run["x0"] - c["x1"] < size * .5 for c in main_chars if c["text"].strip())
                 and (not lowered or all(c in _SUB for c in compact)))
        pieces.append((run["x0"], run["x1"], _script_text(compact, lowered) if glued else run["text"], glued))
    # Interleave the formula's own glyphs with the joined pieces, left to right.
    pieces.sort(key=lambda piece: piece[0])
    ordered, group, k = [], [], 0

    def flush():
        inked = [c for c in group if c["text"].strip()]
        if inked:
            ordered.append((inked[0]["x0"], inked[-1]["x1"],
                            _line_text(_sub_line(main, list(group)), labels, refs), False))
        group.clear()

    for char in main_chars:
        while k < len(pieces) and pieces[k][0] <= char["x0"]:
            flush()
            ordered.append(pieces[k])
            k += 1
        group.append(char)
    flush()
    ordered.extend(pieces[k:])
    text, last = "", 0.0
    for x0, x1, piece, glued in ordered:
        piece = piece.strip()
        if not piece:
            continue
        if (text and not glued and not text.endswith(("(", "[")) and not piece.startswith((")", "]", ",", "."))
                and x0 - last > max(.7, size * .08)):
            text += " "
        text += piece
        last = x1
    every = [main, *members]
    line = {**main, "x0": min(m["x0"] for m in every), "x1": max(m["x1"] for m in every),
            "top": min(m["top"] for m in every), "bottom": max(m["bottom"] for m in every), "display": True}
    return line, plain_text(text)


def _right_to_left_page(body: list[tuple[dict, str]]) -> bool:
    """True when the page's text is mostly Hebrew/Arabic letters."""
    kinds = Counter(_bidi_kind(c) for _, text in body for c in text)
    return kinds["R"] > kinds["L"]


def _mirror_line(line: dict, width: float) -> dict:
    """The line as seen in a mirror: x measured from the right page edge."""
    def flip(item):
        return {**item, "x0": width - item["x1"], "x1": width - item["x0"]}

    return {**flip(line), "chars": [flip(c) for c in line["chars"]]}


def extract_layout(chars: list[dict], width: float, height: float, page: int,
                   separators: list[float | tuple[float, float, float]] | None = None,
                   annotations: list[dict] | None = None,
                   previous_note: dict | None = None, *, narration_only=False,
                   typst_text=False, note_offset=0, spread_part=False,
                   pending_labels: set[str] | None = None,
                   page_leadings: list | tuple = (), boxes: list[dict] | None = None) -> dict:
    """Recover paragraphs and local footnotes from digital PDF characters.

    ``page_leadings`` holds the ``leading`` ([body size, leading]) that
    earlier pages of the document reported, for pages too uniform to show
    their own line spacing. ``boxes`` are opaque dark rectangles on the page
    (applied redactions), see ``_with_boxed_ends``.

    PDF has no semantic footnote objects. Detection uses small bottom-region
    type, note labels and raised body references; all raw geometry remains in
    the ingest artifact for inspection instead of inventing missing content.
    """
    chars = _without_ruby(decode_legacy_cyrillic(readable_glyphs(without_overprints(chars))))
    if not chars:
        return {"blocks": [], "footnotes": [], "text": "", "warnings": []}
    sizes = Counter(round(float(c["size"]), 1) for c in chars if c.get("text", "").strip())
    if not sizes:
        return {"blocks": [], "footnotes": [], "text": "", "warnings": []}
    body_size = sizes.most_common(1)[0][0]
    lines, gutters = _column_lines(chars, width, body_size)
    _even_word_fitted_sizes(lines)
    # A pull quote or margin note beside the body is read on its own.
    aside_chars = [c for line in lines if line.get("aside") for c in line["chars"]]
    lines = [line for line in lines if not line.get("aside")]
    gutter = gutters[0] if gutters else None
    # A parallel text: each column goes on in its own column overleaf.
    parallel = len(gutters) == 1 and _parallel_columns(lines)
    body_size = _prose_size(lines, sizes)
    # Column c lies between the middles of the gutters on either side of it.
    bounds = [float("-inf"), *((a + b) / 2 for a, b in gutters), float("inf")]
    # Rules are (y, x0, x1); plain y values span the page. On two-column
    # pages a column's note rule must not turn the other column into notes.
    rules = [(float(r), float("-inf"), float("inf"), False) if isinstance(r, (int, float))
             else (float(r[0]), float(r[1]), float(r[2]), len(r) > 3 and bool(r[3])) for r in separators or []]

    def column_rules(column, continued=False):
        """Note rules of a column; text-wide continuation rules only on request."""
        return [y for y, x0, x1, wide in rules if (continued or not wide)
                and (column is None or (x0 < bounds[column + 1] and x1 > bounds[column]))]

    if typst_text:
        # Typst can map both literal and discretionary hyphens to the same
        # glyph (U+00AD or ASCII "-", depending on which appeared first).
        # Only the very last glyph of a line is a wrap. A Czech compound
        # split at its hyphen repeats it at the start of the next line.
        for line in lines:
            glyphs = line["chars"]
            for glyph in glyphs[:-1]:
                if glyph["text"] == "\u00ad":
                    glyph["text"] = "-"
            if len(glyphs) > 1 and glyphs[-1]["text"] == "-" and glyphs[-2]["text"].isalpha():
                glyphs[-1]["text"] = "\u00ad"
    definitions = {}
    for annotation in annotations or []:
        if not annotation.get("footnote_id"):
            continue
        # Link rectangles include font padding. With closely spaced notes,
        # the second rectangle can graze the preceding line by a fraction of
        # a point. Match the label and nearest baseline, never first overlap.
        candidates = [n for n, line in enumerate(lines) if n not in definitions
                      and line["top"] < annotation["bottom"] and line["bottom"] > annotation["top"]
                      and line["x0"] <= annotation["x1"] and line["x1"] >= annotation["x0"]]
        if candidates:
            label = annotation.get("footnote_label", "")
            center = annotation["top"] + annotation["bottom"]
            best = min(candidates, key=lambda n: (not _line_text(lines[n]).startswith(label),
                       abs(lines[n]["top"] + lines[n]["bottom"] - center)))
            definitions[best] = annotation
    reference_bottom = min([y for y, _, _, wide in rules if not wide] or [height * .58])
    raised_labels = {label for line in lines if line["bottom"] < reference_bottom
                     for _, label in _raised_runs(line) if re.fullmatch(r"[A-Za-z]{1,8}", label)}
    # Labels of earlier pages' raised markers that had no note there: their
    # notes (endnotes) start lines here although no marker on this page cites them.
    raised_labels |= set(pending_labels or ())
    separator_of: dict = {}
    own_separator_of: dict = {}
    own_confirmed_of: dict = {}
    continuation_of: dict = {}
    # A rule some note text hangs from (a linked note, a note start or a
    # continuation right under it), not just any short rule low on the page
    # (the rule between two documents of a gazette above the next heading).
    confirmed_of: dict = {}
    for column in sorted({line.get("column") for line in lines}, key=lambda c: -1 if c is None else c):
        members = [n for n, line in enumerate(lines) if line.get("column") == column]
        member_set = set(members)
        column_separators = column_rules(column)
        first_definition = min((lines[n]["top"] for n in definitions if n in member_set), default=height)
        candidates = [y for y in column_separators if y < first_definition and first_definition - y < 35]
        separator = max(candidates) if candidates else min((y for y in column_separators if y > height * .45),
                                                           default=height)
        confirmed = bool(candidates)
        if not member_set.intersection(definitions):
            for y in sorted(column_separators):
                following = next((lines[n] for n in members if lines[n]["top"] > y), None)
                if following and following["top"] - y < 25 and _original_note_start(following, None, raised_labels):
                    separator = y
                    confirmed = True
                    break
        own_separator_of[column] = separator
        own_confirmed_of[column] = confirmed
        continuation_region = False
        unfinished = previous_note is not None and not re.search(
            r"[.!?][”\"\u2019)\]]?$", previous_note.get("text", "").rstrip())
        # Word's text-wide continuation rule sits low on the page, above the
        # rest of a note that broke off mid-sentence.
        wide_rules = [y for y in set(column_rules(column, continued=True)) - set(column_separators)
                      if y > height * .5 and unfinished]
        if previous_note and (column_separators or wide_rules):
            for y in sorted({*column_separators, *wide_rules}):
                following = next((lines[n] for n in members if lines[n]["top"] > y), None)
                if not (following and following["top"] - y < 25 and
                        abs(following["size"] - previous_note.get("font_size", 0)) < 1.5):
                    continue
                # Text set like the text above the rule (a table's rows under
                # its header rule, the body after a section rule) goes on a
                # note only if the note broke off mid-sentence; so does a
                # framed figure or table that opens the column.
                above = Counter(round(float(c["size"]), 1) for n in members if lines[n]["bottom"] <= y
                                for c in lines[n]["chars"] if c.get("text", "").strip())
                if not unfinished and (not above or abs(following["size"] - above.most_common(1)[0][0]) < .5):
                    continue
                separator = min(separator, y)
                continuation_region = True
                break
        separator_of[column] = separator
        continuation_of[column] = continuation_region
        confirmed_of[column] = confirmed or continuation_region
    body_chars = [c for line in lines if line["bottom"] < separator_of[line.get("column")] for c in line["chars"]]
    if body_chars:
        body_size = _prose_size([line for line in lines if line["bottom"] < separator_of[line.get("column")]],
                                Counter(round(float(c["size"]), 1) for c in body_chars))
    # Raised markers of the body text, numeric ones included.
    body_marks = {label for line in lines if line["bottom"] < reference_bottom for _, label in _raised_runs(line)}
    # Notes stand at the foot of their column. Numbered or starred lines
    # with lines of prose at least the body's size below them in the same
    # column (a list or table rows under a table's rule, then its caption; a
    # framed example under a "continued" note) are body text: read the page
    # again without taking them for notes.
    def prose_below(last):
        return sum(m not in note_lines and other.get("column") == lines[last].get("column")
                   and other["top"] >= lines[last]["bottom"] and other["size"] >= body_size * .95
                   and not is_folio(_line_text(other)) for m, other in enumerate(lines)) >= 2

    barred: set[int] = set()
    while True:
        footnotes: list[dict] = []
        spans: list[list[int]] = []  # first and last line of each note
        note_lines: set[int] = set()
        current = None
        continuations = []
        continued_lines: list[list[int]] = []
        active_continuation = None
        for n, line in enumerate(lines):
            text = _line_text(line)
            separator = separator_of[line.get("column")]
            continuation_region = continuation_of[line.get("column")]
            small = line["size"] < body_size * .92
            in_region = line["top"] > height * .58 or line["top"] > separator
            # Type larger than the body is a heading ("4 Experiment and
            # Evaluation" low in a column), never a note.
            # Body-size type below a rule starts notes only under a note rule.
            match = (_original_note_start(line, definitions.get(n), raised_labels)
                     if n in definitions or (n not in barred and line["size"] <= body_size * 1.05 and in_region
                                             and (small or (line["top"] > separator
                                                            and confirmed_of[line.get("column")])))
                     else None)
            if (match and n not in definitions and match[0] not in body_marks
                    and _continues_sentence_above(lines, n, note_lines, separator)):
                match = None  # "48 (1941), 436–452." wrapped from a reference entry
            elif (match and n not in definitions and current and match[0].isdigit() and current["label"].isdigit()
                  and int(match[0]) <= int(current["label"]) and _continues_sentence_above(lines, n, set(), separator)):
                # Notes count up: "10 seconds." under note 13's open "... for
                # more than" wraps that note, it is no second note 10.
                match = None
            elif (match and n not in definitions and match[0] in ("§", "¶") and match[0] not in body_marks
                  and match[1][:1].isdigit()):
                match = None  # "§ 39.13 [Amended]": a section heading, no § note
            if match:
                ident = (definitions[n]["footnote_id"] if n in definitions
                         else footnote_id(page, note_offset + len(footnotes) + 1))
                current = {"id": ident, "label": match[0], "font_size": line["size"],
                           "text": match[1].strip(), "source_page": page}
                footnotes.append(current)
                spans.append([n, n])
                note_lines.add(n)
                active_continuation = None
            elif (current and in_region and abs(line["size"] - current["font_size"]) < 2 and not is_folio(text)
                  # Prose of the body's size does not go on a note set smaller,
                  # nor does the next column's prose beside a table note.
                  and not (current["font_size"] < body_size * .92 and line["size"] >= body_size * .97)
                  and line["x0"] < lines[spans[-1][0]]["x1"] and line["x1"] > lines[spans[-1][0]]["x0"]):
                current["text"] = _join_lines([current["text"], text], typst_text=typst_text)
                spans[-1][1] = n
                note_lines.add(n)
            elif (continuation_region and not footnotes and line["top"] > separator
                  and abs(line["size"] - previous_note.get("font_size", 0)) < 1.5
                  and not is_folio(text)):
                if active_continuation is None:
                    active_continuation = {"id": previous_note["id"], "text": text, "source_page": page}
                    continuations.append(active_continuation)
                    continued_lines.append([n, n])
                else:
                    active_continuation["text"] = _join_lines([active_continuation["text"], text],
                                                              typst_text=typst_text)
                    continued_lines[-1][1] = n
                note_lines.add(n)
            else:
                current = None
        stranded = {first for first, last in spans if first not in definitions and prose_below(last)}
        unfounded = {lines[first].get("column") for first, last in continued_lines if prose_below(last)}
        if not stranded and not unfounded:
            break
        barred |= stranded
        for column in unfounded:
            separator_of[column] = own_separator_of[column]
            confirmed_of[column] = own_confirmed_of[column]
            continuation_of[column] = False
    plain_marked = []  # symbol notes cited by a baseline "*" glued to a word
    if not narration_only:
        # A note nothing on the page cites, by a raised marker or a label
        # glued to a word ("reference1.", "income*"), is printed text under a
        # box or table rule: worksheet lines ("1. Enter ... 1."), table rows.
        # It stays where it stands in the body; no vision call can anchor it.
        # A raised run may cite several notes ("Genkin6,9": affiliation 6, note 9).
        line_marks = [{part for start, label in _raised_runs(line)
                       if start and _glued_mark(line["chars"][start - 1], line["chars"][start])
                       for part in re.split(r"[,;]", label) if part}
                      for line in lines]
        line_texts = [re.sub(r"\(cid:\d+\)", " ", _line_text(line)) for line in lines]
        counts = Counter(note["label"] for note in footnotes)
        # Labels a link annotation may cite (see the marker links below).
        linked_labels = {str(a.get("note_label") or a.get("contents") or "").strip().removeprefix("Footnote ")
                         for a in annotations or [] if not a.get("uri") and not a.get("footnote_id")}
        note_of = {n: note["id"] for note, (first, last) in zip(footnotes, spans)
                   for n in range(first, last + 1) if n in note_lines}
        bogus = set()
        for note in footnotes:
            label = note["label"]
            if (label in (pending_labels or ()) or label in linked_labels
                    or any(note_of.get(n) == note["id"] for n in definitions)):
                continue
            others = [n for n in range(len(lines)) if note_of.get(n) != note["id"]]
            if any(label in line_marks[n] for n in others):
                continue
            symbol = not label[0].isalnum()
            glued = re.compile(_plain_mark(label) if symbol else r"(?:(?<=[^\W\d_])|(?<=[^\W\d_][.,;:!?)\]”’\"]))"
                               + re.escape(label) + r"(?!\w)")
            if not any(glued.search(line_texts[n]) for n in others):
                bogus.add(note["id"])
            elif symbol:
                # An asterisk set on the baseline after the word it marks: the
                # page's one note so labelled is cited there. A note closed by
                # a rule under it, or one of several so labelled (one under
                # each table), is a table's note printed inside its box.
                own = [lines[n] for n in note_of if note_of[n] == note["id"]]
                bottom = max(line["bottom"] for line in own)
                boxed = any(0 <= y - bottom <= 2 * note["font_size"] and x0 < max(line["x1"] for line in own)
                            and x1 > min(line["x0"] for line in own) for y, x0, x1, _ in rules)
                if counts[label] == 1 and not boxed:
                    plain_marked.append(note)
                else:
                    bogus.add(note["id"])
        if bogus:
            linked = {annotation["footnote_id"] for annotation in definitions.values()}
            footnotes = [note for note in footnotes if note["id"] not in bogus]
            note_lines -= {n for n, ident in note_of.items() if ident in bogus}
            for k, note in enumerate(footnotes):
                if note["id"] not in linked:
                    note["id"] = footnote_id(page, note_offset + k + 1)
    # A bare printed number cannot disambiguate two restarted sequences.
    counts = Counter(note["label"] for note in footnotes)
    labels = {note["label"]: note["id"] for note in footnotes if counts[note["label"]] == 1}
    # OpenType superscript glyphs may retain the body's nominal font size and
    # baseline in PDF. Internal PDF links identify these markers precisely.
    note_top = min((lines[n]["top"] for n in note_lines), default=height)
    for annotation in annotations or []:
        if annotation.get("uri") or annotation.get("footnote_id"):
            continue
        contents = str(annotation.get("contents") or "").strip()
        label = annotation.get("note_label") or next((label for label in labels if contents in (label, f"Footnote {label}")), None)
        if not annotation.get("note_id") and annotation["top"] >= note_top:
            continue
        if not label:
            continue
        for n, line in enumerate(lines):
            if n in note_lines:
                continue
            for char in line["chars"]:
                if (char["x0"] >= annotation["x0"] - .3 and char["x1"] <= annotation["x1"] + .3
                        and char["top"] < annotation["bottom"] and char["bottom"] > annotation["top"]):
                    char["note_label"] = label
                    if annotation.get("note_id"):
                        char["note_id"] = annotation["note_id"]
    body = [(line, _line_text(line, labels, refs=pending_labels is not None))
            for n, line in enumerate(lines) if n not in note_lines]
    body = _with_boxed_ends(_display_equations(body, body_size, labels, pending_labels is not None), boxes or [])
    mirrored = gutter is None and _right_to_left_page(body)
    if mirrored:
        # Hebrew/Arabic paragraphs start with an indent at the RIGHT edge and
        # end with a short line whose free space is on the LEFT. Judge
        # indents, short last lines and insets on the page seen in a mirror
        # (lines are already in reading order); block boxes are mirrored back.
        body = [(_mirror_line(line, width), text) for line, text in body]
    gaps = [b[0]["baseline"] - a[0]["baseline"] for a, b in zip(body, body[1:])
            if 0 < b[0]["baseline"] - a[0]["baseline"] < body_size * 2]
    # Paragraph gaps can outnumber wrapped lines on dialogue-heavy pages.
    # Estimate regular leading from the lower cluster, ignoring isolated
    # unusually tight lines near a heading or figure.
    normal_gaps = sorted(gap for gap in gaps if gap >= .95 * body_size)
    leading = (normal_gaps[len(normal_gaps) // 4] if len(normal_gaps) >= 4
               else statistics.median(gaps) if gaps else body_size * 1.3)
    measured = [body_size, leading] if len(normal_gaps) >= 4 else None
    leading = _document_leading(leading, body_size, page_leadings)
    # Centred display formulas say nothing about the text margin.
    left_margin = statistics.median([line["x0"] for line, _ in body if not line.get("display")]
                                    or [line["x0"] for line, _ in body]) if body else 0
    if narration_only:
        # A centered heading, figure caption and folio can outnumber the
        # wrapped lines, pulling the median past the first-line indent.
        body_starts = sorted(line["x0"] for line, _ in body
                             if abs(line["size"] - body_size) < .05 * body_size
                             and line["x0"] < .35 * width)
        if body_starts:
            left_margin = body_starts[(len(body_starts) - 1) // 4]
    margins = {None: left_margin}
    right_edges = {}
    if gutter:
        # Each column has its own margin. Full-width bands (abstract, a
        # centered title) use their lower quartile, ignoring centered lines.
        for column in (None, *range(len(gutters) + 1)):
            starts = sorted(line["x0"] for line, _ in body if line.get("column") == column)
            if starts:
                margins[column] = (starts[(len(starts) - 1) // 4] if column is None
                                   else statistics.median(starts))
                right_edges[column] = statistics.median(line["x1"] for line, _ in body
                                                        if line.get("column") == column)
    # Width a heading line may fill: the widest text on the page, but never
    # less than an ordinary text frame (a title page holds only short lines).
    frame = max([width * .7, *(line["x1"] - line["x0"] for line, _ in body)])
    hanging = _hanging_indents(body, body_size, leading)
    # A bibliography or glossary set in smaller type below the prose:
    # body index -> the edge its entries start at.
    small_hanging = {}
    for size in sorted({round(line["size"], 1) for line, _ in body if line["size"] <= body_size * .9}):
        for column, edge in _hanging_indents(body, size, leading).items():
            small_hanging.update((n, edge) for n, (line, _) in enumerate(body)
                                 if line.get("column") == column and abs(line["size"] - size) < size * .10)
    insets = {n: inset for n, inset in _inset_blocks(body, margins, right_edges, body_size, leading).items()
              if body[n][0].get("column") not in hanging and n not in small_hanging}
    table_rows = _table_rows(body)
    furniture, more, continued_cue = _page_furniture(body)
    furniture |= _guide_words(body, height, body_size)
    hard_breaks = _hard_breaks(body, leading, width)
    # Screenplay pagination and dual dialogue read side by side are no verse.
    verse = ({} if narration_only or gutter is not None
             else _verse_lines(body, body_size, leading,
                               table_rows | furniture | {n for n, (line, _) in enumerate(body) if "restart" in line}))
    verse_runs: dict[int, int] = {}  # block index -> verse run
    blocks: list[dict] = []
    previous = previous_text = None
    previous_inset = None
    opens_indented, indented_starts = None, 0
    # The measure's right edge: most body lines of justified prose reach it.
    prose_ends = sorted(line["x1"] for line, _ in body
                        if abs(line["size"] - body_size) < body_size * .1 and not line.get("display"))
    page_right = prose_ends[int(len(prose_ends) * .8)] if len(prose_ends) >= 4 else None

    def full(line):
        """The line runs to the right edge of its column's measure."""
        right = right_edges.get(line.get("column"), page_right)
        # A line of one unbroken run cannot be justified: it may stop up
        # to a character short of the edge.
        return right is not None and line["x1"] >= right - body_size

    wrapped_ends: list[tuple] = []  # (column, x1) of lines a paragraph wrapped after

    def ends_full(line):
        """Whether the page's last line may stop short only for want of room.

        Ragged-right text wraps lines well short of the edge; a last line
        that stops no shorter than most wrapped lines did may go on overleaf.
        """
        right = right_edges.get(line.get("column"), page_right)
        slack = sorted(right - x1 for column, x1 in wrapped_ends if column == line.get("column")) if right else []
        return full(line) or len(slack) >= 6 and right - line["x1"] <= slack[int(len(slack) * .9)]

    column_sizes = {}  # the type size of each column's text
    for column in {line.get("column") for line, _ in body}:
        counts = Counter(round(float(c["size"]), 1) for line, _ in body if line.get("column") == column
                         for c in line["chars"] if c["text"].strip())
        if counts:
            column_sizes[column] = counts.most_common(1)[0][0]
    indents = False  # a paragraph here starts with a first-line indent
    last_prose = None  # the last line of prose on the page
    current = None
    frozen: set[int] = set()  # blocks whose bbox stays on their first column
    column_line = column_block = None  # last line of column text and its block
    for n, (line, text) in enumerate(body):
        if n in furniture:
            continue
        # Only isolated page numbers in the outer margin are safe to drop.
        if is_folio(text) and (line["top"] < height * .045 or line["bottom"] > height * .95
                               or _isolated_folio(body, n, height, leading, body_size)):
            continue
        if _SCRIPT_FOLIO.fullmatch(text.strip()) and (line["top"] < height * .045 or line["bottom"] > height * .95):
            continue
        # "- 7 -" and "第 7 页" are never prose: in the outer eighth of the
        # page they are folios, however close the full text block sits.
        if _DECORATED_FOLIO.fullmatch(text.strip()) and (line["top"] > height * .875 or line["bottom"] < height * .125):
            continue
        # A pocket book's folio can sit higher: the last line on the page,
        # well clear of the text block, no larger than body type.
        if (is_folio(text) and n == len(body) - 1
                and line["top"] > height * .85 and line["size"] <= body_size * 1.05
                and (not n or line["top"] - body[n - 1][0]["bottom"] > leading * 1.2)):
            continue
        if n in verse:
            last_prose = None
            # A verse line stays a line of its own within its stanza.
            run, indent, centre = verse[n]
            if blocks and verse_runs.get(current) == run:
                block = blocks[current]
                block["text"] += "\n" + text.strip()
                block["verse"].append(indent)
                block["bbox"] = [min(block["bbox"][0], line["x0"]), block["bbox"][1],
                                 max(block["bbox"][2], line["x1"]), line["bottom"]]
            else:
                blocks.append({"type": "paragraph", "text": text.strip(), "verse": [indent],
                               "bbox": [line["x0"], line["top"], line["x1"], line["bottom"]]})
                if gutter is not None and line.get("column") is not None:
                    blocks[-1]["column"] = line["column"]
                if centre:
                    blocks[-1]["centred"] = True
                current = len(blocks) - 1
                verse_runs[current] = run
            previous, previous_text, previous_inset = line, text, insets.get(n)
            continue
        heading = line["size"] >= body_size * 1.24 and len(text) < 150
        gap = line["baseline"] - previous["baseline"] if previous else leading * 2
        column = line.get("column")
        # Chinese and Japanese indent with ideographic spaces (U+3000), which
        # PDFs draw as glyphs with a box at the margin: measure the ink.
        start = min((c["x0"] for c in line["chars"] if c["text"].strip()), default=line["x0"])
        if line.get("boxed"):
            start = min(start, line["x0"])
        indented = start > line.get("measure", (margins.get(column, left_margin),))[0] + body_size * .65
        inset = insets.get(n)
        # A block quote is its own block; inside it a line continues the
        # paragraph when it starts at the block's edge below a full line.
        boundary = bool(previous) and (inset or (None,))[0] != (previous_inset or (None,))[0]
        if inset and not boundary:
            indented = line["x0"] > inset[1] + body_size * .65
            # The page's first line (a framed listing heading the page) has
            # nothing above it to continue.
            boundary = previous is not None and previous["x1"] < inset[2] - 1
        if (indented and previous and previous_text and text[:1].isalpha() and text[:1].islower()
                and not previous_text.rstrip().endswith((".", "!", "?", ":", ";"))
                and abs(line["size"] - previous["size"]) < body_size * .10
                and (abs(line["x0"] + line["x1"] - previous["x0"] - previous["x1"]) < body_size
                     or abs(line["x0"] - previous["x0"]) < body_size * .15)):
            # The wrapped line of a centred caption or dedication shares the
            # previous line's midpoint, and that of an indented block quote
            # its left edge; neither is a first-line indent.
            indented = False
        if column in hanging or n in small_hanging:
            # An entry starts at the column edge; its wrapped lines are indented.
            indented = line["x0"] < hanging.get(column, small_hanging.get(n)) + body_size * .65
        resized = previous and abs(line["size"] - previous["size"]) >= body_size * .10 - .01
        # On two-column pages a full-width caption or footer interrupts the
        # columns without ending the paragraph that flows around it.
        floating = (gutter is not None and column is None and not heading
                    and abs(line["size"] - body_size) >= body_size * .10 - .01)
        resumes = column is not None and previous is not None and column_line is not None and (
            (previous.get("column") is None and len(blocks) > column_block + 1
             and all(block.get("float") for block in blocks[column_block + 1:]))
            or previous.get("column") not in (None, column))
        if resumes:
            # Continue at the top of the next column, or below the float,
            # unless the line is indented or the previous column ended short.
            ended = (column not in hanging and
                     column_line["x1"] < right_edges.get(column_line["column"], column_line["x1"]) - body_size * 2.5)
            new = (parallel or heading or blocks[column_block]["type"] == "heading" or indented or ended
                   or abs(line["size"] - column_line["size"]) >= body_size * .10 - .01
                   # A sidebar set in its own type size is no continuation.
                   or abs(column_sizes.get(column, body_size) - column_sizes.get(column_line["column"], body_size))
                   >= body_size * .10 - .01)
            if not new:
                current = column_block
                frozen.add(current)
        else:
            # A wrapped title continues the previous heading line. A short
            # label ("CHAPTER ONE", "Part II") stays its own heading.
            title_line = (heading and previous and blocks and blocks[current]["type"] == "heading"
                          and abs(line["size"] - previous["size"]) < line["size"] * .05
                          and 0 < gap <= line["size"] * 1.5
                          and (len(blocks[current]["text"].split()) >= 4
                               # A shorter title ("The Lighthouse Keeper's" /
                               # "Daughter") wraps only for lack of room.
                               or (len(blocks[current]["text"].split()) >= 2
                                   and not _HEADING_LABEL.fullmatch(blocks[current]["text"].strip())
                                   and not _HEADING_LABEL.fullmatch(text.strip())
                                   and _wrapped_title(previous, line, frame)))
                          and not blocks[current]["text"].rstrip().endswith((".", "!", "?")))
            new = not title_line and (
                not blocks or heading or blocks[current]["type"] == "heading" or current in verse_runs
                or gap > leading * 1.4 or (indented and gap >= leading * .8)
                # Caption and body may be separated by only one line of leading.
                or resized or boundary or line.get("display") or previous.get("display")
                # A table row is a line of its own; so is the line after the
                # table unless it continues a wrapped cell in lower case.
                or n in table_rows or (n - 1 in table_rows and not text[:1].islower())
                # A line that ended although the next word would have fitted
                # (in a hanging layout only the column edge starts an entry).
                or (n in hard_breaks and column not in hanging and n not in small_hanging) or line.get("restart"))
        if new:
            if not heading:
                if not blocks:
                    opens_indented = indented
                elif indented and gap <= leading * 1.4:
                    indented_starts += 1
                indents = indents or (indented and not inset and full(line))
            blocks.append({"type": "heading" if heading else "paragraph", "text": text,
                           "bbox": [line["x0"], line["top"], line["x1"], line["bottom"]]})
            if floating:
                blocks[-1]["float"] = True
            if gutter is not None and column is not None:
                blocks[-1]["column"] = column
            if n == continued_cue:
                blocks[-1]["continued"] = True
            current = len(blocks) - 1
        else:
            if not heading and abs(previous["size"] - body_size) < body_size * .1:
                wrapped_ends.append((previous.get("column"), previous["x1"]))
            block = blocks[current]
            block.pop("continued", None)  # only a cue alone repeats the speaker
            if (typst_text and text.startswith("—")
                    and not previous["chars"][-1]["text"].isspace()):
                block["text"] += text
            elif full(previous) and token_break(block["text"], text, whole_line=" " not in previous_text.strip()):
                block["text"] += text  # a URL or digest wrapped without a hyphen
            else:
                block["text"] = _join_lines([block["text"], text], typst_text=typst_text)
            if current not in frozen:
                block["bbox"][2] = max(block["bbox"][2], line["x1"])
                block["bbox"][3] = line["bottom"]
        previous, previous_text, previous_inset = line, text, inset
        last_prose = None if heading else line
        if column is not None:
            column_line, column_block = line, current
    if mirrored:
        for block in blocks:
            x0, top, x1, bottom = block["bbox"]
            block["bbox"] = [width - x1, top, width - x0, bottom]
    if aside_chars:
        aside = extract_layout(aside_chars, width, height, page, narration_only=narration_only,
                               typst_text=typst_text)
        for block in aside["blocks"] + [{"type": "paragraph", "text": f"{note['label']} {note['text']}",
                                         "bbox": [0, height, 0, height]} for note in aside["footnotes"]]:
            # It follows the paragraph beside it, which stays whole; a float
            # never takes the text continued from or onto another page.
            block.update(type="paragraph", float=True, aside=True)
            at = max((k + 1 for k, other in enumerate(blocks) if other["bbox"][1] <= block["bbox"][1]), default=0)
            blocks.insert(at, block)
        warnings_aside = aside["warnings"]
    else:
        warnings_aside = []
    for note in plain_marked:
        # The first asterisk glued to a word cites it; later ones stay printed.
        block = next((b for b in blocks if re.search(_plain_mark(note["label"]), b["text"])), None)
        if block is not None:
            block["text"] = re.sub(_plain_mark(note["label"]), f"[[FN:{note['id']}]]", block["text"], count=1)
    text = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in blocks)
    anchored = set(note_tokens(text))
    semantic_definitions = {annotation["footnote_id"] for annotation in annotations or [] if annotation.get("footnote_id")}
    # A note cited only by an earlier page's raised marker is an endnote;
    # ingest links it to that marker once every page is read.
    warnings = [f"Footnote {note['label']} on source page {page} has no confident body anchor."
                for note in footnotes if note["id"] not in anchored and note["id"] not in semantic_definitions
                and note["label"] not in (pending_labels or ())] + warnings_aside
    external = sorted({annotation["note_id"] for annotation in annotations or [] if annotation.get("note_id")})
    result = {"blocks": blocks, "footnotes": footnotes, "text": text, "warnings": warnings,
              "footnote_continuations": continuations, "external_footnotes": external}
    if more:
        result["more"] = True  # the last speech goes on overleaf
    if parallel:
        result["parallel"] = True  # two languages side by side, one per column
    if last_prose is not None and ends_full(last_prose) and blocks and blocks[-1]["type"] == "paragraph":
        # The page stops in a full line: a paragraph or a token may go on.
        result["ends_full"] = True
        result["ends_run"] = " " not in previous_text.strip()
    if opens_indented is False:
        result["opens_flush"] = True
    if indents:
        result["indents"] = True
    if spread_part or opens_indented is False and indented_starts > 0:
        # An unindented opening line on a page that indents its paragraphs
        # continues the paragraph from the facing (or previous) book page.
        result["opens_unindented"] = opens_indented is False and indented_starts > 0
    if measured:
        result["leading"] = measured
    return result


def _document_leading(leading: float, body_size: float, page_leadings) -> float:
    """The book's line spacing when this page's own estimate is a paragraph gap.

    A page of one-line paragraphs (a list of decisions, Word's "Distributed"
    lines that never end short) separated only by space-after steps every
    baseline by the paragraph gap, so the page alone takes that gap for its
    leading and fuses the paragraphs. Earlier pages set in the same size
    show the real leading.
    """
    same = sorted(float(lead) for size, lead in page_leadings[-64:]
                  if abs(float(size) - body_size) < body_size * .05)
    if len(same) < 2:
        return leading
    usual = same[len(same) // 2]  # the upper median: never the tightest page
    return usual if leading > usual * 1.3 else leading
