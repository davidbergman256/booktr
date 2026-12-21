from types import SimpleNamespace

from booktr import paths
from booktr.config import Config


def test_windows_redirected_desktop_respects_explicit_output_directory(tmp_path, monkeypatch):
    folder = tmp_path / "OneDrive" / "Plocha"
    folder.mkdir(parents=True)
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(paths, "_windows_desktop", lambda: folder)
    assert Config().output_path == folder
    assert Config(output_dir=str(tmp_path)).output_path == tmp_path


def test_spoken_checkpoints_are_local_and_legacy_paid_work_is_preserved(tmp_path, monkeypatch):
    roaming = tmp_path / "roaming"
    local = tmp_path / "local"
    job = roaming / "BookTr" / "jobs" / "narration" / "book"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("APPDATA", str(roaming))
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="win32"))
    assert paths.speech_cache(job).is_relative_to(local)
    assert paths.speech_cache(job) != paths.speech_cache(job.with_name("different"))
    assert paths.speech_cache(tmp_path) == tmp_path / "audio"
    (job / "audio").mkdir(parents=True)
    assert paths.speech_cache(job) == job / "audio"


def test_filename_is_portable_and_distinguishes_long_unicode_titles(tmp_path, monkeypatch):
    assert paths.safe_filename("  česká/kniha?. ") == "českákniha"
    assert paths.safe_filename("CON.kniha") == "_CON.kniha"
    assert paths.safe_filename("./.\x00") == "kniha"
    assert paths.safe_filename("Pýcha a předsudek") == "Pýcha a předsudek"
    monkeypatch.setattr(paths, "sys", SimpleNamespace(platform="win32"))
    prefix = "Čtení 📚" * 100
    a, b = [paths.safe_filename(prefix + suffix, tmp_path) for suffix in ("1", "2")]
    assert a != b and a.startswith("Čtení")
    assert len((a + " — audiokniha.chapters.json").encode("utf-8")) <= 255
    assert len((a + " — audiokniha.chapters.json").encode("utf-16-le")) < 255 * 2


def test_real_windows_long_wav_can_be_reopened_without_changing_key(tmp_path):
    import os
    import pytest
    from booktr.audio.providers import PcmAudio
    from booktr.audio.service import SpeechChunk, _checkpoint_path, _write_wav, _wav_info

    if os.name != "nt":
        pytest.skip("Requires Windows filesystem")
    directory = tmp_path / ("Čtení" * 16) / ("b" * 70)
    chunk = SpeechChunk(0, "ch01", "Úvod", "Text.")
    path = _checkpoint_path(directory, chunk, True)
    assert len(str(path)) > 260
    assert path.name == _checkpoint_path(tmp_path, chunk, True).name
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_wav(path, PcmAudio(bytes(48000)))
    assert _wav_info(_checkpoint_path(directory, chunk, True))[0] == (1, 2, 24000)
