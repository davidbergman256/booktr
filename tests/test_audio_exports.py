"""Cloud narration, cost barriers, chapter fidelity and resumable exports."""
import io
import json
import subprocess
import threading
import wave

import pytest

from booktr import config as settings
from booktr.audio import run_saved, service
from booktr.audio.providers import PcmAudio, make_provider
from booktr.config import Config
from booktr.errors import BookTrError


def _wav(rate=16000):
    data = io.BytesIO()
    with wave.open(data, "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", ""))
        audio.writeframes(b"\x02\x00" * 8000)
    return data.getvalue()


def test_new_reader_defaults_to_chirp_and_keeps_each_api_selection(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "app_dir", lambda: tmp_path)
    monkeypatch.setenv("BOOKTR_CONFIG_FILE", str(tmp_path / "config.json"))
    monkeypatch.setenv("BOOKTR_ENV_FILE", str(tmp_path / "absent.env"))
    cfg = settings.load_config(validate=False)
    assert cfg.voice_mode == "normal"
    for choice, model in (("normal", "chirp3-hd"), ("turbo", "eleven_v4_turbo"),
                          ("advanced", "eleven_v4"), ("flash", "eleven_flash_v2_5")):
        settings.save_preferences(Config(voice_mode=choice))
        cfg = settings.load_config(validate=False)
        assert cfg.voice_mode == choice
        provider = make_provider(cfg)
        try:
            assert provider.identity["model"] == model
        finally:
            provider.close()
    with pytest.raises(ValueError):
        Config(audio_workers="free")
    with pytest.raises(ValueError):
        Config(voice_mode="offline")


def test_truncated_even_number_of_samples_is_rejected():
    with pytest.raises(ValueError, match="Truncated"):
        PcmAudio.from_wav(_wav()[:-4])


def test_saved_translation_cannot_speak_untranslated_english(job):
    text = "The story that we read in the library was about a missing book."
    job.write_json("book.json", {"source_lang": "en", "chapters": [
        {"id": "ch01", "paragraphs": [{"id": "p", "text": text}]}]})
    job.write_json("final.json", {"p": text})
    with pytest.raises(BookTrError, match="untranslated"):
        run_saved(job, Config(), provider=object())


class VoiceForPlan:
    max_chars = 1800
    max_bytes = None
    spoken_pauses = True


def test_speech_plans_follow_note_anchor_order_and_clean_player_titles():
    book = {"chapters": [{"id": "ch01", "paragraphs": [
        {"id": "p", "text": "Příběh[[FN:z]][[FN:a]][[FN:z]]."},
        {"id": "art", "text": "[Illustration]"}]}], "footnotes": [{"id": k} for k in ("a", "b", "z")]}
    final = {"ch01-h000": "Kapitola XIV[[FN:b]]", "p": "Příběh[[FN:z]][[FN:a]][[FN:z]].",
             "a": "Třetí.", "b": "První.", "z": "Druhá.", "art": "[Ilustrace]"}
    [chunk] = service._plan(book, final, VoiceForPlan())
    assert chunk.chapter_title == "Kapitola XIV"
    assert chunk.text == "Kapitola 14. Poznámka: První. Příběh. Poznámka: Druhá. Poznámka: Třetí."


class Voice:
    identity = {"provider": "test", "sample_rate": 24000}
    max_chars = 24
    max_bytes = None
    uses_context = False

    def __init__(self):
        self.calls = []
        self.validations = 0

    def validate(self):
        self.validations += 1

    def synthesize(self, text, **kwargs):
        self.calls.append(text)
        return PcmAudio(b"\x01\x00" * 24000)


def _test_book():
    book = {"title": "Příběh", "chapters": [{"id": "ch01", "paragraphs": [{"id": "p"}]},
                                             {"id": "ch02", "paragraphs": [{"id": "q"}]}]}
    return book, {"p": "Začátek.", "q": "Konec."}


def test_exact_export_reuse_requires_intact_audio_and_sidecar(job, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    book, final = _test_book()
    voice = Voice()
    run = service.AudiobookService(job, Config(output_dir=str(tmp_path)), provider=voice).run
    output = run(book, final)
    original = output.read_bytes()
    sidecar = output.with_suffix(".chapters.json")
    metadata = sidecar.read_bytes()
    with monkeypatch.context() as m:
        m.setattr(service, "_wav_info", lambda *_: pytest.fail("opened a checkpoint"))
        m.setattr(service, "stitch_wav", lambda *_: pytest.fail("reassembled the same audio"))
        assert run(book, final) == output
    output.write_bytes(original[:-2] + b"\x00\x00")
    assert run(book, final).read_bytes() == original
    sidecar.write_bytes(metadata.replace(b"ch01", b"ch99"))
    run(book, final)
    assert sidecar.read_bytes() == metadata
    assert len(voice.calls) == 2 and voice.validations == 1
    final["book-title"] = "Jiný název"
    renamed = run(book, final)
    assert renamed != output and renamed.read_bytes() == original and len(voice.calls) == 2
    assert json.loads(renamed.with_suffix(".chapters.json").read_text())["title"] == "Jiný název"


def test_no_context_reuses_spoken_text_across_different_neighbors(job, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    book, final = _test_book()
    final.update(p="Začátek. Tato věta je stejná. Tma.", q="Světlo. Tato věta je stejná. Den.")
    voice = Voice()
    service.AudiobookService(job, Config(output_dir=str(tmp_path)), provider=voice).run(book, final)
    assert voice.calls.count("Tato věta je stejná.") == 1


def test_exact_export_from_the_same_library_does_not_bill_a_second_time(tmp_path, monkeypatch):
    from booktr import state
    root = tmp_path / "jobs"
    monkeypatch.setattr(state, "jobs_base_dir", lambda: root)
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    book, final = _test_book()
    config = Config(output_dir=str(tmp_path / "books"))
    saved = state.Job(root / ("a" * 40))
    imported = state.Job(root / "narration" / ("b" * 40))
    voice = Voice()
    voice.max_chars = 100
    output = service.AudiobookService(saved, config, provider=voice).run(book, final)
    first = saved.progress()
    second_voice = Voice()
    second_voice.max_chars = 100
    assert service.AudiobookService(imported, config, provider=second_voice).run(book, final) == output
    assert imported.progress()["audio_manifest_sha256"] == first["audio_manifest_sha256"]
    assert second_voice.validations == 0 and not second_voice.calls
    assert not (imported.dir / "audio").exists()
    # A different text with the same title does not match the trusted receipt.
    service.AudiobookService(imported, config, provider=second_voice).run(book, {**final, "q": "Opravený konec."})
    assert any("Opravený konec." in text for text in second_voice.calls)
    external = state.Job(tmp_path / "external" / ("c" * 40))
    assert not state.has_audio_receipt(external, first["audio_fingerprint"], first["audio_manifest_sha256"])


def test_real_direct_m4b_joins_checkpoints_and_preserves_chapters(job, tmp_path, monkeypatch):
    ffmpeg = service.find_ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg missing")
    monkeypatch.setattr(service, "stitch_wav", lambda *a, **kw: pytest.fail("made an intermediate WAV"))
    voice = Voice()
    events = []
    cfg = Config(output_dir=str(tmp_path / "Knihy s češtinou #1"))
    run = service.AudiobookService(job, cfg, lambda *args: events.append(args), provider=voice).run
    output = run(*_test_book())
    assert output.suffix == ".m4b" and not output.with_suffix(".wav").exists()
    assert events[-1] == ("encode", 100, 100) and ("encode", 0, 100) in events
    metadata = json.loads(output.with_suffix(".chapters.json").read_text())
    assert metadata["duration_ms"] == 2000 and metadata["chapters"][1]["start_ms"] == 1000
    data = subprocess.run([str(ffmpeg), "-xerror", "-i", str(output), "-map", "0:a:0", "-f", "s16le", "-"],
                          check=True, capture_output=True)
    assert abs(len(data.stdout) // 2 - 48000) < 1024
    assert b"Kapitola 1" in data.stderr and b"Kapitola 2" in data.stderr
    assert not list(job.dir.rglob("*.ffconcat"))
    assert not list(output.parent.glob(".bt-*"))
    monkeypatch.setattr(service, "_make_m4b", lambda *a, **kw: pytest.fail("encoded twice"))
    assert run(*_test_book()) == output


def _long_test_book():
    book = {"title": "Řeka", "chapters": [
        {"id": f"ch{index:02d}", "paragraphs": [{"id": f"p{index}"}]} for index in range(1, 13)]}
    return book, {f"p{index}": f"Část {index}." for index in range(1, 13)}


class OrderedVoice(Voice):
    def __init__(self):
        super().__init__()
        self.second = threading.Event()

    def synthesize(self, text, **kwargs):
        index = int(text.split()[-1].strip("."))
        if index == 1:
            assert self.second.wait(5)
        self.calls.append(index)
        if index == 2:
            self.second.set()
        return PcmAudio(bytes([0, index]) * (20000 + index))


def test_overlapped_encoding_has_the_same_pcm_order_as_rebuilding_from_saved_chunks(job, tmp_path, monkeypatch):
    ffmpeg = service.find_ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg missing")
    voice = OrderedVoice()
    cfg = Config(output_dir=str(tmp_path), audio_workers=3)
    run = service.AudiobookService(job, cfg, provider=voice).run
    encoded = []
    real = service._make_m4b

    def track(*a, **kw):
        encoded.append(bool(kw.get("encoded")))
        return real(*a, **kw)

    def decode(file):
        return subprocess.check_output([str(ffmpeg), "-v", "error", "-xerror", "-i", str(file),
                                        "-map", "0:a:0", "-f", "s16le", "-"])

    monkeypatch.setattr(service, "_make_m4b", track)
    output = run(*_long_test_book())
    assert output.suffix == ".m4b"
    assert voice.calls.index(2) < voice.calls.index(1)
    first = decode(output)
    assert abs(len(first) // 2 - sum(20000 + i for i in range(1, 13))) < 1024
    output.unlink()
    assert decode(run(*_long_test_book())) == first
    assert encoded == [True, False]
    assert len(voice.calls) == 12 and voice.validations == 1
    assert not list(job.dir.rglob("*.m4a"))


def test_failed_mux_falls_back_to_checkpoints_without_repeated_speech(job, tmp_path, monkeypatch):
    if not service.find_ffmpeg():
        pytest.skip("FFmpeg missing")
    real = service._make_m4b
    calls = []

    def fail_mux(*args, **kwargs):
        calls.append("encoded" in kwargs)
        return None if "encoded" in kwargs else real(*args, **kwargs)

    monkeypatch.setattr(service, "_make_m4b", fail_mux)
    voice = OrderedVoice()
    config = Config(output_dir=str(tmp_path), audio_workers=4)
    output = service.AudiobookService(job, config, provider=voice).run(*_long_test_book())
    assert output.suffix == ".m4b" and calls == [True, False] and len(voice.calls) == 12
    assert not list(job.dir.rglob(".bt-*"))


def test_narrator_failure_releases_the_streaming_encoder(job, tmp_path, monkeypatch):
    if not service.find_ffmpeg():
        pytest.skip("FFmpeg missing")
    config = Config(output_dir=str(tmp_path), audio_workers=4)
    voice = Voice()

    def fail(*a, **kw):
        raise BookTrError("audio_payment", "stopped")

    monkeypatch.setattr(voice, "synthesize", fail)
    with pytest.raises(BookTrError, match="audio_payment"):
        service.AudiobookService(job, config, provider=voice).run(*_long_test_book())
    assert not list(job.dir.rglob(".bt-*")) and not list(tmp_path.glob("*.m4b"))
    assert not any(t.name == "booktr-encoder" for t in threading.enumerate())


def test_caption_and_note_end_before_next_sentence_without_altering_source():
    book = {"images": [{"caption_id": "pic"}], "footnotes": [{"id": "a"}], "chapters": [
        {"id": "ch01", "paragraphs": [{"id": k} for k in ("p", "pic", "q")]}]}
    final = {"p": "Řeka[[FN:a]].", "a": "Údaj z roku 1814",
             "pic": "Příjezd do města", "q": "Matka stála u brány."}
    [chunk] = service._plan(book, final, VoiceForPlan())
    assert "Poznámka: Údaj z roku 1814. Příjezd do města. Matka stála u brány." in chunk.text
    assert final["pic"] == "Příjezd do města"


def test_cancel_at_first_progress_never_runs_ahead_of_worker_capacity(job, tmp_path, monkeypatch):
    """Even instant responses must not fill the rest of a book behind a slow UI."""
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    cancel, fourth = threading.Event(), threading.Event()
    voice = Voice()
    voice.max_chars = 120
    original = voice.synthesize

    def synthesize(text, **kwargs):
        pcm = original(text, **kwargs)
        if len(voice.calls) > 3:
            fourth.set()
        return pcm

    voice.synthesize = synthesize

    def pause_progress(stage, current, total):
        if stage == "audio" and current:
            fourth.wait(.15)
            cancel.set()

    config = Config(output_dir=str(tmp_path), audio_workers=3)
    service_ = service.AudiobookService(job, config, progress_cb=pause_progress, provider=voice,
                                        cancel_event=cancel)
    with pytest.raises(BookTrError, match="cancelled"):
        service_.run(*_long_test_book())
    assert 1 <= len(voice.calls) <= 3
    assert not list(job.dir.rglob(".bt-*"))
    fresh = service.AudiobookService(job, config, provider=voice)
    assert fresh.estimate(*_long_test_book())["new_requests"] == 12 - len(voice.calls)
    assert fresh.run(*_long_test_book()).is_file()
    assert len(voice.calls) == len(set(voice.calls)) == 12
