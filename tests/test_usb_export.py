import array
import json
import subprocess
import threading
import wave

import pytest

from booktr.audio import usb


def test_pick_sentence_and_chapter_joins_over_short_breaths():
    assert usb.track_starts(2_000_000, [864000, 1790000], [(900000, 310), (1760000, 900)]) == [
        0, 864000, 1790000]


def test_natural_breaks_with_legacy_audio_or_no_punctuation():
    assert usb.track_starts(2_000_000, [], [(900000, 320), (907000, 740), (1800000, 600)]) == [
        0, 907000, 1800000]
    assert usb.track_starts(1_000_000, [], []) == [0]
    assert usb.track_starts(923000, [901000], []) == [0]
    assert usb.track_starts(1_500_000, [], [(500000, 500), (1100000, 430)]) == [0, 1100000]


@pytest.fixture
def recording(tmp_path):
    if not usb.find_ffmpeg():
        pytest.skip("FFmpeg unavailable")
    path = tmp_path / "Česká zkouška.wav"
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", ""))
        for _ in range(3):
            stream.writeframes(array.array("h", [8000] * 24 + [-8000] * 24).tobytes() * 750)
            stream.writeframes(bytes(24000))
    return path


def test_car_mp3_tags_order_duration_and_repeat(recording, tmp_path, monkeypatch):
    # Exercise the actual silence scanner, encoder and MP3 decoder on a short fixture.
    monkeypatch.setattr(usb, "track_starts", lambda ms, cues, gaps: [0] + [
        t for t, length in gaps if t < ms - 500 and length >= 450])
    progress = []
    dest, n = usb.export_mp3(recording, tmp_path, progress=lambda i, total: progress.append((i, total)))
    assert n == 3 and progress == [(1, 3), (2, 3), (3, 3)]
    assert sorted(p.name for p in dest.iterdir()) == ["001.mp3", "002.mp3", "003.mp3"]
    frames = []
    for i, track in enumerate(sorted(dest.iterdir()), start=1):
        info = subprocess.run([str(usb.find_ffmpeg()), "-hide_banner", "-xerror", "-i", str(track),
                               "-f", "s16le", "-ac", "1", "-"], capture_output=True, check=True)
        log = info.stderr.decode("utf-8", "replace")
        assert "44100 Hz, stereo" in log
        assert f"{i}/3" in log and f"{i:03d} - " in log
        assert track.read_bytes().startswith(b"ID3\x03")
        samples = array.array("h", info.stdout)
        if i > 1:
            assert max(map(abs, samples[:4410])) < 50
        if i < 3:
            assert max(map(abs, samples[-4410:])) < 50
        frames.append(len(samples))
    assert sum(frames) / 44100 == pytest.approx(6, abs=.05)
    again, _ = usb.export_mp3(recording, tmp_path)
    assert again != dest and dest.is_dir() and again.is_dir()


def test_sidecar_sentence_cues_and_safe_album(recording, tmp_path, monkeypatch):
    data = {"audio": recording.name, "title": "../Kniha", "chapters": [{"start_ms": 0}],
            "speech_breaks_ms": [2000, 4000], "duration_ms": 6000}
    recording.with_suffix(".chapters.json").write_text(json.dumps(data))
    observed = []
    monkeypatch.setattr(usb, "track_starts", lambda ms, cues, gaps: observed.extend(cues) or [0])
    folder, count = usb.export_mp3(recording, tmp_path)
    assert observed == [2000, 4000]
    assert count == 1 and folder.parent == tmp_path


def test_no_space_and_cancellation_leave_no_tracks(recording, tmp_path, monkeypatch):
    original = recording.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(usb.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 1}))
        with pytest.raises(usb.ExportError, match="místa"):
            usb.export_mp3(recording, tmp_path)
    event = threading.Event()
    with pytest.raises(InterruptedError):
        usb.export_mp3(recording, tmp_path, cancel=event, progress=lambda *_: event.set())
    assert list(tmp_path.iterdir()) == [recording] and recording.read_bytes() == original


def test_malformed_recording_cannot_publish(tmp_path):
    if not usb.find_ffmpeg():
        pytest.skip("FFmpeg unavailable")
    source = tmp_path / "broken.m4b"
    source.write_bytes(b"not audio")
    with pytest.raises(usb.ExportError):
        usb.export_mp3(source, tmp_path)
    assert list(tmp_path.iterdir()) == [source]
