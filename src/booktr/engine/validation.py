"""Deterministic contracts for text handed to, and returned by, models."""
from __future__ import annotations

import json
import re

FOOTNOTE_MARKER = re.compile(r"\[\[FN:([^\]\s]+)\]\]")
CONTRACT_VERSION = "source-text-v3"


def immutable_source_entries(source: dict[str, str]) -> dict[str, str]:
    """Numbers, punctuation and opaque note anchors need exact copying, not inference."""
    return {key: text for key, text in source.items()
            if not any(char.isalpha() for char in FOOTNOTE_MARKER.sub("", text))}


def normalize_cached_text_map(source: dict[str, str], output: dict, *, partial: bool = False) -> dict:
    """Migrate only source-authoritative constants; never rewrite cached prose.

    Previous models could add whitespace or change a punctuation-only entry. Its
    current original is the complete answer, so restoring it requires no new
    inference. Unknown/missing IDs and every alphabetic entry still pass the full
    strict contract; this migration is used only while loading old checkpoints.
    """
    if not isinstance(output, dict):
        raise ValueError("translation must be an ID-to-text object")
    normalized = dict(output)
    for key, text in immutable_source_entries(source).items():
        if key in normalized:
            normalized[key] = text
    return validate_text_map(source, normalized, partial=partial)


def parse_object(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON ID: {key}")
            result[key] = value
        return result

    data = json.loads(cleaned, object_pairs_hook=unique_object)
    if not isinstance(data, dict):
        raise ValueError("expected JSON object")
    return data


def parse_text_map(raw: str) -> dict[str, str]:
    data = parse_object(raw)
    if any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in data.items()
    ):
        raise ValueError("expected an object mapping IDs to text strings")
    return data


def validate_text_map(source: dict[str, str], output: dict[str, str], *, partial: bool = False) -> dict[str, str]:
    if not isinstance(output, dict):
        raise ValueError("translation must be an ID-to-text object")
    extra = set(output) - set(source)
    missing = set(source) - set(output) if not partial else set()
    if extra or missing:
        raise ValueError(f"ID mismatch: missing={sorted(missing)[:8]}, extra={sorted(extra)[:8]}")
    immutable = immutable_source_entries(source)
    for key, translated in output.items():
        if not isinstance(translated, str) or not translated.strip():
            raise ValueError(f"empty or non-text translation for {key}")
        if FOOTNOTE_MARKER.findall(source[key]) != FOOTNOTE_MARKER.findall(translated):
            raise ValueError(f"footnote markers changed in {key}; copy every [[FN:id]] exactly")
        if key in immutable and translated != source[key]:
            raise ValueError(f"nonlinguistic source changed in {key}; preserve it verbatim")
    return output


def source_entries(book: dict) -> dict[str, str]:
    entries: list[tuple[str, str]] = []
    if book.get("title"):
        entries.append(("book-title", book["title"]))
    for chapter in book["chapters"]:
        if chapter.get("heading"):
            entries.append((f"{chapter['id']}-h000", chapter["heading"]))
        entries.extend((p["id"], p["text"]) for p in chapter["paragraphs"])
    entries.extend((note["id"], note["text"]) for note in book.get("footnotes", []))
    result: dict[str, str] = {}
    for key, value in entries:
        if key in result:
            raise ValueError(f"duplicate source ID: {key}")
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"empty or non-text source for {key}")
        result[key] = value
    notes = {note["id"] for note in book.get("footnotes", [])}
    anchored = set()
    for key, text in result.items():
        refs = set(FOOTNOTE_MARKER.findall(text))
        unknown = refs - notes
        if unknown:
            raise ValueError(f"unresolved footnotes in {key}: {sorted(unknown)}")
        if key in notes and refs:
            raise ValueError(f"nested footnote in {key}")
        anchored.update(refs)
    if notes - anchored:
        raise ValueError(f"unanchored footnotes: {sorted(notes - anchored)[:5]}")
    return result


def text_schema(source: dict[str, str]) -> dict | bool:
    """Constrain full maps at generation time. Large maps still validate locally."""
    if len(source) > 1000 or sum(map(len, source)) > 50000:
        return True
    return {"type": "object", "additionalProperties": False, "required": list(source),
            "properties": {key: {"type": "string"} for key in source}}


_WORDS = re.compile(r"[^\W\d_]+")
_BOOK_LABEL = re.compile(
    r"(?:(?:chapter|part|volume|section|plate|figure|table|appendix)\s+"
    r"(?:[ivxlcdm]+|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b"
    r"|(?:the end|table of contents|contents|foreword|afterword|preface|acknowledgements?)\.?$)"
)
_ENGLISH_GRAMMAR = frozenset("""
the an their them this those these which they with his her there where when him
had has have been being would could will should shall must can may she he is was
were are did not do you your and but from into for that through out
on at of by in to as it about after said no we what who all then how why just
""".split())
_DISTINCT_ENGLISH = frozenset("""
the their them this those these which they with there where when him
had have been being would could should shall she was were did you your
and but from into that through about after said what who then how why
""".split())


def _accented_prose(words):
    """Many accented words (Czech, Slovak, German...): not an English source.

    A name such as "Dvořák" or a loanword such as "café" stays below the bar.
    """
    accented = sum(not word.isascii() for word in words)
    return accented >= 2 and accented >= .15 * len(words)


def _plain_prose(text):
    """Four or more lower-case words: prose, not a name, title or citation.

    Terse English (logs, field notes, recipes: "Wind SW, fresh breeze. Heavy
    swell westward.") has few function words, so a single unchanged entry is
    no proof of a copy. A quotation, motto or reference kept in the original
    is legitimate; a large share of the book's prose returned verbatim is a
    model answering in English (or echoing its input), never a translation.
    """
    lower = [word for word in re.findall(r"[^\W\d_]{2,}", text) if word[0].islower()]
    return len(lower) >= 4 and all(word.isascii() for word in lower)


def suspect_entries(source, translated, language):
    """Flag copied English prose and severe omissions, not individual names.

    Use contiguous source phrases with function words. A citation, surname,
    place, year or acronym is not enough to classify an entry as untranslated.
    No Latin-script length heuristic is applied to non-English originals.
    """
    if language not in ("en", "unknown"):
        return []
    suspect = []
    # Unchanged plain-English entries of an English book (see _plain_prose).
    prose, copied = [], []
    for key, text in source.items():
        original = FOOTNOTE_MARKER.sub("", text).casefold()
        result = FOOTNOTE_MARKER.sub("", translated[key]).casefold()
        if language == "en" and len(original) > 150 and len(result) < .37 * len(original):
            suspect.append(key)
            continue
        words = _WORDS.findall(original)
        if not words:
            continue
        unchanged = original.strip() == result.strip()
        # Captions and chapter headings may only contain one function word.
        # Keep capitalized names such as "The Times" out of this shortcut.
        if unchanged and (_BOOK_LABEL.match(original.strip()) or
                          (language == "en" and len(words) <= 8
                           and re.match(r"^[Tt]he\s+[a-z]", text.strip()))):
            suspect.append(key)
            continue
        # Several common Czech words (on, do, to, by, no) are English too.
        # The book label comes from a few samples, so a Czech paragraph of a
        # bilingual (or already Czech) book can carry "en": judge it by itself.
        if len(_DISTINCT_ENGLISH.intersection(words)) < 2 and (
                language == "unknown" or _accented_prose(words)):
            continue
        if language == "en" and _plain_prose(text):
            prose.append(key)
            if unchanged:
                copied.append(key)
        if (unchanged
                and (re.fullmatch(r"chapter\s+\w+\.?", original.strip())
                     or (len(words) >= 3 and len(_ENGLISH_GRAMMAR.intersection(words)) >= 2))):
            suspect.append(key)
            continue
        # Search for an English sentence pasted into otherwise translated text.
        if len(words) < 8:
            continue
        output_words = _WORDS.findall(result)
        shared = _ENGLISH_GRAMMAR.intersection(words).intersection(output_words)
        if len(shared) < (3 if language == "unknown" else 2):
            continue
        phrases = {tuple(words[i:i+8]) for i in range(len(words)-7)}
        for i in range(len(output_words)-7):
            window = output_words[i:i+8]
            if tuple(window) in phrases and len(shared.intersection(window)) >= 2:
                suspect.append(key)
                break
    if len(copied) >= 2 and len(copied) >= .3 * len(prose):
        flagged = set(suspect)
        suspect.extend(key for key in copied if key not in flagged)
    return suspect


def validate_publication(book, final):
    """Recheck the complete manuscript, including handoffs from stored jobs."""
    original = source_entries(book)
    validate_text_map(original, final)
    failed = suspect_entries(original, final, book.get("source_lang", "unknown"))
    if failed:
        raise ValueError(f"untranslated or shortened text in {failed[:5]}")
    return final
