"""Natural pauses and clean edges on cached API speech, with no new synthesis."""
from __future__ import annotations

import json
import shutil
import subprocess
import wave

import httpx
import pytest

from booktr.audio import service
from booktr.audio.joins import pause_targets
from booktr.audio.providers import ElevenLabsProvider, PcmAudio
from booktr.config import Config


def test_pause_targets_keep_long_sentences_together():
    def part(text, chapter="a"):
        return service.SpeechChunk(0, chapter, "", text)
    assert pause_targets([part('„Jistě!“'), part("a"), part("potom."), part("Po letech.", "b")]) == [
        220, 0, 1000, 0]


def test_joins_keep_words_and_existing_room_tone_and_never_modify_paid_files(tmp_path):
    voiced = b'\x00\x20' * 24000
    sources = []
    for n, ms in enumerate((0, 160, 420, 0)):
        path = tmp_path / f"{n}.wav"
        service._write_wav(path, PcmAudio(voiced + b'\x00\x00' * (24*ms)))
        sources.append(path)
    original = [p.read_bytes() for p in sources]
    joined = tmp_path / 'book.wav'
    offsets = service.stitch_wav(sources, joined, pauses=[220, 220, 220, 0])
    assert [o["start_ms"] for o in offsets] == [0, 1220, 2440, 3860]
    assert offsets[-1]["end_ms"] == 4860
    with wave.open(str(joined)) as reader:
        frames = reader.readframes(reader.getnframes())
        assert len(frames) == 4860 * 24 * 2
        for index, part in enumerate(offsets):
            start = 2 * part["start_frame"]
            end = start + len(voiced)
            assert frames[start:start+2] == b'\x00\x00'
            if index in (0, 3):
                assert frames[end-2:end] == b'\x00\x00'
            else:
                assert frames[end-144:end] == voiced[-144:]  # Ends in existing room tone.
            assert frames[start+144:end-144] == voiced[144:-144]
            assert not any(frames[end:start + part["frames"] * 2])
    assert [p.read_bytes() for p in sources] == original


def test_api_stream_and_fallback_have_identical_chapter_joins(job, tmp_path, monkeypatch):
    ffmpeg = service.find_ffmpeg()
    if not ffmpeg:
        pytest.skip("FFmpeg missing")
    cfg = Config(voice_mode="flash", output_dir=str(tmp_path), elevenlabs_api_key="test")
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, content=b"\x00\x10" * 24000)

    def decode(path):
        return subprocess.check_output([str(ffmpeg), "-xerror", "-v", "error", "-i", str(path),
                                        "-map", "0:a:0", "-f", "s16le", "-"])

    book = {"title": "Hlas", "chapters": [
        {"id": "a", "paragraphs": [{"id": "p1"}]}, {"id": "b", "paragraphs": [{"id": "p2"}]}]}
    final = {"p1": "Je ráno.", "p2": "Slunce vyšlo."}
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        provider = ElevenLabsProvider(cfg, client=client)
        run = service.AudiobookService(job, cfg, provider=provider, provider_validated=True).run
        output = run(book, final)
        assert output.suffix == ".m4b"
        manifest = json.loads(output.with_suffix(".chapters.json").read_text())
        assert manifest["chapters"][1]["start_ms"] == 2000
        assert manifest["speech_breaks_ms"] == [2000]
        assert manifest["duration_ms"] == 3000
        audio = decode(output)
        assert abs(len(audio)//2 - 72000) < 1024
        assert not any(audio[53000:91500])
        copied = tmp_path / "old.m4b"
        shutil.move(output, copied)

        def unavailable(*a, **kw):
            raise OSError("pipe unavailable")

        monkeypatch.setattr(service, "StreamingEncoder", unavailable)
        assert run(book, final) == output and decode(output) == audio
        assert len(requests) == 2
        assert not list(tmp_path.rglob(".bt-*"))
