"""Deterministic contracts for text handed to, and returned by, models."""
from __future__ import annotations

import json
import re

from .document import GAP

FOOTNOTE_MARKER = re.compile(r"\[\[FN:([^\]\s]+)\]\]")
CONTRACT_VERSION = "source-text-v4"


def fixed_entries(book):
    """Standalone equations and table identifiers stay out of both model passes."""
    return {p["id"]: p["text"] for ch in book["chapters"] for p in ch["paragraphs"]
            if p.get("style") == "equation"
            or (p.get("style") == "table" and re.fullmatch(r"(?=.*\d)[A-Z0-9./*-]+", p["text"]))}


def immutable_source_entries(source: dict[str, str]) -> dict[str, str]:
    """Numbers, punctuation and opaque note anchors need exact copying, not inference."""
    return {key: text for key, text in source.items()
            if text == GAP or not any(char.isalpha() for char in FOOTNOTE_MARKER.sub("", text))}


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
        if source[key].count(GAP) != translated.count(GAP):
            raise ValueError(f"unreadable scan gaps changed in {key}")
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


_WORDS = re.compile(r"[^\W\d_]+(?:[’'][^\W\d_]+)*")
_CONTACT = re.compile(r"(?:\b(?:https?://|www\.)\S+|\S+@\S+\.\S+)", re.I)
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


def suspect_entries(source, translated, language):
    """Detect copied prose across languages, with finer checks for English."""
    if language == "cs":
        return []
    suspect = []
    for key, text in source.items():
        # A publisher's address can contain enough lowercase URL components
        # to look like prose. Still check any sentences surrounding the links.
        plain = FOOTNOTE_MARKER.sub("", text)
        original = plain.casefold()
        result = FOOTNOTE_MARKER.sub("", translated[key]).casefold()
        if language == "en" and len(original) > 150 and len(result) < .37 * len(original):
            suspect.append(key)
            continue
        words = _WORDS.findall(original)
        if not words:
            continue
        # Compare words so punctuation, spacing and note placement cannot
        # disguise a verbatim copy. Short names and citations can stay intact.
        if language not in ("en", "unknown") and words == _WORDS.findall(result):
            prose = [w for w in _WORDS.findall(_CONTACT.sub(" ", plain)) if len(w) > 1 and w.islower()]
            if (len(prose) >= 8 and len(set(prose)) >= 6) or re.search(r"[\u3040-\u9fff]{16}", original):
                suspect.append(key)
                continue
        if language not in ("en", "unknown"):
            continue
        unchanged = original.strip() == result.strip()
        # Captions and chapter headings may only contain one function word.
        # Keep capitalized names such as "The Times" out of this shortcut.
        if unchanged and (_BOOK_LABEL.match(original.strip()) or
                          (language == "en" and len(words) <= 8
                           and re.match(r"^[Tt]he\s+[a-z]", text.strip()))):
            suspect.append(key)
            continue
        # Several common Czech words (on, do, to, by) are English too.
        if language == "unknown" and len(_DISTINCT_ENGLISH.intersection(words)) < 2:
            continue
        if (unchanged
                and (re.fullmatch(r"chapter\s+\w+\.?", original.strip())
                     or (len(words) >= 3 and len(_ENGLISH_GRAMMAR.intersection(words)) >= 2))):
            suspect.append(key)
            continue
        # Search for an English sentence pasted into otherwise translated text.
        if len(words) < 8:
            continue
        # A long proper name (e.g. a conference or journal in a citation)
        # routinely stays in English even when the prose has been translated.
        printed = _WORDS.findall(FOOTNOTE_MARKER.sub("", translated[key]))
        output_words = [word.casefold() for word in printed]
        shared = _ENGLISH_GRAMMAR.intersection(words).intersection(output_words)
        if len(shared) < (3 if language == "unknown" else 2):
            continue
        phrases = {tuple(words[i:i+8]) for i in range(len(words)-7)}
        for i in range(len(output_words)-7):
            window = output_words[i:i+8]
            if (tuple(window) in phrases and len(shared.intersection(window)) >= 2
                    and sum(word[0].isupper() for word in printed[i:i+8]) < 3):
                suspect.append(key)
                break
    return suspect


def validate_publication(book, final):
    """Recheck the complete manuscript, including handoffs from stored jobs."""
    original = source_entries(book)
    validate_text_map(original, final)
    fixed = fixed_entries(book)
    if any(final[k] != text for k, text in fixed.items()):
        raise ValueError("A formula or table identifier changed during translation")
    failed = suspect_entries({k: v for k, v in original.items() if k not in fixed},
                             final, book.get("source_lang", "unknown"))
    if failed:
        raise ValueError(f"untranslated or shortened text in {failed[:5]}")
    return final
