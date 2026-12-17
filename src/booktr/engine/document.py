"""Geometry-aware book interchange data, independent of translation providers.

Assets and note bodies have stable IDs. Only prose changes during translation;
note anchors remain opaque tokens until the renderer resolves them.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter

SCHEMA_VERSION = 2
NOTE_TOKEN = re.compile(r"\[\[FN:([\w.-]+)\]\]")
_NOTE_START = re.compile(r"^(\d{1,3}|[*†‡§]+)(?:[.)]?\s+|(?=[A-Za-zÀ-ž]))(.+)$")


def note_tokens(text: str) -> list[str]:
    return NOTE_TOKEN.findall(text)


def footnote_id(page: int, number: int) -> str:
    return f"fn-p{page:04d}-{number:03d}"


def _lines(chars: list[dict]) -> list[dict]:
    """Group baselines before small superscripts, preserving positioned markers."""
    lines: list[dict] = []
    for char in sorted(chars, key=lambda c: (-float(c["size"]), c["top"], c["x0"])):
        if not char.get("text") or char["text"] in ("\r", "\n", "\t"):
            continue
        size = float(char["size"])
        matches = [line for line in lines if (
            abs(char["bottom"] - line["baseline"]) <= max(1.8, size * 0.22)
            or (size < line["size"] * .85
                and char["bottom"] >= line["top"]
                and char["top"] <= line["baseline"] - line["size"] * .25)
        )]
        if matches:
            line = min(matches, key=lambda line: abs(char["bottom"] - line["baseline"]))
            line["chars"].append(char)
            line["top"] = min(line["top"], char["top"])
            line["bottom"] = max(line["bottom"], char["bottom"])
        else:
            lines.append({"chars": [char], "baseline": char["bottom"], "size": size,
                          "top": char["top"], "bottom": char["bottom"]})
    for line in lines:
        line["chars"].sort(key=lambda c: c["x0"])
        line["x0"] = min(c["x0"] for c in line["chars"])
        line["x1"] = max(c["x1"] for c in line["chars"])
    return sorted(lines, key=lambda line: (line["top"], line["x0"]))


def _column_gutter(lines: list[dict], width: float, body_size: float) -> tuple[float, float] | None:
    """Return the x-range of a two-column gutter, or None for single-column pages.

    Justified columns often share one baseline grid, so a baseline line can
    contain both columns. A gutter is a central vertical strip that most
    lines do not touch, with column text reaching it from both sides.
    """
    rows = [[(c["x0"], c["x1"]) for c in line["chars"] if c["text"].strip()] for line in lines]
    rows = [row for row in rows if row]
    if len(rows) < 8 or width <= 0:
        return None
    strip = max(6.0, body_size * .8)
    best = None
    x = width * .3
    while x + strip <= width * .7:
        crossing = sum(any(a < x + strip and b > x for a, b in row) for row in rows)
        if best is None or crossing < best[0] or (
                crossing == best[0] and abs(x + strip / 2 - width / 2) < abs(best[1] + strip / 2 - width / 2)):
            best = (crossing, x)
        x += 1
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
    return x, x + strip


def _column_lines(chars: list[dict], width: float,
                  body_size: float) -> tuple[list[dict], tuple[float, float] | None]:
    """Build lines in reading order, column by column on two-column pages.

    Full-width lines (title, abstract, spanning captions) divide the page into
    bands; within each band the left column is read before the right one.
    """
    lines = _lines(chars)
    gutter = _column_gutter(lines, width, body_size)
    if gutter is None:
        return lines, None
    spanning, left, right = [], [], []
    for line in lines:
        if any(c["text"].strip() and c["x0"] < gutter[1] and c["x1"] > gutter[0] for c in line["chars"]):
            spanning.extend(line["chars"])
            continue
        middle = (gutter[0] + gutter[1]) / 2
        for char in line["chars"]:
            (left if (char["x0"] + char["x1"]) / 2 < middle else right).append(char)
    ordered = []
    for column, group in ((None, spanning), (0, left), (1, right)):
        for line in _lines(group):
            line["column"] = column
            ordered.append(line)
    tops = sorted(line["top"] for line in ordered if line["column"] is None)

    def order(line):
        if line["column"] is None:
            return (tops.index(line["top"]), 2, line["top"], line["x0"])
        band = sum(top < line["top"] for top in tops)
        return (band, line["column"], line["top"], line["x0"])

    return sorted(ordered, key=order), gutter


def _line_text(line: dict, labels: dict[str, str] | None = None) -> str:
    parts: list[str] = []
    chars = line["chars"]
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
        if raised and (labels or char.get("note_id")):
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
        if (previous and not previous["text"].isspace() and not char["text"].isspace()
                and char["x0"] - previous["x1"] > max(.7, line["size"] * .08)):
            parts.append(" ")
        parts.append(char["text"])
        previous = char
        i += 1
    text = "".join(parts).strip()
    if labels:
        for label, ident in labels.items():
            text = text.replace(f"[{label}]", f"[[FN:{ident}]]")
    return text


def _join_lines(lines: list[str], *, typst_text=False) -> str:
    text = ""
    for line in lines:
        if text.endswith("\u00ad") or (not typst_text and text.endswith("-") and line[:1].islower()):
            text = text[:-1] + line
        else:
            text += (" " if text else "") + line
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


def margin_key(text: str) -> str:
    key = re.sub(r"\d+", "#", re.sub(r"\s+", " ", text.strip())).casefold()
    # Facing pages print the folio at alternating ends of the same header.
    return re.sub(r"^# (?=.*\D)|(?<=\D) #$", "", key)


def without_running_margins(chars: list[dict], height: float,
                            repeated: set[str]) -> list[dict]:
    if not repeated:
        return chars
    lines = _lines(chars)
    sizes = Counter(round(float(c["size"]), 1) for c in chars if c.get("text", "").strip())
    body_size = sizes.most_common(1)[0][0] if sizes else 0
    omitted = set()
    for line in lines:
        in_margin = line["bottom"] < height * .085 or line["top"] > height * .94
        if in_margin and line["size"] <= body_size * 1.1 and margin_key(_line_text(line)) in repeated:
            omitted.update(id(char) for char in line["chars"])
    return [char for char in chars if id(char) not in omitted]


def extract_layout(chars: list[dict], width: float, height: float, page: int,
                   separators: list[float] | None = None,
                   annotations: list[dict] | None = None,
                   previous_note: dict | None = None, *, narration_only=False,
                   typst_text=False) -> dict:
    """Recover paragraphs and local footnotes from digital PDF characters.

    PDF has no semantic footnote objects. Detection uses small bottom-region
    type, note labels and raised body references; all raw geometry remains in
    the ingest artifact for inspection instead of inventing missing content.
    """
    if not chars:
        return {"blocks": [], "footnotes": [], "text": "", "warnings": []}
    sizes = Counter(round(float(c["size"]), 1) for c in chars if c.get("text", "").strip())
    if not sizes:
        return {"blocks": [], "footnotes": [], "text": "", "warnings": []}
    body_size = sizes.most_common(1)[0][0]
    lines, gutter = _column_lines(chars, width, body_size)
    middle = (gutter[0] + gutter[1]) / 2 if gutter else None
    # Rules are (y, x0, x1); plain y values span the page. On two-column
    # pages a column's note rule must not turn the other column into notes.
    rules = [(float(r), float("-inf"), float("inf")) if isinstance(r, (int, float))
             else (float(r[0]), float(r[1]), float(r[2])) for r in separators or []]

    def column_rules(column):
        if middle is None or column is None:
            return [y for y, _, _ in rules]
        return [y for y, x0, x1 in rules if (x0 < middle if column == 0 else x1 > middle)]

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
    reference_bottom = min([y for y, _, _ in rules] or [height * .58])
    raised_labels = {label for line in lines if line["bottom"] < reference_bottom
                     for _, label in _raised_runs(line) if re.fullmatch(r"[A-Za-z]{1,8}", label)}
    separator_of: dict = {}
    continuation_of: dict = {}
    for column in sorted({line.get("column") for line in lines}, key=lambda c: -1 if c is None else c):
        members = [n for n, line in enumerate(lines) if line.get("column") == column]
        member_set = set(members)
        column_separators = column_rules(column)
        first_definition = min((lines[n]["top"] for n in definitions if n in member_set), default=height)
        candidates = [y for y in column_separators if y < first_definition and first_definition - y < 35]
        separator = max(candidates) if candidates else min((y for y in column_separators if y > height * .45),
                                                           default=height)
        if not member_set.intersection(definitions):
            for y in sorted(column_separators):
                following = next((lines[n] for n in members if lines[n]["top"] > y), None)
                if following and following["top"] - y < 25 and _original_note_start(following, None, raised_labels):
                    separator = y
                    break
        continuation_region = False
        if previous_note and column_separators:
            for y in sorted(column_separators):
                following = next((lines[n] for n in members if lines[n]["top"] > y), None)
                if (following and following["top"] - y < 25 and
                        abs(following["size"] - previous_note.get("font_size", 0)) < 1.5):
                    separator = min(separator, y)
                    continuation_region = True
                    break
        separator_of[column] = separator
        continuation_of[column] = continuation_region
    body_chars = [c for line in lines if line["bottom"] < separator_of[line.get("column")] for c in line["chars"]]
    if body_chars:
        body_size = Counter(round(float(c["size"]), 1) for c in body_chars).most_common(1)[0][0]
    footnotes: list[dict] = []
    note_lines: set[int] = set()
    current = None
    continuations = []
    active_continuation = None
    for n, line in enumerate(lines):
        text = _line_text(line)
        separator = separator_of[line.get("column")]
        continuation_region = continuation_of[line.get("column")]
        small = line["size"] < body_size * .92
        in_region = line["top"] > height * .58 or line["top"] > separator
        match = (_original_note_start(line, definitions.get(n), raised_labels)
                 if n in definitions or (in_region and (small or line["top"] > separator)) else None)
        if match:
            ident = definitions[n]["footnote_id"] if n in definitions else footnote_id(page, len(footnotes) + 1)
            current = {"id": ident, "label": match[0], "font_size": line["size"],
                       "text": match[1].strip(), "source_page": page}
            footnotes.append(current)
            note_lines.add(n)
            active_continuation = None
        elif current and in_region and abs(line["size"] - current["font_size"]) < 2 and not re.fullmatch(r"\d{1,4}", text):
            current["text"] = _join_lines([current["text"], text], typst_text=typst_text)
            note_lines.add(n)
        elif (continuation_region and not footnotes and line["top"] > separator
              and abs(line["size"] - previous_note.get("font_size", 0)) < 1.5
              and not re.fullmatch(r"\d{1,4}", text)):
            if active_continuation is None:
                active_continuation = {"id": previous_note["id"], "text": text, "source_page": page}
                continuations.append(active_continuation)
            else:
                active_continuation["text"] = _join_lines([active_continuation["text"], text],
                                                          typst_text=typst_text)
            note_lines.add(n)
        else:
            current = None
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
    body = [(line, _line_text(line, labels)) for n, line in enumerate(lines) if n not in note_lines]
    gaps = [b[0]["baseline"] - a[0]["baseline"] for a, b in zip(body, body[1:])
            if 0 < b[0]["baseline"] - a[0]["baseline"] < body_size * 2]
    # Paragraph gaps can outnumber wrapped lines on dialogue-heavy pages.
    # Estimate regular leading from the lower cluster, ignoring isolated
    # unusually tight lines near a heading or figure.
    normal_gaps = sorted(gap for gap in gaps if gap >= .95 * body_size)
    leading = (normal_gaps[len(normal_gaps) // 4] if len(normal_gaps) >= 4
               else statistics.median(gaps) if gaps else body_size * 1.3)
    left_margin = statistics.median(line["x0"] for line, _ in body) if body else 0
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
        for column in (None, 0, 1):
            starts = sorted(line["x0"] for line, _ in body if line.get("column") == column)
            if starts:
                margins[column] = (starts[(len(starts) - 1) // 4] if column is None
                                   else statistics.median(starts))
                right_edges[column] = statistics.median(line["x1"] for line, _ in body
                                                        if line.get("column") == column)
    blocks: list[dict] = []
    previous = None
    current = None
    frozen: set[int] = set()  # blocks whose bbox stays on their first column
    column_line = column_block = None  # last line of column text and its block
    for line, text in body:
        # Only isolated page numbers in the outer margin are safe to drop.
        if re.fullmatch(r"\d{1,4}", text) and (line["top"] < height * .045 or line["bottom"] > height * .95):
            continue
        heading = line["size"] >= body_size * 1.24 and len(text) < 150
        gap = line["baseline"] - previous["baseline"] if previous else leading * 2
        column = line.get("column")
        indented = line["x0"] > margins.get(column, left_margin) + body_size * .65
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
            ended = column_line["x1"] < right_edges.get(column_line["column"], column_line["x1"]) - body_size * 2.5
            new = (heading or blocks[column_block]["type"] == "heading" or indented or ended
                   or abs(line["size"] - column_line["size"]) >= body_size * .10 - .01)
            if not new:
                current = column_block
                frozen.add(current)
        else:
            # A wrapped title continues the previous heading line.
            title_line = (heading and previous and blocks and blocks[current]["type"] == "heading"
                          and column == previous.get("column")
                          and abs(line["size"] - previous["size"]) < line["size"] * .05
                          and 0 < gap <= line["size"] * 1.5)
            new = not title_line and (
                not blocks or heading or blocks[current]["type"] == "heading"
                or gap > leading * 1.4 or (indented and gap >= leading * .8)
                # Caption and body may be separated by only one line of leading.
                or resized)
        if new:
            blocks.append({"type": "heading" if heading else "paragraph", "text": text,
                           "bbox": [line["x0"], line["top"], line["x1"], line["bottom"]]})
            if floating:
                blocks[-1]["float"] = True
            current = len(blocks) - 1
        else:
            block = blocks[current]
            if (typst_text and text.startswith("—")
                    and not previous["chars"][-1]["text"].isspace()):
                block["text"] += text
            else:
                block["text"] = _join_lines([block["text"], text], typst_text=typst_text)
            if current not in frozen:
                block["bbox"][2] = max(block["bbox"][2], line["x1"])
                block["bbox"][3] = line["bottom"]
        previous = line
        if column is not None:
            column_line, column_block = line, current
    text = "\n\n".join(("## " if b["type"] == "heading" else "") + b["text"] for b in blocks)
    anchored = set(note_tokens(text))
    semantic_definitions = {annotation["footnote_id"] for annotation in annotations or [] if annotation.get("footnote_id")}
    warnings = [f"Footnote {note['label']} on source page {page} has no confident body anchor."
                for note in footnotes if note["id"] not in anchored and note["id"] not in semantic_definitions]
    external = sorted({annotation["note_id"] for annotation in annotations or [] if annotation.get("note_id")})
    return {"blocks": blocks, "footnotes": footnotes, "text": text, "warnings": warnings,
            "footnote_continuations": continuations, "external_footnotes": external}
