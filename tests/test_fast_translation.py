"""Coverage, recovery and cost invariants for the default translation path."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
import typst

from booktr.api import ApiClient, concurrency_limit
from booktr.config import Config
from booktr.engine import Engine, pipeline, review, segment, stylesheet, translate
from booktr.engine.validation import source_entries, suspect_entries
from booktr.errors import BookTrError
from booktr.state import Job
from booktr.usage import Usage
from mock_api import MockApi, _paragraphs_from


def test_usage_distinguishes_cache_reads_writes_and_unknown_prices():
    meter = Usage()
    details = SimpleNamespace(cached_tokens=100, cache_write_tokens=300)
    count = SimpleNamespace(prompt_tokens=1000, completion_tokens=200, prompt_tokens_details=details)
    meter.add("gpt-6-luna", "REVIEW", count)
    assert meter.report()["estimated_usd"] == pytest.approx((60 + 1 + 37.5 + 100) / 1e6)
    meter.add("custom-model", "REVIEW", count)
    assert meter.report()["estimated_usd"] is None
    assert meter.report()["input_tokens"] == 2000
    assert meter.report()["output_tokens"] == 400


def test_auto_concurrency_and_shared_throttle(config):
    assert concurrency_limit({}) is None
    def budget(rpm, tpm):
        return concurrency_limit({"x-ratelimit-limit-requests": str(rpm), "x-ratelimit-limit-tokens": str(tpm)})
    assert budget(12, 5000) == 1
    assert budget(1200, 240000) == 4
    assert budget(10000, 10000000) == 160
    api = ApiClient(config)
    assert api.capacity == 8
    api._limits["gpt-6-luna"] = 96
    assert api.capacity == 96
    api._backoff(1)
    api._backoff(1)
    assert api.capacity == 48
    assert ApiClient(replace(config, translation_workers=2)).capacity == 2
    with pytest.raises(ValueError):
        Config(translation_workers=0)


def test_review_spans_use_original_offsets_and_reject_ambiguous_edits():
    assert review._apply_edits("Mira má doma knihu.", [
        ["knihu", "Mira"], ["Mira", "Petra"], ["doma", "v tašce"],
    ]) == "Petra má v tašce Mira."
    for changes in ([["x", "y"]], [["aa", "b"]], [["aaab", "a"], ["ab", "b"]], [42], []):
        with pytest.raises(ValueError):
            review._apply_edits("aaab", changes)


def test_review_rechecks_a_new_inconsistent_speaker_without_changing_other_dialogue(fake_engine):
    draft = "„Já jen usoudil, že je to on, protože jsem ho pokládal za přítele a věděl jsem o tom.“"
    edits = draft.replace("usoudil", "pojala podezření")
    assert review._review_changed_speaker(draft, edits)
    assert not review._review_changed_speaker(draft, draft.replace("usoudil", "pojal podezření"))
    assert not review._review_changed_speaker(draft, draft + " „Byla jsem doma,“ řekla.")
    assert not review._review_changed_speaker(draft, draft.replace("jen", "docela"))
    seen = []

    class Editor:
        def complete(self, model, system, user, **kwargs):
            seen.append(list(_paragraphs_from(user, "SOURCE PARAGRAPHS_JSON:")))
            if len(seen) == 1:
                return json.dumps({"a": [["usoudil", "pojala podezření"]], "b": "Konec."})
            assert "first-person" in system
            return json.dumps({"a": draft.replace("usoudil", "pojal podezření")})

    fake_engine.api = Editor()
    chunk = {"key": "test", "paragraphs": [{"id": "a", "text": "I only suspected it was him."},
                                           {"id": "b", "text": "The end."}]}
    result = review.review_chunk(fake_engine, "[REVIEW]", chunk, {"a": draft, "b": "Konec"})
    assert seen == [["a", "b"], ["a"]]
    assert "pojal podezření" in result["a"] and result["b"] == "Konec."


def test_only_the_bad_edit_is_sent_for_full_recheck(fake_engine):
    calls = []

    class Reviewer:
        def complete(self, model, system, user, **kwargs):
            keys = set(_paragraphs_from(user, "SOURCE PARAGRAPHS_JSON:"))
            calls.append(keys)
            if len(calls) == 1:
                return json.dumps({"a": [["velká", "malá"]], "b": [["les", "park"]]})
            return json.dumps({"b": "Les a park."})

    fake_engine.api = Reviewer()
    chunk = {"key": "test", "paragraphs": [{"id": "a", "text": "A small book."},
                                           {"id": "b", "text": "The forest and park."}]}
    result = review.review_chunk(fake_engine, "[REVIEW]", chunk, {"a": "Je velká.", "b": "les a les."})
    assert result == {"a": "Je malá.", "b": "Les a park."}
    assert calls == [{"a", "b"}, {"b"}]


def test_only_the_paragraph_with_an_invented_footnote_retries(fake_engine, sample_book):
    calls = []

    class Translator:
        def complete(self, model, system, user, **kwargs):
            keys = set(_paragraphs_from(user, "PARAGRAPHS_JSON:"))
            calls.append(keys)
            if len(calls) == 1:
                return json.dumps({"a": "Les.", "b": "Řeka.[[FN:fake]]"})
            return json.dumps({"b": "Řeka."})

    fake_engine.api = Translator()
    chunk = {"key": "test", "chapter": "ch01", "paragraphs": [
        {"id": "a", "text": "The forest."}, {"id": "b", "text": "The river."}]}
    assert translate.translate_chunk(fake_engine, "[TRANSLATE]", chunk, {}, sample_book) == {"a": "Les.", "b": "Řeka."}
    assert calls == [{"a", "b"}, {"b"}]


def test_untranslated_sentences_and_severe_omissions_are_detected():
    source = {"a": "The coach had already left before I reached the gate.",
              "b": "Jane Austen", "c": "The story continues here. " * 30}
    result = {"a": "Zastavil se. The coach had already left before I reached the gate.",
              "b": "Jane Austen", "c": "Konec."}
    assert suspect_entries(source, result, "en") == ["a", "c"]
    assert not suspect_entries(source, result, "cs")
    assert not suspect_entries({"title": "New York"}, {"title": "New York"}, "en")


def test_copied_english_is_retranslated_and_reviewed_in_isolation(fake_engine):
    bad = "The coach had already left before I reached the gate."
    book = segment.build_book([bad + "\n\nI stopped and looked back."], "Journey", "en")
    fake_engine.job.write_json("book.json", book)
    calls = []

    class Retry(MockApi):
        def complete(self, model, system, user, **kwargs):
            if system.startswith("[TRANSLATE]"):
                rows = _paragraphs_from(user, "PARAGRAPHS_JSON:")
                calls.append(tuple(rows))
                if len(calls) == 1:
                    return json.dumps({"book-title": "Cesta", "ch01-p001": bad, "ch01-p002": "Zastavil jsem se a ohlédl."})
                return json.dumps({"ch01-p001": "Když jsem dorazil k bráně, dostavník už byl pryč."})
            return super().complete(model, system, user, **kwargs)

    fake_engine.api = Retry()
    stylesheet.run(fake_engine)
    final = pipeline.run(fake_engine)
    assert len(calls) == 2 and calls[-1] == ("ch01-p001",)
    assert fake_engine.api.call_count("REVIEW") == 2
    assert "dostavník" in final["ch01-p001"]
    assert pipeline.run(fake_engine) == final
    assert len(calls) == 2


def test_split_long_entry_is_reassembled_in_source_order_with_notes(fake_engine):
    original = ("První věta. " * 219 + "Odkaz[[FN:n1]] na poznámku. " + "Další věta. " * 620).strip()
    book = {"title": "Test", "source_lang": "en", "chapters": [{"heading": "", "id": "ch01",
            "paragraphs": [{"id": "p", "text": original}]}],
            "footnotes": [{"id": "n1", "label": "1", "text": "Původní poznámka."}]}
    fake_engine.job.write_json("book.json", book)
    fake_engine.api.translate = lambda text: text
    stylesheet.run(fake_engine)
    plan = translate.plan_chunks(book, fake_engine.config)
    assert max(sum(len(p["text"].split()) for p in chunk["paragraphs"]) for chunk in plan) <= 350
    assert sum("source_id" in p for c in plan for p in c["paragraphs"]) >= 5
    final = pipeline.run(fake_engine)
    assert final == source_entries(book)
    assert list(final) == ["book-title", "p", "n1"]
    assert fake_engine.api.call_count("TRANSLATE") == fake_engine.api.call_count("REVIEW")
    assert final["p"].count("[[FN:n1]]") == 1


def test_repeated_czech_words_do_not_trigger_mixed_language_repair():
    original = {"p": "On by to chtěl odnést do lesa, ale neví, jak na to."}
    assert not suspect_entries(original, original, "unknown")
    mixed = {"note": "The train had left."}
    assert suspect_entries(mixed, mixed, "unknown") == ["note"]


def test_short_english_captions_are_checked_even_on_an_illustration_only_page():
    source = {"a": "Figure 2. York", "b": "Chapter IX", "c": "The river", "d": "The Times",
              "e": "Table of Contents", "f": "The End.", "g": "Bath"}
    assert suspect_entries(source, source, "en") == ["a", "b", "c", "e", "f"]
    assert suspect_entries(source, source, "unknown") == ["a", "b", "e", "f"]
    translated = {**source, "a": "Obrázek 2. York", "b": "Kapitola IX", "c": "Řeka", "e": "Obsah", "f": "Konec."}
    assert not suspect_entries(source, translated, "en")


def test_chapter_label_harmonization_keeps_roman_numbers_without_a_request(fake_engine):
    book = segment.build_book(["Chapter XVII.\n\nOne paragraph.\n\nChapter XVIII\n\nAnother paragraph."],
                              "Book", "en")
    result = review.review_headings(fake_engine, book,
                                   {"book-title": "Kniha", "ch01-h000": "VII", "ch02-h000": "18"}, {})
    assert result == {"ch01-h000": "Kapitola XVII", "ch02-h000": "Kapitola XVIII"}
    assert not fake_engine.api.calls


def test_previous_false_cover_migrates_and_damaged_manuscript_rebuilds_offline(tmp_path, config):
    source = tmp_path / "Book.pdf"
    source.write_bytes(typst.compile(b"= Chapter I\n\nThe first chapter begins with a journey across the mountains."))
    job = Job.from_pdf(source, tmp_path / "jobs")
    api = MockApi()
    api.translate = lambda text: {"Chapter I": "Kapitola I", "Book": "Kniha"}.get(text, "První kapitola začíná cestou přes hory.")
    config.output_dir = str(tmp_path / "old-out")
    Engine(job, api, config).run()
    expected = job.read_json("final.json")
    from PIL import Image
    Image.new("RGB", (80, 100), "white").save(job.dir / "assets" / "cover.png")
    book = job.read_json("book.json")
    pages = job.read_json("pages.json")
    book["cover"] = pages[0]["cover"] = {"id": "cover", "path": "assets/cover.png", "source_page": 1}
    job.write_json("book.json", book)
    job.write_json("pages.json", pages)
    job.write_json("fingerprints.json", {"extraction": "v8", "translation": "old-completed-review"})
    cfg = replace(config, openai_api_key="", output_dir=str(tmp_path / "new-out"))
    offline = ApiClient(cfg)
    assert Engine(job, offline, cfg).run().is_file()
    assert job.read_json("book.json")["cover"] is None
    assert job.read_json("final.json") == expected
    job.write_text("final.json", "corrupt")
    job.write_json("draft.json", {})
    assert Engine(job, offline, cfg).run().is_file()
    assert job.read_json("final.json") == expected
    assert job.read_json("usage.json")["by_stage"] == []


def test_source_without_note_anchor_stops_before_translation(fake_engine, sample_book):
    sample_book["footnotes"] = [{"id": "note1", "label": "1", "text": "Unlinked note"}]
    fake_engine.job.write_json("book.json", sample_book)
    with pytest.raises(BookTrError, match="unanchored footnotes"):
        pipeline.run(fake_engine)
    assert not fake_engine.api.calls


@pytest.mark.parametrize("broken", ["{", "null", '{"chapters": []}'])
def test_recover_book_index_without_rebilling(job, config, broken):
    job.source_pdf.write_bytes(typst.compile(b"The last train had already left the station."))
    config.output_dir = str(job.dir / "export")
    api = MockApi()
    api.translate = lambda text: "Poslední vlak už odjel."
    Engine(job, api, config).run()
    expected = job.read_json("book.json")
    job.write_text("book.json", broken)
    offline = replace(config, openai_api_key="")
    assert Engine(job, ApiClient(offline), offline).run().is_file()
    assert job.read_json("book.json") == expected
    assert job.read_json("usage.json")["by_stage"] == []


CZECH_DIALOGUE = ("Na druhém břehu sekal trávu starý muž v klobouku. Tomáš ho poznal až podle hlasu, "
                  "když na něj zavolal: „To jsi ty, Tomáši? No to se podívejme, kdo se nám vrátil.“")
CZECH_THOUGHT = ("„Myslel jsem, že by tu už nikdo nebyl,“ řekl Tomáš, když přešel most. "
                 "Sedl si do trávy pod jabloň a poprvé po letech necítil spěch.")


def test_czech_paragraphs_of_an_english_labelled_book_are_not_copied_english():
    # Language samples can label an already-Czech or a Czech/English parallel
    # book "en"; Czech prose returned unchanged must not count as English
    # because it contains to/no/by/do.
    english = "The coach had already left before I reached the gate."
    source = {"a": CZECH_DIALOGUE, "b": CZECH_THOUGHT, "c": english, "d": "Kapitola druhá: Mlýn",
              "e": "When Dvořák came back, he did not know the road to the mill."}
    assert suspect_entries(source, source, "en") == ["c", "e"]
    echoed = {key: f"CZ: {text}" for key, text in source.items()}
    assert suspect_entries(source, echoed, "en") == ["c", "e"]
    translated = {**source, "c": "Dostavník už odjel.", "e": "Když se Dvořák vrátil, neznal cestu k mlýnu."}
    assert not suspect_entries(source, translated, "en")
    # An English sentence pasted into a Czech translation is still caught.
    assert suspect_entries(source, {**translated, "c": "Odjel. " + english}, "en") == ["c"]


def test_already_czech_book_labelled_english_is_delivered_without_repair(fake_engine):
    book = segment.build_book([f"Kapitola první\n\n{CZECH_DIALOGUE}\n\n{CZECH_THOUGHT}"], "Zahrada", "en")
    fake_engine.job.write_json("book.json", book)
    stylesheet.run(fake_engine)
    final = pipeline.run(fake_engine)
    assert final["ch01-p001"] == f"CZ: {CZECH_DIALOGUE}"
    assert final["ch01-p002"] == f"CZ: {CZECH_THOUGHT}"
    assert fake_engine.api.call_count("TRANSLATE") == fake_engine.api.call_count("REVIEW") == 1
