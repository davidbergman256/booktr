"""Fáze 4 — sloučení: deterministické, bez modelu.

final = draft přepsaný patchi z revize. Validace: každé ID z book.json má
právě jeden neprázdný český odstavec; patche s vymyšlenými ID se zahazují.
"""
from __future__ import annotations

from ..errors import BookTrError
from .validation import source_entries, validate_text_map


def merge_book(book: dict, draft: dict, patches: dict) -> dict:
    try:
        source = source_entries(book)
        final = {key: patches.get(key) if str(patches.get(key, "")).strip() else draft.get(key)
                 for key in source}
        return validate_text_map(source, final)
    except ValueError as exc:
        raise BookTrError("validation", str(exc)) from exc


def run(engine):
    job = engine.job
    engine.report("merge", 0, 1)
    final = merge_book(
        job.read_json("book.json"),
        job.read_json("draft.json"),
        job.read_json("patches.json"),
    )
    job.write_json("final.json", final)
    engine.report("merge", 1, 1)
    return final
