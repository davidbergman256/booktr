"""A model that echoes terse English must not produce a "Czech" book.

Logs, field notes and recipes are written in a clipped register ("Wind SW,
fresh breeze. Heavy swell westward.") with almost none of the function words
the copied-English detector counts per paragraph. When most of that prose
comes back unchanged, the paragraphs are retried once and the book is then
refused, instead of publishing the English as "(česky).pdf".
"""
from __future__ import annotations

import pytest
import typst

from booktr.engine import Engine
from booktr.engine.validation import suspect_entries
from booktr.errors import BookTrError
from booktr.state import Job
from mock_api import MockApi

LOG = [
    "Wind SW, fresh breeze. Heavy swell westward. Weighed anchor 0600; cleared harbour mouth before 0730.",
    "Barometer steady, 29.8 inches. Sky overcast, visibility fair. Course set WNW toward Fastnet light.",
    "Cook down sick; mate took galley duty. Supper: salt pork, ship biscuit, strong tea.",
    "Midnight: wind backing south. Shortened sail, double watch posted. Lamps trimmed, bilge pumped dry.",
    "Fog dense since dawn. Foghorn sounded every two minutes. Lookout doubled, speed reduced.",
    "Clear cold morning. Ice astern, sea open ahead. Course restored WNW.",
]


def test_echoed_terse_prose_is_suspect_but_kept_quotes_and_names_are_not():
    source = {f"p{i}": text for i, text in enumerate(LOG)}
    assert suspect_entries(source, source, "en") == list(source)
    translated = {key: f"Přeloženo {i}: vítr, moře, kurz." for i, key in enumerate(source)}
    assert not suspect_entries(source, translated, "en")
    # One motto kept in the original among translated prose is legitimate.
    kept = {**translated, "p2": LOG[2]}
    assert not suspect_entries(source, kept, "en")
    # Names, titles and references stay unchanged without raising suspicion.
    names = {"a": "Schooner Marigold: Sea Log, 1907", "b": "Captain John Harris RN",
             "c": "Oxford University Press, London, 1907."}
    assert not suspect_entries({**source, **names}, {**translated, **names}, "en")
    # Non-English books keep their own rules.
    assert not suspect_entries(source, source, "cs")


def test_echoing_model_is_retried_then_refused_without_a_czech_pdf(tmp_path, config):
    body = "\n\n".join(LOG[:3]) + "\n\n= 13 May 1907\n\n" + "\n\n".join(LOG[3:])
    source = tmp_path / "Sea Log.pdf"
    source.write_bytes(typst.compile(("= 12 May 1907\n\n" + body).encode("utf-8")))
    job = Job.from_pdf(source, tmp_path / "jobs")
    api = MockApi()
    api.translate = lambda text: text
    config.output_dir = str(tmp_path / "out")
    with pytest.raises(BookTrError) as caught:
        Engine(job, api, config).run()
    assert caught.value.code == "validation"
    # One draft and one repair request (each reviewed), not an endless loop.
    assert api.call_count("TRANSLATE") == 2
    assert not any((tmp_path / "out").rglob("*.pdf"))
    assert not job.exists("final.json")
