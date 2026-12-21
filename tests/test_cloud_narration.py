"""Czech API narration and charge accounting without any live provider calls."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import hashlib
import json
import sys
import threading
import wave

import httpx
import pytest

from booktr import __main__ as cli
from booktr.audio import estimate_saved, run_saved, service
from booktr.audio.previews import preview_path, SAMPLES
from booktr.audio.providers import ElevenLabsProvider, FLASH_MODEL, GEORGE_VOICE, HttpProvider
from booktr.config import Config
from booktr.errors import BookTrError


def _cfg(tmp_path, mode="advanced"):
    return Config(output_dir=str(tmp_path / "books"), voice_mode=mode, elevenlabs_voice_id=GEORGE_VOICE,
                  elevenlabs_api_key="synthetic", google_api_key="synthetic")


def _ready(job):
    job.write_json("book.json", {"title": "Domov", "source_lang": "cs",
        "chapters": [{"id": "ch01", "heading": "Kapitola I",
                      "paragraphs": [{"id": "p1", "text": "Za oknem pršelo."}]},
                     {"id": "ch02", "heading": "Kapitola II",
                      "paragraphs": [{"id": "p2", "text": "Matka otevřela dopis."}]}]})
    job.write_json("final.json", {"book-title": "Domov", "ch01-h000": "Kapitola I",
                                 "p1": "Za oknem pršelo.", "ch02-h000": "Kapitola II",
                                 "p2": "Matka otevřela dopis."})


def _el_ok(request, limit=2):
    if request.method == "GET":
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=[{"model_id": m, "can_do_text_to_speech": True}
                                             for m in ("eleven_v4", "eleven_v4_turbo", FLASH_MODEL)])
        return httpx.Response(200, json={"voice_id": GEORGE_VOICE})
    payload = json.loads(request.content)
    if payload["model_id"] == FLASH_MODEL:
        cost = (len(payload["text"]) + 1) // 2
    else:
        cost = len(payload["inputs"][0]["text"])
    return httpx.Response(200, headers={"maximum-concurrent-requests": str(limit),
                                        "character-cost": str(cost)},
                          content=b"\x01\x02" * 8000)


def test_flash_uses_its_own_endpoint_voice_and_continuity_fields(tmp_path):
    def handler(request):
        assert request.url.path == "/v1/text-to-speech/" + GEORGE_VOICE
        assert request.url.params["output_format"] == "pcm_24000"
        payload = json.loads(request.content)
        assert payload == {"model_id": FLASH_MODEL, "language_code": "cs", "text": "Hlas.",
                           "apply_text_normalization": "auto", "previous_text": "x" * 100,
                           "next_text": "y" * 100}
        return _el_ok(request, limit=4)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        voice = ElevenLabsProvider(_cfg(tmp_path, "flash"), client=client)
        assert voice.synthesize("Hlas.", previous_text="Ax" + "x"*99,
                                future_text="y"*100 + "A").sample_rate == 24000
        assert voice.usage() == {"requests": 1, "responses": 1, "credits": 3, "concurrency": 4}


@pytest.mark.parametrize("limit", [2, 4])
def test_account_specific_limit_after_first_response_is_enforced(tmp_path, limit):
    lock = threading.Lock()
    full = threading.Event()
    release = threading.Event()
    first = threading.Event()
    admitted = total = peak = 0

    def handler(request):
        nonlocal admitted, total, peak
        with lock:
            total += 1
            index = total
            admitted += 1
            peak = max(peak, admitted)
            if admitted == limit:
                full.set()
        if index == 1:
            first.set()
        else:
            assert release.wait(3)
        with lock:
            admitted -= 1
        return _el_ok(request, limit)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        voice = ElevenLabsProvider(_cfg(tmp_path), client=client)
        with ThreadPoolExecutor(max_workers=8) as pool:
            work = [pool.submit(voice.synthesize, "Kniha.") for _ in range(12)]
            assert first.wait(2) and full.wait(2)
            with lock:
                assert admitted == peak == limit
            release.set()
            for item in work:
                assert item.result().frames
        assert peak == limit and total == 12 and voice.usage()["credits"] == 72


def test_read_timeout_never_automatically_buys_the_same_chunk_again(tmp_path):
    attempts = []
    def handler(request):
        attempts.append(request.method)
        raise httpx.ReadTimeout("Private text in transport error", request=request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        voice = ElevenLabsProvider(_cfg(tmp_path), client=client)
        for _ in range(2):
            with pytest.raises(BookTrError) as error:
                voice.synthesize("Věta.")
            assert error.value.code == "audio_uncertain" and "Private" not in str(error.value)
    assert attempts == ["POST"]


def test_failed_connection_before_transmission_can_retry(tmp_path):
    attempts = []
    def handler(request):
        attempts.append(request.method)
        if len(attempts) == 1:
            raise httpx.ConnectTimeout("connect", request=request)
        return _el_ok(request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        voice = ElevenLabsProvider(_cfg(tmp_path), client=client, sleep=lambda _: None)
        assert voice.synthesize("Věta.").frames
    assert attempts == ["POST", "POST"] and voice.usage()["credits"] == 5


def test_auth_error_stops_waiting_paid_workers(tmp_path):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(401, json={"message": "No access"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        voice = ElevenLabsProvider(_cfg(tmp_path), client=client)
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(voice.synthesize, "Kniha.") for _ in range(16)]
            for future in futures:
                with pytest.raises(BookTrError, match="auth"):
                    future.result()
        assert len(requests) == 1


def test_estimates_are_local_and_count_only_missing_work_and_per_request_rounding(job, tmp_path, monkeypatch):
    _ready(job)
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    cfg = _cfg(tmp_path, "flash")
    with monkeypatch.context() as no_calls:
        no_calls.setattr(HttpProvider, "_request", lambda *a, **kw: pytest.fail("estimate accessed provider"))
        before = estimate_saved(job, cfg)
        assert before["new_requests"] == 2
        assert before["list_usd"] == pytest.approx(before["characters"] * .00004)
        advanced = estimate_saved(job, replace(cfg, voice_mode="advanced"))
        assert advanced["list_usd"] == pytest.approx(advanced["characters"] * .00008)
        assert before["estimated_credits"] == sum((len(t)+1)//2 for t in
            ["Kapitola 1. Za oknem pršelo.", "Kapitola 2. Matka otevřela dopis."])
        assert estimate_saved(job, replace(cfg, voice_mode="advanced"))["estimated_credits"] == before["characters"]
        google = estimate_saved(job, replace(cfg, voice_mode="normal"))
        assert google["list_usd"] == pytest.approx(before["characters"] * .00003)
        assert not (job.dir / "audio").exists() and not cfg.output_path.exists()

    with httpx.Client(transport=httpx.MockTransport(_el_ok)) as client:
        output = run_saved(job, cfg, provider=ElevenLabsProvider(cfg, client=client))
    used = job.read_json("audio-usage.json")
    assert used["credits"] == before["estimated_credits"] and used["requests"] == 2
    assert estimate_saved(job, cfg)["new_requests"] == 0
    output.unlink()
    assert estimate_saved(job, cfg)["new_requests"] == 0
    next((job.dir / "audio").glob("*/*.wav")).write_bytes(b"broken")
    assert estimate_saved(job, cfg)["new_requests"] == 1


def test_eleven_editions_do_not_overwrite_or_reencode_each_other(job, tmp_path, monkeypatch):
    _ready(job)
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    outputs = []
    with httpx.Client(transport=httpx.MockTransport(_el_ok)) as client:
        for mode in ("advanced", "flash", "turbo"):
            cfg = _cfg(tmp_path, mode)
            outputs.append(run_saved(job, cfg, provider=ElevenLabsProvider(cfg, client=client)))
    assert len(set(outputs)) == 3 and all(p.is_file() for p in outputs)
    monkeypatch.setattr(service, "stitch_wav", lambda *a, **k: pytest.fail("encoded again"))
    monkeypatch.setattr(HttpProvider, "_request", lambda *a, **k: pytest.fail("billed again"))
    assert "v4 Turbo" in outputs[2].name
    assert run_saved(job, _cfg(tmp_path, "turbo")) == outputs[2]
    assert run_saved(job, _cfg(tmp_path)) == outputs[0]
    assert job.read_json("audio-usage.json")["requests"] == 0


def test_estimate_command_needs_no_keys_or_paid_api(job, tmp_path, monkeypatch, capsys):
    from booktr import config as settings
    _ready(job)
    monkeypatch.setattr(cli, "setup_logging", lambda: None)
    monkeypatch.setattr(settings, "load_config", lambda validate=False: Config(output_dir=str(tmp_path)))
    monkeypatch.setattr(sys, "argv", ["booktr", "--estimate-audio", str(job.dir), "--voice-mode", "normal"])
    monkeypatch.setattr(HttpProvider, "_request", lambda *a, **k: pytest.fail("estimate accessed provider"))
    assert cli.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["model"] == "chirp3-hd" and result["new_requests"] == 2


def test_all_preview_clips_are_real_distinct_pcm_and_custom_speakers_do_not_mislead(tmp_path):
    cfg = _cfg(tmp_path)
    digests = set()
    for mode in SAMPLES:
        path = preview_path(cfg, mode)
        with wave.open(str(path)) as reader:
            assert (reader.getnchannels(),reader.getsampwidth(),reader.getframerate()) == (1,2,24000)
            assert 15 < reader.getnframes() / reader.getframerate() < 26
            data = reader.readframes(reader.getnframes())
            assert any(data)
            digests.add(hashlib.sha256(data).hexdigest())
    assert len(digests) == 4
    assert preview_path(replace(cfg, elevenlabs_voice_id="different"), "flash") is None
    assert preview_path(replace(cfg, google_voice="cs-CZ-Chirp3-HD-Aoede"), "normal") is None


def test_older_paid_files_do_not_need_regeneration_for_new_heading_pauses(job, tmp_path, monkeypatch):
    from booktr.audio import load_saved
    from booktr.audio.providers import GoogleProvider, PcmAudio
    _ready(job)
    cfg = _cfg(tmp_path, "normal")
    voice = GoogleProvider(cfg)
    directory = job.dir / "audio" / hashlib.sha256(
        json.dumps(voice.identity, sort_keys=True).encode()).hexdigest()
    directory.mkdir(parents=True)
    for old in ("Kapitola I Za oknem pršelo.", "Kapitola II Matka otevřela dopis."):
        key = {"text": old, "previous_text": "", "future_text": ""}
        filename = hashlib.sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        service._write_wav(directory / (filename + ".wav"), PcmAudio(b"\x01\x00" * 8000))
    monkeypatch.setattr(service, "find_ffmpeg", lambda: None)
    monkeypatch.setattr(HttpProvider, "_request", lambda *a, **k: pytest.fail("legacy audio billed again"))
    try:
        assert estimate_saved(job, cfg)["new_requests"] == 0
        assert run_saved(job, cfg, provider=voice).is_file()
        assert job.read_json("audio-usage.json")["requests"] == 0
        final = load_saved(job)[1]
        job.write_json("final.json", {**final, "p2": "Matka otevřela okno."})
        assert estimate_saved(job, cfg)["new_requests"] == 1
    finally:
        voice.close()


@pytest.mark.parametrize("pcm", [b"\0\0"*48000, b"\x02\x01"*100])
def test_silent_or_obviously_cut_off_long_response_is_never_published(job, tmp_path, pcm):
    cfg = _cfg(tmp_path)
    def handler(request):
        if request.method == "POST":
            return httpx.Response(200, content=pcm)
        return _el_ok(request)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        voice = ElevenLabsProvider(cfg, client=client)
        run = service.AudiobookService(job, cfg, provider=voice).run
        with pytest.raises(BookTrError, match="audio_incomplete"):
            run({"chapters": [{"id": "ch01", "paragraphs": [{"id": "p"}]}]},
                {"p": "Na stolku ležela kniha. " * 14})
    assert not list(job.dir.rglob("*.wav")) and not list(tmp_path.rglob("*.m4b"))


def test_estimate_excludes_repeated_spoken_text_and_honors_custom_voice(tmp_path, job):
    from booktr.audio.providers import GoogleProvider
    cfg = _cfg(tmp_path, "normal")
    voice = GoogleProvider(cfg)
    try:
        service_instance = service.AudiobookService(job, cfg, provider=voice)
        book = {"chapters": [{"id": f"ch{i}", "paragraphs": [{"id": f"p{i}"}]} for i in range(3)]}
        final = {f"p{i}": "Všichni dočetli poslední stránku." for i in range(3)}
        final.update({f"ch{i}-h000": "Doslov" for i in range(3)})
        data = service_instance.estimate(book, final)
        assert data["chunks"] == 3 and data["new_requests"] == 1
        assert data["characters"] == 3 * data["new_characters"]
    finally:
        voice.close()
    _ready(job)
    custom = replace(cfg, voice_mode="advanced", elevenlabs_voice_id="custom")
    assert estimate_saved(job, custom)["estimated_credits"] is None


@pytest.mark.parametrize("status,reason,code", [
    (401, "quota_exceeded", "audio_payment"),
    (400, "quota_exceeded", "audio_payment"),
    (400, "voice_not_found", "audio_config"),
    (401, "invalid_api_key", "auth"),
])
def test_eleven_auth_and_credit_errors_offer_the_correct_recovery(tmp_path, status, reason, code):
    def handle(request):
        return httpx.Response(status, json={"detail": {"status": reason, "message": "account-info"}})
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        voice = ElevenLabsProvider(_cfg(tmp_path), client=client)
        with pytest.raises(BookTrError) as exc:
            voice.synthesize("Text.")
        assert exc.value.code == code and "account-info" not in str(exc.value)
        assert voice.usage()["requests"] == 1


def test_old_preview_build_preference_does_not_prevent_startup(tmp_path, monkeypatch):
    from booktr import config
    monkeypatch.setattr(config, "app_dir", lambda: tmp_path)
    cfg = tmp_path / "config.json"
    monkeypatch.setenv("BOOKTR_CONFIG_FILE", str(cfg))
    monkeypatch.setenv("BOOKTR_ENV_FILE", str(tmp_path / "absent.env"))
    original = json.dumps({"voice_mode": "offline", "font_size": 16})
    prefs = tmp_path / "preferences.json"
    prefs.write_text(original)
    for stored, expected in (("advanced", "advanced"), ("offline", "normal")):
        cfg.write_text(json.dumps({"voice_mode": stored}))
        loaded = config.load_config(validate=False)
        assert loaded.font_size == 16 and loaded.voice_mode == expected
        assert prefs.read_text() == original


def test_usage_summary_distinguishes_receipts_from_estimates():
    from booktr.audio.usage import summary
    data = {"new_requests": 2, "new_characters": 8200, "estimated_credits": 4100}
    assert "k namluvení" in summary(data) and "odhad 4 100" in summary(data)
    actual = summary({**data, "credits": 4099}, finished=True)
    assert "Nově namluveno 8 200" in actual and "4 099" in actual and "odhad" not in actual


def test_retry_wait_ends_when_another_speech_worker_fails():
    cancel = threading.Event()
    started = threading.Event()
    class ObservedStop(threading.Event):
        def wait(self, timeout=None):
            started.set()
            return super().wait(timeout)
    with httpx.Client(transport=httpx.MockTransport(_el_ok)) as client:
        voice = HttpProvider(client=client, cancel_event=cancel)
        voice.stop_event = ObservedStop()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(voice._wait, 60)
            try:
                assert started.wait(1)
                voice.stop_event.set()
                with pytest.raises(BookTrError, match="cancelled"):
                    future.result(timeout=1)
            finally:
                voice.stop_event.set()
                cancel.set()


def test_narration_price_is_scoped_to_remaining_audio():
    from booktr.audio.usage import summary
    assert "0,00 Kč" in summary({"new_requests": 0})
    for amount, label in [(0.00004, "< 0,01 Kč"), (21.5, "491,88 Kč")]:
        data = {"new_requests": 1, "list_usd": amount, "credits": 123}
        assert label in summary(data)
        assert label in summary(data, finished=True)


def test_cnb_conversion_stays_fixed_after_first_price(monkeypatch):
    from booktr import usage
    monkeypatch.setattr(usage, "_price_shown", False)
    monkeypatch.setattr(usage, "_czk_rate", 22.878)
    def rate(value):
        return httpx.Response(200, request=httpx.Request("GET", usage._CNB_URL),
                              text=f"USA|dollar|1|USD|{value}")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: rate("24.50"))
    usage.refresh_czk_rate()
    assert usage.crowns(100) == "2 450,00 Kč"
    monkeypatch.setattr(httpx, "get", lambda *a, **k: rate("25.50"))
    usage.refresh_czk_rate()
    assert usage.crowns(100) == "2 450,00 Kč"


def test_turbo_uses_existing_key_dialogue_and_discount(job, tmp_path):
    from booktr.audio.providers import make_provider
    from booktr.credentials import ELEVEN, speech_field
    _ready(job)
    cfg = _cfg(tmp_path, "turbo")
    assert speech_field(cfg.voice_mode) == ELEVEN
    assert preview_path(replace(cfg, elevenlabs_voice_id="custom"), "turbo") is None
    data = estimate_saved(job, cfg)
    standard = estimate_saved(job, replace(cfg, voice_mode="advanced"))
    assert data["list_usd"] == pytest.approx(standard["list_usd"] / 2)
    assert data["estimated_credits"] == estimate_saved(job, replace(cfg, voice_mode="flash"))["estimated_credits"]

    def respond(request):
        assert request.headers["xi-api-key"] == cfg.elevenlabs_api_key
        if request.method == "POST":
            assert request.url.path == "/v1/text-to-dialogue"
            body = json.loads(request.content)
            assert body["model_id"] == "eleven_v4_turbo" and body["language_code"] == "cs"
            assert body["inputs"] == [{"text": "Dobrý den.", "voice_id": GEORGE_VOICE}]
        return _el_ok(request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = make_provider(cfg, client=client)
        provider.validate()
        assert provider.synthesize("Dobrý den.").frames
