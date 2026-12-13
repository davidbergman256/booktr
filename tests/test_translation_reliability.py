import json
from dataclasses import replace

import pytest

from booktr import config, selftest
from booktr.api import ApiClient, MAX_ATTEMPTS
from booktr.engine import Engine, pipeline, segment, stylesheet, translate
from booktr.errors import BookTrError
from mock_api import MockApi, _paragraphs_from


def test_packaged_translation_uses_real_sdk_offline(tmp_path):
    selftest._translation_self_test(tmp_path)


def test_changed_review_effort_reuses_drafts_without_reusing_edits(fake_engine):
    class Recorder(MockApi):
        def __init__(self):
            super().__init__()
            self.efforts = []

        def complete(self, model, system, user, **kwargs):
            if system.startswith("[REVIEW]"):
                self.efforts.append(kwargs["reasoning_effort"])
            return super().complete(model, system, user, **kwargs)

    engine = fake_engine
    api = engine.api = Recorder()
    api.translate = lambda text: "Dopis." if text == "Letter" else "Zavřela oči."
    book = segment.build_book(["She closed her eyes."], "Letter", "en")
    engine.job.write_json("book.json", book)
    stylesheet.run(engine)
    pipeline.run(engine)
    engine.config = replace(engine.config, reasoning_effort="low")
    pipeline.run(engine)
    pipeline.run(engine)
    assert api.efforts == ["none", "low"]
    assert api.call_count("TRANSLATE") == 1


@pytest.mark.parametrize("pin,expected", [(False, "gpt-6-luna"), (True, "gpt-6.1-sol")])
def test_upgrade_previous_defaults_without_editing_private_files(tmp_path, monkeypatch, pin, expected):
    path = tmp_path / "config.json"
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    monkeypatch.setenv("BOOKTR_CONFIG_FILE", str(path))
    raw = json.dumps({"model_draft": "gpt-6-luna", "model_review": "gpt-6.1-sol", "pin_models": pin})
    path.write_text(raw)
    assert config.load_config(validate=False).model_review == expected
    assert path.read_text() == raw


def test_completed_sol_job_is_not_retranslated(tmp_path, config, fake_engine):
    import typst

    job = fake_engine.job
    job.source_pdf.write_bytes(typst.compile(b"The train had left the station when Nora finally arrived."))
    fake_engine.api.translate = lambda text: ("Když Nora konečně dorazila, vlak už odjel."
                                              if "Nora" in text else text)
    config.output_dir = str(tmp_path)
    old = replace(config, model_review="gpt-6.1-sol")
    Engine(job, fake_engine.api, old).run()
    paid = list(fake_engine.api.calls)
    Engine(job, fake_engine.api, config).run()
    assert fake_engine.api.calls == paid
    Engine(job, fake_engine.api, replace(config, pin_models=True)).run()
    assert fake_engine.api.call_count("REVIEW") == 2
    assert fake_engine.api.call_count("TRANSLATE") == 1


@pytest.mark.parametrize("name,code", [("PermissionDeniedError", "model"), ("NotFoundError", "model"),
                                       ("AuthenticationError", "auth"), ("BadRequestError", "request")])
def test_permanent_failure_stops_at_first_language_request(fake_engine, name, code, monkeypatch):
    client = ApiClient(fake_engine.config)
    fake_engine.api = client
    calls = []

    def fail(*args):
        calls.append(1)
        raise type(name, (Exception,), {})("private-key")

    monkeypatch.setattr(client, "_request", fail)
    with pytest.raises(BookTrError) as error:
        segment._source_language(fake_engine, ["The original story is in English. " * 300])
    assert error.value.code == code
    assert "private-key" not in str(error.value)
    assert len(calls) == 1


def test_continual_tls_failure_after_successful_tcp_probe_is_bounded(monkeypatch, config):
    client = ApiClient(config)
    attempts = []

    def fail(*args):
        attempts.append(1)
        raise ConnectionError()

    monkeypatch.setattr(client, "_request", fail)
    monkeypatch.setattr(client, "_wait_until_online", client.offline.clear)
    monkeypatch.setattr(client.cancel_event, "wait", lambda _: False)
    with pytest.raises(BookTrError, match="network"):
        client.complete("model", "system", "user")
    assert len(attempts) == MAX_ATTEMPTS


def test_one_request_per_pass_keeps_notes_and_never_duplicates_source(fake_engine, sample_book):
    class RecordingApi(MockApi):
        def complete(self, model, system, user, **kwargs):
            if system.startswith("[REVIEW]"):
                assert user.count("Alice went to the woods.") == 2  # source plus mock draft
                assert user.count("PARAGRAPHS_JSON:") == 1
                assert "Original author note" in user
            return super().complete(model, system, user, **kwargs)

    sample_book["chapters"][0]["paragraphs"][0]["text"] += "[[FN:n1]]"
    sample_book["footnotes"] = [{"id": "n1", "text": "Original author note"}]
    fake_engine.api = RecordingApi()
    fake_engine.job.write_json("book.json", sample_book)
    stylesheet.run(fake_engine)
    final = pipeline.run(fake_engine)
    assert fake_engine.api.calls == ["TRANSLATE", "REVIEW"]
    assert final["n1"] == "CZ: Original author note"
    assert "[[FN:n1]]" in final["ch01-p001"]


def test_truncated_draft_retries_as_smaller_maps(fake_engine, sample_book):
    class LimitedApi(MockApi):
        def complete(self, model, system, user, **kwargs):
            source = _paragraphs_from(user, "PARAGRAPHS_JSON:")
            assert kwargs["json_mode"]["required"] == list(source)
            if len(source) > 1:
                raise BookTrError("truncated")
            return super().complete(model, system, user, **kwargs)

    fake_engine.api = LimitedApi()
    chunk = translate.build_chunks(sample_book)[0]
    result = translate.translate_chunk(fake_engine, "[TRANSLATE]", chunk, {}, sample_book)
    assert set(result) == {p["id"] for p in chunk["paragraphs"]}


def test_medium_book_shares_one_analysis(fake_engine, sample_book):
    sample_book["chapters"][0]["paragraphs"][0]["text"] = "The long walk home. " * 400
    fake_engine.job.write_json("book.json", sample_book)
    stylesheet.run(fake_engine)
    stylesheet.run(fake_engine)
    assert fake_engine.api.calls == ["STYLESHEET"]
    assert "Alice" in fake_engine.job.read_text("stylesheet.md")


def test_chapter_guides_keep_local_evidence_and_changing_relationships(sample_book):
    canonical = {"style": "Voice", "character_context": "Alias",
                 "glossary": [{"term": "Alice", "czech": "Alenka"}, {"term": "Village", "czech": "Vesnice"},
                              {"term": "Irrelevant", "czech": "X" * 9000}],
                 "register": [{"pair": "John -> Eva", "form": "contextual", "note": "After wedding."},
                              {"pair": "Bob -> Alice", "form": "ty"}]}
    profiles = [{"chapter": "ch01", "glossary": [{"term": "Village"}], "register": [{"pair": "Bob -> Alice"}]}]
    guides = stylesheet.chapter_guides(sample_book, profiles, canonical)
    assert "Alenka" in guides["ch01"] and "Vesnice" in guides["ch01"]
    assert "Bob -> Alice" in guides["ch01"] and "Bob -> Alice" not in guides["ch02"]
    assert all("After wedding." in s and "Alias" in s and "Irrelevant" not in s for s in guides.values())


def test_invented_review_ids_trigger_smaller_reviews(fake_engine, sample_book):
    from booktr.engine import review

    class LimitedEditor:
        def complete(self, model, system, user, **kwargs):
            source = _paragraphs_from(user, "SOURCE PARAGRAPHS_JSON:")
            if len(source) > 1:
                return '{"invented":"Bad patch"}'
            return json.dumps({next(iter(source)): "Opraveno."})

    fake_engine.api = LimitedEditor()
    chunk = translate.build_chunks(sample_book)[0]
    draft = {p["id"]: "Překlad." for p in chunk["paragraphs"]}
    result = review.review_chunk(fake_engine, "[REVIEW]", chunk, draft)
    assert result == {key: "Opraveno." for key in draft}
