"""Paragraph-aligned translation with book memory and neighboring source context."""
from __future__ import annotations

import json
import logging
import math
import re

from ..errors import BookTrError
from .validation import immutable_source_entries, parse_text_map, text_schema, validate_text_map

log = logging.getLogger("booktr.translate")
MAX_CHUNK_WORDS = 1200
CONTEXT_WORDS = 72

SYSTEM_TMPL = """[TRANSLATE] You are an experienced literary translator into Czech.
Translate faithfully and naturally, preserving every detail, dialogue, tone,
register and era. Never summarize, simplify, censor or omit source material.
Follow the canonical book style sheet, including names, declensions and ty/vy.
Keep the same forms of address even in interrupted dialogue. Translate captions
and all narrative prose. Preserve names and citations but add no English glosses.
Use Czech quotation marks „…“ and natural Czech word order.

Preserve mathematical notation, identifiers, numbers and verse line breaks exactly.
Never add a unit, expand a formula or change its grouping.
STYLE SHEET:
{stylesheet}

Neighboring source text and chapter summaries are context only. Translate ONLY
PARAGRAPHS_JSON. Return one JSON object mapping EVERY supplied ID to a nonempty
Czech text string. Do not add, drop or merge IDs or paragraphs.
Copy every immutable [[FN:id]] marker verbatim at the same semantic position.
Footnotes are original author notes: translate their complete text, preserving
quotations, citations, numbers and meaning. No commentary."""


def _neighbor_text(paragraphs: list[dict], *, tail: bool = False) -> str:
    words = "\n\n".join(p["text"] for p in paragraphs).split()
    return " ".join(words[-CONTEXT_WORDS:] if tail else words[:CONTEXT_WORDS])


def _pack(paragraphs: list[dict], chapter: str, max_words: int, kind: str = "prose") -> list[dict]:
    chunks: list[dict] = []
    current: list[dict] = []
    words = 0
    for paragraph in paragraphs:
        count = len(paragraph["text"].split())
        if current and words + count > max_words:
            chunks.append({"key": f"{chapter}-{len(chunks)}", "chapter": chapter, "kind": kind, "paragraphs": current})
            current, words = [], 0
        current.append(paragraph)
        words += count
    if current:
        chunks.append({"key": f"{chapter}-{len(chunks)}", "chapter": chapter, "kind": kind, "paragraphs": current})
    for index, chunk in enumerate(chunks):
        chunk["context_before"] = _neighbor_text(chunks[index - 1]["paragraphs"], tail=True) if index else ""
        chunk["context_after"] = _neighbor_text(chunks[index + 1]["paragraphs"]) if index + 1 < len(chunks) else ""
    return chunks


def _split_long(paragraph, limit):
    """Split oversized prose at sentence boundaries, retaining one public ID."""
    text, key = paragraph["text"], paragraph["id"]
    words = list(re.finditer(r"\S+", text))
    if len(words) <= limit:
        yield paragraph
        return
    start = 0
    part = 0
    while start < len(words):
        end = min(len(words), start + limit)
        if end < len(words):
            # Avoid a tiny last fragment. Prefer sentence then clause boundaries.
            span = len(words) - start
            target = start + math.ceil(span / math.ceil(span / limit))
            candidates = range(start + max(1, (target - start) // 2), end + 1)
            for marks in (".!?", ",;:"):
                options = [i for i in candidates if words[i-1][0].rstrip("“”’\"')")[-1:] in marks]
                if options:
                    end = min(options, key=lambda i: abs(i-target))
                    break
        part += 1
        yield {"id": f"{key}-s{part:03d}", "source_id": key,
               "text": text[words[start].start():words[end-1].end()]}
        start = end


def build_chunks(book: dict, max_words: int = MAX_CHUNK_WORDS, *, split_long=False) -> list[dict]:
    if max_words < 1:
        raise ValueError("chunk word limit must be positive")
    chunks: list[dict] = []
    title_pending = bool(book.get("title"))
    for chapter in book["chapters"]:
        paragraphs: list[dict] = []
        if title_pending:
            paragraphs.append({"id": "book-title", "text": book["title"]})
            title_pending = False
        if chapter.get("heading"):
            paragraphs.append({"id": f"{chapter['id']}-h000", "text": chapter["heading"]})
        for p in chapter["paragraphs"]:
            paragraphs.extend(_split_long(p, max_words) if split_long else [p])
        chunks.extend(_pack(paragraphs, chapter["id"], max_words))
    if title_pending:
        chunks.extend(_pack([{"id": "book-title", "text": book["title"]}], "front", max_words))
    notes = [{"id": note["id"], "text": note["text"]} for note in book.get("footnotes", [])]
    if notes:
        if split_long:
            notes = [part for note in notes for part in _split_long(note, max_words)]
        chunks.extend(_pack(notes, "footnotes", max_words, "footnotes"))
    return chunks


def plan_chunks(book, config):
    """Fill a wave of parallel work without paying for tiny tail requests.

    The configured size remains a ceiling for the default translation path.
    Choose the layout independently of transient quota so restarts hit cache.
    """
    cap = getattr(config, "chunk_words", MAX_CHUNK_WORDS)
    total = sum(len(p["text"].split()) for ch in book["chapters"] for p in ch["paragraphs"])
    target = min(cap, max(350, math.ceil(total / 140))) if cap == MAX_CHUNK_WORDS else cap
    return build_chunks(book, target, split_long=True)


def chunk_context(chunk: dict, synopses: dict, book: dict) -> str:
    if "passages" in synopses and "summaries" in synopses:
        lookup = synopses["passages"]
        indices = sorted({lookup[p.get("source_id", p["id"])] for p in chunk["paragraphs"]})
        summaries = "\n".join(synopses["summaries"][i] for i in indices)
        return _format_context(chunk, book, summaries)
    chapter_ids = [chapter["id"] for chapter in book["chapters"]]
    if chunk["chapter"] in chapter_ids:
        index = chapter_ids.index(chunk["chapter"])
        relevant = chapter_ids[max(0, index - 1):index + 2]
    else:
        relevant = []
    summaries = "\n".join(f"{cid}: {synopses[cid]}" for cid in relevant if synopses.get(cid))
    return _format_context(chunk, book, summaries)


def _format_context(chunk, book, summaries):
    return (
        f"SOURCE LANGUAGE: {book.get('source_lang', 'unknown')}\n"
        f"ENTRY TYPE: {chunk.get('kind', 'prose')}\n"
        f"CHAPTER CONTEXT:\n{summaries or '(not available)'}\n\n"
        f"NEIGHBORING SOURCE BEFORE (do not translate):\n{chunk.get('context_before', '')}\n\n"
        f"NEIGHBORING SOURCE AFTER (do not translate):\n{chunk.get('context_after', '')}\n\n"
    )


def chunk_user_prompt(chunk: dict, synopses: dict, book: dict) -> str:
    source = {p["id"]: p["text"] for p in chunk["paragraphs"]}
    task = "Translate the following entries into Czech (čeština, cs). Write every sentence in Czech.\n"
    return chunk_context(chunk, synopses, book) + task + "PARAGRAPHS_JSON:\n" + json.dumps(source, ensure_ascii=False)


def translate_chunk(engine, system: str, chunk: dict, synopses: dict, book: dict, depth: int = 0, *, failed=None) -> dict:
    source = {p["id"]: p["text"] for p in chunk["paragraphs"]}
    immutable = immutable_source_entries(source)
    mutable = {key: text for key, text in source.items() if key not in immutable}
    if not mutable:
        return validate_text_map(source, immutable)
    # Keep original IDs and exact symbols outside the model's editable input.
    # A model may otherwise omit a standalone closing bracket, forcing retries
    # or silently damaging the original punctuation without this contract.
    chunk = {**chunk, "paragraphs": [p for p in chunk["paragraphs"] if p["id"] in mutable]}
    user = chunk_user_prompt(chunk, synopses, book)
    last_error = ""
    for attempt in range(2):
        try:
            raw = engine.api.complete(engine.config.model_draft, system, user, json_mode=text_schema(mutable))
        except BookTrError as exc:
            if exc.code not in ("truncated", "refused") or (failed is None and (len(mutable) == 1 or depth >= 4)):
                raise
            break
        try:
            translated = parse_text_map(raw)
            # Keep every independently valid row after a missing entry, blank
            # string or damaged marker. Unknown and duplicate IDs still reject
            # the entire response because their alignment cannot be trusted.
            if len(mutable) > 1 and depth < 4 and translated.keys() <= mutable.keys():
                rejected = set()
                for key, original in mutable.items():
                    try:
                        validate_text_map({key: original}, {key: translated.get(key)})
                    except ValueError:
                        rejected.add(key)
                if 0 < len(rejected) < len(mutable):
                    engine.checkpoint_wait()
                    repair = {**chunk, "paragraphs": [p for p in chunk["paragraphs"] if p["id"] in rejected]}
                    log.info("retrying %d malformed entries in %s", len(rejected), chunk["key"])
                    translated.update(translate_chunk(
                        engine, system + "\nRestore all supplied IDs. Preserve original footnote markers exactly. "
                        "If an entry has no footnote marker, do not add one.", repair, synopses, book, depth+1, failed=failed))
            validate_text_map(mutable, translated)
            return validate_text_map(source, {**immutable, **translated})
        except (ValueError, TypeError) as exc:
            last_error = str(exc)
            log.warning("translation %s attempt %d: %s", chunk["key"], attempt + 1, exc)
            user += f"\n\nYour response failed validation: {exc}. Return ALL and ONLY supplied IDs; preserve all footnote markers."
    if len(chunk["paragraphs"]) > 1 and depth < 4:
        mid = len(chunk["paragraphs"]) // 2
        first = {**chunk, "paragraphs": chunk["paragraphs"][:mid], "context_after": _neighbor_text(chunk["paragraphs"][mid:])}
        second = {**chunk, "paragraphs": chunk["paragraphs"][mid:], "context_before": _neighbor_text(chunk["paragraphs"][:mid], tail=True)}
        translated = {**translate_chunk(engine, system, first, synopses, book, depth + 1, failed=failed),
                      **translate_chunk(engine, system, second, synopses, book, depth + 1, failed=failed)}
        return validate_text_map(source, {**immutable, **translated})
    if failed is not None:
        failed.update(mutable)
        return source
    raise BookTrError("validation", f"Translation validation failed for {chunk['key']}: {last_error}")
