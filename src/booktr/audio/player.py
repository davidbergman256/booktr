"""Open a finished recording locally without a file association or an HTTP server."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from ..config import app_dir
from ..state import atomic_write_text
from .providers import FLASH_MODEL

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "player.html"
_FORMATS = {".m4b": "audio/mp4", ".wav": "audio/wav"}


def _metadata(path):
    sidecar = path.with_suffix(".chapters.json")
    if sidecar.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Oversized chapter list")
    raw = sidecar.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("audio") != path.name:
        raise ValueError("Mismatched chapter list")
    return data, hashlib.sha256(raw).hexdigest()


def recent_recording(job, directory):
    """Offer playback of the last registered API edition without starting a job."""
    try:
        progress = job.progress()
        path = Path(progress["audio_output"])
        if (path.suffix.lower() not in _FORMATS or path.parent.resolve() != directory.resolve()
                or path.is_symlink() or not path.is_file()):
            return None
        data, digest = _metadata(path)
        if (progress["audio_manifest_sha256"] != digest
                or data["fingerprint"] != progress["audio_fingerprint"]):
            return None
        voice = data["provider"]
        if voice["provider"] == "google":
            label = "Google " + voice["voice"].removeprefix("cs-CZ-Chirp3-HD-")
        elif voice["provider"] == "elevenlabs":
            label = "ElevenLabs Flash" if voice["model"] == FLASH_MODEL else "ElevenLabs v4"
        else:
            return None
        return path, label
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError):
        return None


def listening_page(path: Path, *, directory=None) -> Path:
    """Keep the page private. The media URI always comes from the selected file."""
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in _FORMATS or not path.is_file():
        raise ValueError("Choose a BookTr audio recording")
    title = path.stem
    chapters = []
    key = hashlib.sha256(path.as_uri().encode()).hexdigest()
    try:
        manifest, _ = _metadata(path)
        parsed = []
        for chapter in manifest["chapters"]:
            start = chapter["start_ms"] / 1000
            if not math.isfinite(start) or start < 0 or (parsed and start < parsed[-1]["at"]):
                raise ValueError("Invalid chapter times")
            parsed.append({"at": start, "title": str(chapter["title"])})
        chapters = parsed
        title = str(manifest.get("title") or title)
        key = hashlib.sha256((key + str(manifest.get("fingerprint", ""))).encode()).hexdigest()
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        pass  # The media itself can still play with a missing or damaged index.
    model = {"title": title, "tracks": chapters, "key": key, "src": path.as_uri(),
             "type": _FORMATS[path.suffix.lower()]}
    # The chapter titles are untrusted text, including possible script end tags.
    payload = json.dumps(model, ensure_ascii=True).replace("<", r"\u003c")
    page = TEMPLATE.read_text(encoding="utf-8").replace("/*BOOK*/", payload)
    target = (directory or app_dir() / "players") / (key[:32] + ".html")
    atomic_write_text(target, page)
    return target
