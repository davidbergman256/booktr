"""Full source-based editorial review; invalid review results are never accepted."""
from __future__ import annotations

import json
import logging
import re

from ..errors import BookTrError
from .checkpoints import cached_call, checkpoint_key, model_settings
from .translate import MAX_CHUNK_WORDS, build_chunks, chunk_context
from .validation import (immutable_source_entries, normalize_cached_text_map, parse_object,
                         parse_text_map, text_schema, validate_text_map)

log = logging.getLogger("booktr.review")

SYSTEM_TMPL = """[REVIEW] Compare every Czech draft entry to the original as a critical bilingual editor.
Find concrete errors of meaning, omission, untranslated text, wrong speaker,
tense, name, gender, cases, register, Czech grammar, typography or unnatural literal
phrasing. Correct every real defect. A faithful natural variant must stay untouched.
Do not rewrite for taste. Be especially careful with names, ty/vy, numbers, jokes,
quotation marks, captions and notes. Preserve every [[FN:id]] exactly, in order.
Treat context as read-only. Never change facts or add glosses.
BINDING STYLE:
{stylesheet}
Return only a JSON object mapping changed IDs to corrections. If no defects return {{}}.
For each changed ID give an array of [exact unique span from draft, replacement] pairs.
Quote the shortest unique substring that fixes the mistake. Use only non-overlapping exact
strings present once in the original Czech draft. A full revised text string instead of
an array is allowed when shorter. Never include explanations or unchanged material."""

FULL_CORRECTION = """
For this retry use ONLY full corrected Czech text strings as values for changed IDs.
Do not return arrays of edits. Recheck every entry and return {} only if already correct."""

_SPEECH = re.compile(r"„([^„“”]+)[“”]")
_PARTICIPLE = r"([^\W\d_]{1,24}la?)"
_FIRST_PERSON = re.compile(
    r"\b(?:já|jsem|bych)\s+"
    r"(?:(?:jsem|bych|se|si|mu|ji|ho|je|to|však|přece|přesto|jen|už|nikdy|vám|tě|tam|tak|vás|"
    r"vždy|vždycky|velmi|právě|jej|pouze|zde|ani|hned|také|tu|proto|teď|opravdu|sám|sama)\s+){0,4}"
    + _PARTICIPLE + r"\b")
_INVERTED = re.compile(r"\b" + _PARTICIPLE + r"\s+(?:jsem|bych)\b")


def _speaker_forms(speech):
    # Overlapping patterns can find the same word in "já řekl jsem".
    forms = {m.start(1): m[1] for pattern in (_FIRST_PERSON, _INVERTED)
             for m in pattern.finditer(speech.casefold())}
    return [word.endswith("la") for word in forms.values()
            if word not in {"zcela", "docela", "dál", "půl", "kolem"}]


def _review_changed_speaker(draft, edited):
    """Flag a newly conflicting first-person inflection, never inflect prose by rule."""
    if "„" not in draft or draft == edited:
        return False
    before, after = _SPEECH.findall(draft), _SPEECH.findall(edited)
    if len(before) != len(after):
        return False
    for old, new in zip(before, after):
        if old == new:
            continue
        original = _speaker_forms(old)
        if len(original) < 2 or len(set(original)) != 1:
            continue
        proposed = _speaker_forms(new)
        if proposed.count(original[0]) >= 2 and len(set(proposed)) > 1:
            return True
    return False

HEADINGS_SYSTEM = """[HEADINGS] You are a senior Czech literary editor.
Unify the translated book title and chapter headings to one consistent pattern,
capitalisation, register and punctuation, respecting the original meaning and
canonical style sheet. Return one JSON object mapping EVERY supplied ID to its
complete final Czech heading. Preserve all [[FN:id]] markers. No invented IDs."""


def heading_entries(book: dict) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    if book.get("title"):
        items.append(("book-title", book["title"]))
    for chapter in book["chapters"]:
        if chapter.get("heading"):
            items.append((f"{chapter['id']}-h000", chapter["heading"]))
    return items


def harmonize_headings(engine, heads: list[tuple[str, str]], current: dict[str, str]) -> dict:
    source = dict(heads)
    validate_text_map(source, current)
    immutable = immutable_source_entries(source)
    source = {key: text for key, text in source.items() if key not in immutable}
    if not source:
        return {}
    current = {key: current[key] for key in source}
    style = engine.job.read_text("stylesheet.md") if engine.job.exists("stylesheet.md") else ""
    user = (
        f"CANONICAL STYLE SHEET:\n{style}\n\n"
        f"SOURCE HEADINGS_JSON:\n{json.dumps(source, ensure_ascii=False)}\n\n"
        f"CURRENT CZECH_JSON:\n{json.dumps(current, ensure_ascii=False)}"
    )
    error = ""
    for attempt in range(2):
        raw = engine.api.complete(engine.config.model_review, HEADINGS_SYSTEM, user, json_mode=text_schema(source),
                                  reasoning_effort=getattr(engine.config, "reasoning_effort", "none"))
        try:
            parsed = validate_text_map(source, parse_text_map(raw))
            return {key: value for key, value in parsed.items() if value != current[key]}
        except (ValueError, TypeError) as exc:
            error = str(exc)
            log.warning("headings attempt %d: %s", attempt + 1, exc)
            user += f"\n\nValidation failed: {exc}. Return ALL supplied IDs with complete text."
    raise BookTrError("validation", f"Heading review failed validation: {error}")


def _apply_edits(draft, edits):
    """All spans refer to the same original. Never guess an offset or cascade edits."""
    if isinstance(edits, str):
        return edits
    if not isinstance(edits, list) or not edits:
        raise ValueError("expected a nonempty edit list or complete string")
    spans = []
    for pair in edits:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair):
            raise ValueError("bad replacement pair")
        old, new = pair
        if not old or draft.count(old) != 1:
            raise ValueError("editor span missing or ambiguous")
        start = draft.index(old)
        if draft.find(old, start + 1) >= 0:
            raise ValueError("editor span has overlapping occurrences")
        spans.append((start, start + len(old), new))
    result = draft
    boundary = len(draft)
    for start, end, new in sorted(spans, reverse=True):
        if end > boundary:
            raise ValueError("overlapping editor spans")
        result = result[:start] + new + result[end:]
        boundary = start
    return result


def review_chunk(engine, system: str, chunk: dict, draft: dict, context: str = "", depth: int = 0,
                 *, full=False) -> dict:
    source = {p["id"]: p["text"] for p in chunk["paragraphs"]}
    drafted = {key: draft.get(key, "") for key in source}
    try:
        validate_text_map(source, drafted)
    except ValueError as exc:
        raise BookTrError("unknown", f"Invalid draft before review: {exc}") from exc
    immutable = immutable_source_entries(source)
    source = {key: text for key, text in source.items() if key not in immutable}
    if not source:
        return {}
    drafted = {key: drafted[key] for key in source}
    user = (
        f"READ-ONLY CONTEXT:\n{context}\n\n"
        f"SOURCE PARAGRAPHS_JSON:\n{json.dumps(source, ensure_ascii=False)}\n\n"
        f"DRAFT TRANSLATION_JSON:\n{json.dumps(drafted, ensure_ascii=False)}"
    )
    error = ""
    for attempt in range(2):
        try:
            raw = engine.api.complete(engine.config.model_review, system, user, json_mode=True,
                                      reasoning_effort=getattr(engine.config, "reasoning_effort", "none"))
        except BookTrError as exc:
            if exc.code != "truncated" or len(source) < 2 or depth >= 3:
                raise
            break
        try:
            if full:
                corrected = validate_text_map(source, parse_text_map(raw), partial=True)
                if any(_review_changed_speaker(drafted[key], text) for key, text in corrected.items()):
                    raise ValueError("The new edit mixes first-person gender within one speech")
                return corrected
            corrections = parse_object(raw)
            if set(corrections) - set(source):
                raise ValueError("editor returned unknown IDs")
            changes, invalid = {}, set()
            check_speaker = False
            for key, edits in corrections.items():
                try:
                    text = _apply_edits(drafted[key], edits)
                    validate_text_map({key: source[key]}, {key: text})
                    if _review_changed_speaker(drafted[key], text):
                        check_speaker = True
                        invalid.add(key)
                        continue
                    if text != drafted[key]:
                        changes[key] = text
                except ValueError:
                    invalid.add(key)
            if invalid:
                engine.checkpoint_wait()
                subset = {**chunk, "paragraphs": [p for p in chunk["paragraphs"] if p["id"] in invalid]}
                retry = system + FULL_CORRECTION
                if check_speaker:
                    retry += ("\nYour previous edit mixed masculine and feminine first-person forms "
                              "within one speech. Check who is speaking and keep that speaker consistent.")
                changes.update(review_chunk(engine, retry, subset, draft, context,
                                            depth=depth, full=True))
            return validate_text_map(source, changes, partial=True)
        except (ValueError, TypeError) as exc:
            error = str(exc)
            log.warning("review %s attempt %d: %s", chunk["key"], attempt + 1, exc)
            user += f"\n\nValidation failed: {exc}. Return only valid changed IDs; preserve all footnote markers."
    # Recover from repeated invented IDs or a response length limit without
    # discarding the accepted draft or ever publishing a partial review.
    if len(source) > 1 and depth < 3:
        paragraphs = [p for p in chunk["paragraphs"] if p["id"] in source]
        mid = len(paragraphs) // 2
        patches = {}
        for group in (paragraphs[:mid], paragraphs[mid:]):
            engine.checkpoint_wait()
            part = {**chunk, "paragraphs": group}
            patches.update(review_chunk(engine, system, part, draft, context, depth + 1, full=full))
        return validate_text_map(source, patches, partial=True)
    raise BookTrError("validation", f"Review validation failed for {chunk['key']}: {error}")


def review_headings(engine, book: dict, draft: dict, patches: dict) -> dict:
    heads = heading_entries(book)
    if len(heads) < 2 or book.get("source_lang") == "cs":
        return {}
    current = {key: patches.get(key) or draft[key] for key, _ in heads}
    # Title and headings have already been reviewed against the original.
    # Preserve exact numeral values and make simple chapter labels uniform
    # without waiting for an extra serial pass over the novel.
    numbered = {}
    for key, text in heads:
        if key == "book-title":
            continue
        match = re.fullmatch(r"chapter\s+([IVXLCDM]+|\d+)\s*\.?", text.strip(), re.I)
        if not match:
            break
        numbered[key] = "Kapitola " + match[1].upper()
    else:
        return {key: value for key, value in numbered.items() if value != current[key]}
    style = engine.job.read_text("stylesheet.md") if engine.job.exists("stylesheet.md") else ""
    settings = model_settings(engine.config, engine.config.model_review, review=True)
    key = checkpoint_key("headings", settings, HEADINGS_SYSTEM, heads, current, style)
    return cached_call(engine, "review", key, lambda: harmonize_headings(engine, heads, current),
                       lambda result: validate_text_map(dict(heads), result, partial=True),
                       normalize=lambda result: normalize_cached_text_map(dict(heads), result, partial=True))


def run(engine):
    """Standalone review stage; normal book runs use the overlapped pipeline."""
    job = engine.job
    book = job.read_json("book.json")
    draft = job.read_json("draft.json")
    synopses = job.read_json("synopses.json") if job.exists("synopses.json") else {}
    system = SYSTEM_TMPL.format(stylesheet=job.read_text("stylesheet.md") if job.exists("stylesheet.md") else "")
    chunks = build_chunks(book, getattr(engine.config, "chunk_words", MAX_CHUNK_WORDS))
    keyed = [(checkpoint_key(c["key"], model_settings(engine.config, engine.config.model_review, review=True), system,
                             c, {p["id"]: draft.get(p["id"], "") for p in c["paragraphs"]}, synopses), c) for c in chunks]
    parts = engine.run_chunks(
        "review", keyed, lambda c: review_chunk(engine, system, c, draft, chunk_context(c, synopses, book)),
        validate=lambda c, data: validate_text_map({p["id"]: p["text"] for p in c["paragraphs"]}, data, partial=True),
        normalize=lambda c, data: normalize_cached_text_map({p["id"]: p["text"] for p in c["paragraphs"]}, data, partial=True),
    )
    patches = {key: value for cache_key, _ in keyed for key, value in parts[cache_key].items()}
    patches.update(review_headings(engine, book, draft, patches))
    job.write_json("patches.json", patches)
    return patches
