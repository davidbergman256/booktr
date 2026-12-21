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
    assert suspect_entries(source, result, "en") == ["a", "b", "c"]
    assert not suspect_entries(source, result, "cs")
    assert suspect_entries({"title": "New York"}, {"title": "New York"}, "en") == ["title"]


def test_italian_prose_is_rejected_even_when_only_punctuation_changed():
    source = {"p": "Il cielo era quella parte della terra che non si poteva toccare."}
    assert suspect_entries(source, {"p": source["p"][:-1]}, "it") == ["p"]
    assert not suspect_entries(source, {"p": "Nebe bylo tou částí země, které se nedalo dotknout."}, "it")


def test_scan_gaps_survive_translation_and_review(fake_engine):
    from booktr.engine.document import display_text
    from booktr.engine.validation import validate_text_map

    text = "The road van[illegible]ed into [illegible] fog."
    book = segment.build_book([text], "Journey", "en")
    fake_engine.job.write_json("book.json", book)
    fake_engine.api.translate = {"Journey": "Cesta", "The road": "Cesta", "into": "do", "fog.": "mlhy."}.__getitem__
    stylesheet.run(fake_engine)
    final = pipeline.run(fake_engine)
    assert display_text(final["ch01-p001"]) == "Cesta … do … mlhy."
    with pytest.raises(ValueError, match="gaps"):
        validate_text_map({"p": text}, {"p": "Cesta zmizela v mlze."})


def test_copied_english_is_retranslated_and_reviewed_in_isolation(fake_engine):
    bad = "The coach had already left before I reached the gate."
    book = segment.build_book([bad + "\n\nI stopped and looked back."], "Journey", "en")
    fake_engine.job.write_json("book.json", book)
    calls = []

    class Retry(MockApi):
        def complete(self, model, system, user, **kwargs):
            if system.startswith("[CHECK]"):
                assert list(json.loads(user)) == ["ch01-p001"]
                return '{"ch01-p001":"repair"}'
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


def test_copied_text_is_routed_to_editor_regardless_of_language_guess():
    original = {"p": "On by to chtěl odnést do lesa, ale neví, jak na to."}
    assert suspect_entries(original, original, "unknown") == ["p"]
    mixed = {"note": "The train had left."}
    assert suspect_entries(mixed, mixed, "unknown") == ["note"]


def test_short_english_captions_are_checked_even_on_an_illustration_only_page():
    source = {"a": "Figure 2. York", "b": "Chapter IX", "c": "The river", "d": "The Times",
              "e": "Table of Contents", "f": "The End.", "g": "Bath"}
    assert suspect_entries(source, source, "en") == list(source)
    assert suspect_entries(source, source, "unknown") == list(source)
    translated = {**source, "a": "Obrázek 2. York", "b": "Kapitola IX", "c": "Řeka", "e": "Obsah", "f": "Konec."}
    assert suspect_entries(source, translated, "en") == ["d", "g"]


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


def test_failed_repair_pinpoints_the_remaining_paragraph_and_pdf_pages(fake_engine):
    import pytest
    from booktr.errors import BookTrError, diagnostic
    from booktr.engine import pipeline

    book = {"title": "Název", "source_lang": "en", "chapters": [
        {"id": "ch01", "heading": "", "paragraphs": [
            {"id": "ch01-p001", "text": "The train had already left.", "source_pages": [7, 8]},
            {"id": "ch01-p002", "text": "Jan", "source_pages": [9]}]}]}
    fake_engine.job.write_json("book.json", book)
    fake_engine.job.write_json("synopses.json", {})
    class Untranslated(MockApi):
        def translate(self, text):
            return text

        def complete(self, model, system, user, **kw):
            if system.startswith("[CHECK]"):
                return json.dumps({k: "repair" if k == "ch01-p001" else "keep" for k in json.loads(user)})
            return super().complete(model, system, user, **kw)

    fake_engine.api = Untranslated()
    with pytest.raises(BookTrError) as failed:
        pipeline.run(fake_engine)
    report = diagnostic(failed.value, {"stage": "translate"})
    assert "ch01-p001" in report and "ch01-p002" not in report
    assert "Strany PDF: 7, 8" in report and "Část: ch01-0" in report
    assert "train" not in report


def test_bibliographical_imprints_and_surrounding_english_reach_the_editor():
    note = ("7. J. Doe, The History and Future of the Railway (Boston: Hill Press, 1982); "
            "Doe, The Railway and the Life of the City (London: South Bank, 1991).")
    prose = "The train had already left before they could reach the station."
    source = {"ref": note, "mixed": note + " " + prose, "short": note + " They had left."}
    assert suspect_entries(source, source, "en") == list(source)
    assert suspect_entries(source, {"ref": note, "mixed": note + " Vlak už odjel, než dorazili na nádraží.",
                                        "short": note + " Už odešli."}, "en") == list(source)
    assert suspect_entries({"ref": note}, {"ref": "7. Doe."}, "en") == ["ref"]
