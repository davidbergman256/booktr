"""Export Czech audiobooks with FFmpeg and atomic file replacement."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave

from ..errors import BookTrError
from .joins import pcm_blocks

log = logging.getLogger("booktr.audio")


def _temporary_path(destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".bt-", suffix=destination.suffix,
                                dir=destination.parent)
    os.close(fd)
    return Path(name)


def find_ffmpeg() -> Path | None:
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidate = Path(bundle) / "ffmpeg" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
        if candidate.is_file():
            return candidate
    try:
        import imageio_ffmpeg
        executable = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if executable.is_file():
            return executable
    except (ImportError, RuntimeError, OSError):
        pass
    executable = shutil.which("ffmpeg")
    return Path(executable) if executable else None


def _codec():
    return ["-c:a", "aac", "-aac_coder", "fast", "-b:a", "96k"]


class StreamingEncoder:
    """Feed finished checkpoints to one AAC encoder in reading order.

    The speech pool can finish chapters in any order. Wait for the matching
    future before opening each file, including a replacement for a bad WAV.
    A failed encoder never invalidates speech or triggers another speech call.
    """
    def __init__(self, ffmpeg, destination, rate, paths, writers, pauses=None):
        self.path = _temporary_path(destination.with_suffix(".m4a"))
        self.written = 0
        self._stopped = threading.Event()
        self._success = False
        command = [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-y",
                   "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0",
                   *_codec(), str(self.path)]
        try:
            self._process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            self.path.unlink(missing_ok=True)
            raise
        self._worker = threading.Thread(target=self._feed, args=(paths, writers, rate, pauses),
                                        name="booktr-encoder", daemon=True)
        self._worker.start()

    def _feed(self, paths, writers, rate, pauses):
        try:
            with self._process.stdin as sink:
                for index, path in enumerate(paths):
                    if path in writers:
                        writers[path].result()
                    if self._stopped.is_set():
                        return
                    with wave.open(str(path), "rb") as source:
                        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, rate):
                            return
                        for data in pcm_blocks(source, pauses[index] if pauses else None):
                            sink.write(data)
                            self.written += len(data) // 2
            self._success = self._process.wait() == 0
        except Exception:
            # The main thread propagates any speech failure from its future.
            # A broken pipe here only means we need the checkpoint-based export.
            return

    def finish(self, frames, cancel_event, report) -> Path | None:
        deadline = time.monotonic() + 1800
        last = -1
        while self._worker.is_alive():
            if cancel_event.is_set():
                raise BookTrError("cancelled", "Audiobook encoding cancelled")
            if time.monotonic() >= deadline:
                self.close()
                return None
            percent = min(99, self.written * 100 // frames)
            if percent > last:
                report(percent)
                last = percent
            self._worker.join(.2)
        if self._success and self.written == frames and self.path.stat().st_size > 100:
            return self.path
        return None

    def close(self):
        self._stopped.set()
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait()
        self._worker.join()
        self.path.unlink(missing_ok=True)


def _metadata_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", " ").replace("\r", " ").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#")


def _make_m4b(wav_path: Path, manifest: dict, ffmpeg: Path, cancel_event=None, *,
              sources: list[Path] | None = None, on_progress=None, encoded=None, wav_input=None) -> Path | None:
    """Encode directly from ordered PCM checkpoints, even beyond WAV's 4 GB limit."""
    output = wav_path.with_suffix(".m4b")
    temporary = _temporary_path(output)
    metadata = _temporary_path(wav_path.with_suffix(".ffmetadata"))
    lines = [";FFMETADATA1", f"title={_metadata_escape(manifest['title'])}"]
    for chapter in manifest["chapters"]:
        lines.extend(["[CHAPTER]", "TIMEBASE=1/1000", f"START={chapter['start_ms']}",
                      f"END={chapter['end_ms']}", f"title={_metadata_escape(chapter['title'])}"])
    process = playlist = progress_file = None
    try:
        metadata.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
        inputs = ["-i", str(wav_input or wav_path)]
        if encoded:
            inputs = ["-i", str(encoded)]
        elif sources:
            # FFmpeg resolves relative file names beside the playlist. Never put
            # a title, directory or other reader-controlled syntax into it.
            if any(p.parent != sources[0].parent or not re.fullmatch(r"[a-f0-9]{64}\.wav", p.name)
                   for p in sources):
                raise ValueError("Unexpected speech checkpoint path")
            playlist = _temporary_path(sources[0].with_suffix(".ffconcat"))
            playlist.write_bytes(("ffconcat version 1.0\n" + "".join(
                f"file {p.name}\n" for p in sources)).encode("ascii"))
            inputs = ["-f", "concat", "-safe", "1", "-i", str(playlist)]
        duration = manifest.get("duration_ms", 0)
        progress_options = []
        if on_progress and duration:
            progress_file = _temporary_path(output.with_suffix(".progress"))
            progress_options = ["-progress", str(progress_file)]
        last_percent = 0
        codec = ["-c:a", "copy"] if encoded else _codec()
        command = [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror", "-y",
                   *progress_options, *inputs, "-f", "ffmetadata", "-i", str(metadata), "-map", "0:a:0", "-map_metadata", "1",
                   "-map_chapters", "1", *codec,
                   "-movflags", "+faststart", str(temporary)]
        deadline = time.monotonic() + 1800
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise BookTrError("cancelled", "Audiobook encoding cancelled")
            if time.monotonic() > deadline:
                raise subprocess.TimeoutExpired(command, 1800)
            try:
                process.communicate(timeout=.2)
                break
            except subprocess.TimeoutExpired:
                if progress_file:
                    try:
                        times = re.findall(rb"out_time_us=(\d+)\s", progress_file.read_bytes()[-2048:])
                    except OSError:
                        continue  # Some Windows filesystems lock a file during writes.
                    if times and (percent := min(99, int(times[-1]) // (10 * duration))) > last_percent:
                        on_progress(percent)
                        last_percent = percent
                continue
        if process.returncode != 0 or temporary.stat().st_size < 100:
            log.warning("M4B encoding failed")
            return None
        os.replace(temporary, output)
        return output
    except (OSError, subprocess.TimeoutExpired):
        log.warning("M4B encoding unavailable")
        return None
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
        temporary.unlink(missing_ok=True)
        metadata.unlink(missing_ok=True)
        if playlist:
            playlist.unlink(missing_ok=True)
        if progress_file:
            progress_file.unlink(missing_ok=True)
