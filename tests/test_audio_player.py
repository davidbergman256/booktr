"""The player reads a finished local edition, without a new synthesis job."""
from __future__ import annotations

import hashlib
import json
import re

import pytest

from booktr.audio.player import listening_page, recent_recording


def _edition(job, tmp_path, *, model="eleven_flash_v2_5"):
    path = tmp_path / "Příběh #1 – A&B.m4b"
    path.write_bytes(b"fixture")
    meta = {"fingerprint": "f"*64, "audio": path.name, "title": "A & B",
            "provider": {"provider": "elevenlabs", "model": model},
            "chapters": [{"start_ms": 0, "title": "První"}, {"start_ms": 22013, "title": "Druhá"}]}
    content = json.dumps(meta).encode()
    path.with_suffix(".chapters.json").write_bytes(content)
    job.set_progress(audio_output=str(path), audio_fingerprint=meta["fingerprint"],
                     audio_manifest_sha256=hashlib.sha256(content).hexdigest())
    return path, meta


def _model(page):
    return json.loads(re.search(r'<script type="application/json" id="book">(.*?)</script>',
                                page.read_text(encoding="utf-8")).group(1))


def test_book_player_uses_the_local_recording_and_original_chapter_offsets(tmp_path, job):
    path, _ = _edition(job, tmp_path)
    assert recent_recording(job, tmp_path) == (path, "ElevenLabs Flash")
    assert not recent_recording(job, tmp_path / "other")
    folder = tmp_path / "private"
    page = listening_page(path, directory=folder)
    data = _model(page)
    assert page.parent == folder and page == listening_page(path, directory=folder)
    assert data["src"] == path.resolve().as_uri() and "%23" in data["src"]
    assert data["tracks"] == [{"at": 0, "title": "První"}, {"at": 22.013, "title": "Druhá"}]
    assert data["type"] == "audio/mp4"
    assert "http://" not in page.read_text() and "https://" not in page.read_text()
    assert path.read_bytes() == b"fixture"
    path.unlink()
    assert not recent_recording(job, tmp_path)


def test_no_sidecar_can_change_media_path_or_execute_book_text(job, tmp_path):
    path, data = _edition(job, tmp_path)
    injected = "</script><script>document.title='changed'</script>"
    data.update(title=injected, src="https://untrusted.invalid/path")
    data["chapters"][0]["title"] = injected
    path.with_suffix(".chapters.json").write_text(json.dumps(data))
    assert not recent_recording(job, tmp_path)
    page = listening_page(path, directory=tmp_path)
    parsed = _model(page)
    assert parsed["title"] == parsed["tracks"][0]["title"] == injected
    assert parsed["src"] == path.resolve().as_uri()
    assert injected not in page.read_text() and "untrusted.invalid" not in page.read_text()


@pytest.mark.parametrize("change", [None, {"audio": "../unexpected.wav"}, {"chapters": None},
                                    {"chapters": [{"start_ms": -1}]}, {"chapters": ["text"]}])
def test_broken_or_absent_index_still_allows_audio_without_chapters(tmp_path, job, change):
    path, data = _edition(job, tmp_path)
    sidecar = path.with_suffix(".chapters.json")
    if change is None:
        sidecar.unlink()
    else:
        sidecar.write_text(json.dumps({**data, **change}))
    assert not recent_recording(job, tmp_path)
    page = listening_page(path, directory=tmp_path)
    assert _model(page)["tracks"] == []
    assert _model(page)["src"] == path.resolve().as_uri()


def test_player_will_only_open_book_audio_files(tmp_path, job):
    path, _ = _edition(job, tmp_path)
    bad = path.with_suffix(".exe")
    bad.write_bytes(b"fixture")
    job.set_progress(audio_output=str(bad))
    assert not recent_recording(job, tmp_path)
    with pytest.raises(ValueError):
        listening_page(bad, directory=tmp_path)
