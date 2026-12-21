"""Deterministic contracts for text handed to, and returned by, models."""
from __future__ import annotations

import json
import re
import unicodedata

from .document import GAP

FOOTNOTE_MARKER = re.compile(r"\[\[FN:([^\]\s]+)\]\]")
CONTRACT_VERSION = "source-text-v5"


def _check_rendering(source, result, key):
    """Reject unsupported expansions and script debris before saving any model pass."""
    if result == source or result == ORIGINAL + source:
        return
    before = FOOTNOTE_MARKER.sub("", source)
    after = FOOTNOTE_MARKER.sub("", result)
    # A few damaged glyphs are not evidence for a new sentence. Allow normal
    # expansions of short words, abbreviations and languages with dense scripts.
    if len(before.strip()) <= 12 and (len(after) > max(36, 8 * len(before.strip()))
            or (sum(c.isalpha() for c in before) <= 2 and len(after.split()) > 4)):
        raise ValueError(f"excessive expansion of a short fragment in {key}")
    if after.count("}") + after.count("{") > before.count("}") + before.count("{") + 2:
        raise ValueError(f"unexpected markup in {key}")

    def scripts(text):
        return [unicodedata.name(c, "UNKNOWN").split()[0] for c in text
                if not c.isascii() and c.isalpha() and not unicodedata.name(c, "").startswith("LATIN ")]

    foreign = scripts(after)
    if foreign:
        present = set(scripts(before))
        added = [name for name in foreign if name not in present]
        if len(set(added)) > 1 or len(added) >= 5:
            raise ValueError(f"unexpected writing system in {key}")


def fixed_entries(book):
    """Standalone equations and table identifiers stay out of both model passes."""
    return {p["id"]: p["text"] for ch in book["chapters"] for p in ch["paragraphs"]
            if p.get("style") in ("equation", "facsimile")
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
        _check_rendering(source[key], translated, key)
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
ORIGINAL = "[Původní znění – překlad se nezdařil] "


def suspect_entries(source, translated, language):
    """Route possible copies and omissions to the editor. No language or genre guesses."""
    if language == "cs":
        return []
    suspect = []
    for key, text in source.items():
        plain = FOOTNOTE_MARKER.sub("", text).replace(GAP, "")
        result = FOOTNOTE_MARKER.sub("", translated[key]).replace(GAP, "")
        words = _WORDS.findall(plain.casefold())
        if not words:
            continue
        printed = _WORDS.findall(result.casefold())
        if words == printed or (len(plain) >= 80 and len(result) < .4 * len(plain)):
            suspect.append(key)
        elif len(words) >= 8:
            phrases = {tuple(words[i:i+8]) for i in range(len(words)-7)}
            if any(tuple(printed[i:i+8]) in phrases for i in range(len(printed)-7)):
                suspect.append(key)
    return suspect


def validate_publication(book, final, job=None, *, audio=False):
    """Only matching editorial evidence can clear a flagged passage."""
    from .checkpoints import fingerprint

    original = source_entries(book)
    validate_text_map(original, final)
    fixed = fixed_entries(book)
    if any(final[k] != text for k, text in fixed.items()):
        raise ValueError("A fixed entry changed during translation")
    if audio and (any(t.startswith(ORIGINAL) for t in final.values())
                  or any(a.get("role") == "facsimile" for a in book.get("images", []))):
        raise ValueError("Audiobook contains untranslated source pages")
    failed = suspect_entries({k: v for k, v in original.items() if k not in fixed},
                             final, book.get("source_lang", "unknown"))
    if job is not None and job.exists("quality.json"):
        proof = job.read_json("quality.json")
        if not isinstance(proof, dict) or not isinstance(proof.get("approved"), dict):
            raise ValueError("Invalid editorial evidence")
        approved = {k for k in failed if proof["approved"].get(k) == fingerprint(k, original[k], final[k])}
        for key in proof["originals"]:
            if final[key] != ORIGINAL + original[key]:
                raise ValueError("Original passage changed")
            approved.add(key)
        failed = [key for key in failed if key not in approved]
    elif failed and job is not None and job.exists("publication.json"):
        # Previously published editions can still be resized offline.
        if job.read_json("publication.json").get("manuscript_sha256") == fingerprint(book, final):
            failed = []
    if failed:
        raise ValueError(f"untranslated or shortened text in {failed[:5]}")
    return final
