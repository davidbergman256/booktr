"""Bounded draft→review workers: editing overlaps with unfinished translation.

Every paragraph and author note receives source-based review. A failed review
keeps the accepted draft checkpoint, so resuming spends no tokens redrafting it.
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..errors import BookTrError
from . import review, translate
from .document import GAP
from .stylesheet import WHOLE_BOOK_STYLE, fits_one_request
from .checkpoints import cached_call, checkpoint_key, model_settings
from .validation import fixed_entries, normalize_cached_text_map, source_entries, suspect_entries, validate_text_map


def _readable_parts(p):
    """Keep missing spans out of both model passes, including review."""
    if GAP not in p["text"]:
        yield p
        return
    ident = p.get("source_id", p["id"])
    parts = p["text"].split(GAP)
    for i, text in enumerate(parts):
        if i:
            yield {"id": f"{p['id']}-gap{i}", "source_id": ident, "text": GAP}
            text = re.sub(r"^[^\W\d_]+", "", text)
        if i + 1 < len(parts):
            text = re.sub(r"[^\W\d_]+$", "", text)
        if text.strip():
            yield {"id": f"{p['id']}-part{i}", "source_id": ident, "text": text.strip()}


def run(engine):
    job = engine.job
    book = job.read_json("book.json")
    language = book.get("source_lang", "unknown")
    try:
        source = source_entries(book)
    except ValueError as exc:
        raise BookTrError("bad_pdf", f"Invalid source document: {exc}") from exc
    if book.get("source_lang") == "cs":
        job.write_json("draft.json", source)
        job.write_json("patches.json", {})
        engine.report("translate", 1, 1)
        return source

    synopses = job.read_json("synopses.json")
    style = job.read_text("stylesheet.md") if job.exists("stylesheet.md") else ""
    max_words = getattr(engine.config, "chunk_words", translate.MAX_CHUNK_WORDS)
    whole = style == WHOLE_BOOK_STYLE and fits_one_request(source, max_words)
    if whole:
        chunks = [{"key": "whole", "chapter": "whole", "kind": "complete book",
                   "paragraphs": [{"id": key, "text": text} for key, text in source.items()]}]
    else:
        chunks = translate.plan_chunks(book, engine.config)
    draft_settings = model_settings(engine.config, engine.config.model_draft)
    review_settings = model_settings(engine.config, engine.config.model_review, review=True)
    fixed = fixed_entries(book)
    keyed = []
    for chunk in chunks:
        chunk["paragraphs"] = [part for p in chunk["paragraphs"]
                               if p.get("source_id", p["id"]) not in fixed for part in _readable_parts(p)]
        if not chunk["paragraphs"]:
            continue
        chunk["draft_system"] = translate.SYSTEM_TMPL.format(stylesheet=style)
        chunk["review_system"] = review.SYSTEM_TMPL.format(stylesheet=style)
        if any(p["text"] == GAP for p in chunk["paragraphs"]):
            rule = ("\nIDs ending in -partN are fragments separated by missing scan text. "
                    "Translate only visible words. Keep fragments incomplete. Never supply "
                    "missing words, join adjacent entries, add ellipses or explain the gap.")
            chunk["draft_system"] += rule
            chunk["review_system"] += rule + (
                " Review fragments in isolation. An unfinished phrase is correct. Never introduce "
                "a name, fact or qualifier absent from that specific fragment, even if a nearby "
                "passage suggests it. Do not repair missing grammar at a fragment boundary.")
        chunk["context"] = translate.chunk_user_prompt(chunk, synopses, book)
        key = checkpoint_key(chunk["key"], chunk["draft_system"], chunk["review_system"],
                             draft_settings, review_settings, chunk["context"])
        keyed.append((key, chunk))

    def work(chunk):
        original = {p["id"]: p["text"] for p in chunk["paragraphs"]}
        draft_system, review_system = chunk["draft_system"], chunk["review_system"]
        context = chunk["context"]
        draft_key = checkpoint_key(chunk["key"], draft_system, draft_settings, context)
        draft = cached_call(engine, "translate", draft_key,
                            lambda: translate.translate_chunk(engine, draft_system, chunk, synopses, book),
                            lambda data: validate_text_map(original, data),
                            normalize=lambda data: normalize_cached_text_map(original, data))
        review_key = checkpoint_key(chunk["key"], review_system, review_settings, context, draft)
        patches = cached_call(engine, "review", review_key,
                              lambda: review.review_chunk(engine, review_system, chunk, draft,
                                                          translate.chunk_context(chunk, synopses, book)),
                              lambda data: validate_text_map(original, data, partial=True),
                              normalize=lambda data: normalize_cached_text_map(original, data, partial=True))
        reviewed = {**draft, **patches}
        suspects = suspect_entries(original, reviewed, language)
        if suspects:
            if reviewed == original:
                # A complete echo also leaves short headings in the source language.
                suspects = list(original)
            # Do not bill an entire chapter again for a single copied paragraph.
            repair = {**chunk, "paragraphs": [p for p in chunk["paragraphs"] if p["id"] in suspects]}
            # A generated style sheet may itself have requested verbatim text.
            instruction = ("A prior translation left source prose untranslated or severely shortened. "
                           "Render every sentence in full Czech including captions and author notes. "
                           "Translate the document title into Czech. "
                           "Keep acronyms and personal names intact.")
            engine.checkpoint_wait()
            corrected = translate.translate_chunk(engine, translate.SYSTEM_TMPL.format(stylesheet=instruction),
                                                   repair, synopses, book)
            engine.checkpoint_wait()
            corrected.update(review.review_chunk(engine, review.SYSTEM_TMPL.format(stylesheet=instruction), repair, corrected,
                                                  translate.chunk_context(repair, synopses, book)))
            patches = {**patches, **corrected}
            if suspect_entries(original, {**draft, **patches}, language):
                raise BookTrError("validation", f"Untranslated or incomplete prose in {suspects[:5]}")
        return {"draft": draft, "patches": patches}

    # One worker performs one API call at a time; the total draft+review request
    # concurrency is the configured bound, rather than two independent pools.
    def validate_chunk(chunk, data):
        original = {p["id"]: p["text"] for p in chunk["paragraphs"]}
        validate_text_map(original, data["draft"])
        validate_text_map(original, data["patches"], partial=True)
        if suspect_entries(original, {**data["draft"], **data["patches"]}, language):
            raise ValueError("incomplete translation checkpoint")

    def normalize_chunk(chunk, data):
        original = {p["id"]: p["text"] for p in chunk["paragraphs"]}
        return {**data, "draft": normalize_cached_text_map(original, data["draft"]),
                "patches": normalize_cached_text_map(original, data["patches"], partial=True)}

    # Start the longest draft/review pairs first. Accumulate in book order.
    scheduled = sorted(keyed, key=lambda pair: -sum(len(p["text"]) for p in pair[1]["paragraphs"]))
    parts = engine.run_chunks("translate", scheduled, work, validate=validate_chunk, normalize=normalize_chunk)
    drafted = defaultdict(list)
    reviewed = defaultdict(list)
    for key, chunk in keyed:
        for p in chunk["paragraphs"]:
            ident = p.get("source_id", p["id"])
            text = parts[key]["draft"][p["id"]]
            drafted[ident].append(text)
            reviewed[ident].append(parts[key]["patches"].get(p["id"], text))
    draft = {key: fixed[key] if key in fixed else " ".join(drafted[key]) for key in source}
    patches = {key: " ".join(values) for key, values in reviewed.items() if values != drafted[key]}
    try:
        validate_text_map(source, draft)
        validate_text_map(source, patches, partial=True)
    except ValueError as exc:
        raise BookTrError("unknown", f"Invalid translation checkpoint: {exc}") from exc
    if not whole:
        patches.update(review.review_headings(engine, book, draft, patches))
    validate_text_map(source, {**draft, **patches})
    job.write_json("draft.json", draft)
    job.write_json("patches.json", patches)
    return {**draft, **patches}
