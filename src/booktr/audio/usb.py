"""Offline MP3 export for USB car stereos, independent of narration credentials."""
from __future__ import annotations

import bisect
import errno
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading

from ..paths import safe_filename
from .encoding import find_ffmpeg
from .player import _metadata

TRACK_MS = 15 * 60 * 1000


class ExportError(Exception):
    """A message suitable for the reader."""


def removable_drives():
    if sys.platform != "win32":
        return []
    import ctypes
    win = ctypes.windll.kernel32
    mask = win.GetLogicalDrives()
    roots = [chr(65 + i) + ":\\" for i in range(26) if mask & (1 << i)]
    return [Path(root) for root in roots if win.GetDriveTypeW(root) == 2 and Path(root).is_dir()]


def track_starts(duration, breaks, pauses):
    """Return milliseconds. Prefer a known sentence end, then a long quiet gap.

    Never cut on the clock alone. A passage without a pause can run longer.
    Keep the final track from being a tiny sliver.
    """
    starts = [0]
    groups = [sorted(points) for points in (breaks, [t for t, ms in pauses if ms >= 450],
                                           [t for t, ms in pauses if ms < 450])]
    while duration - starts[-1] > TRACK_MS + 60_000:
        target = starts[-1] + TRACK_MS
        end = duration - 60_000
        options = []
        for priority, points in enumerate(groups):
            pos = bisect.bisect_left(points, target)
            for point in points[max(0, pos - 1):pos + 1]:
                if target - 90_000 <= point <= end:
                    distance = abs(point - target)
                    # Allow up to a minute of variation for confirmed boundaries.
                    score = distance + (0, 60_000, 75_000)[priority]
                    options.append((score, point))
        if not options:
            break
        starts.append(min(options)[1])
    return starts


def _check(cancel):
    if cancel.is_set():
        raise InterruptedError()


def _run(ffmpeg, args, cancel, *, scan=False):
    """Communicate drains both pipes while allowing cancellation on Windows."""
    _check(cancel)
    command = [str(ffmpeg), "-nostdin", "-hide_banner", "-nostats", "-xerror",
               "-v", "info" if scan else "error", "-progress", "pipe:1", *args]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
        try:
            while True:
                _check(cancel)
                try:
                    output, log = process.communicate(timeout=.25)
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    times = re.findall(rb"out_time_us=(\d+)", output)
    if process.returncode or not times or int(times[-1]) <= 0:
        if b"no space left" in log.lower():
            raise OSError(errno.ENOSPC, "Disk full")
        raise ExportError("Převod se nezdařil. Zkontrolujte nahrávku a připojení disku.")
    return round(int(times[-1]) / 1000), log


def _plan(ffmpeg, source, cancel):
    duration, log = _run(ffmpeg, ["-i", str(source), "-map", "0:a:0", "-af",
                                 "silencedetect=noise=-40dB:d=0.28", "-f", "null", "-"],
                         cancel, scan=True)
    pauses = []
    for end, length in re.findall(rb"silence_end: ([\d.]+)\s*\|\s*silence_duration: ([\d.]+)", log):
        ms = round(float(length) * 1000)
        pauses.append((round(float(end) * 1000) - ms // 2, ms))
    title = source.stem
    breaks = []
    try:
        data, _ = _metadata(source)
        if abs(data["duration_ms"] - duration) <= 250:
            title = str(data.get("title") or title)
            breaks = [c["start_ms"] for c in data["chapters"]] + data.get("speech_breaks_ms", [])
            breaks = [t for t in breaks if type(t) is int and 0 < t < duration]
    except (OSError, KeyError, ValueError, TypeError):
        pass  # Older or copied audiobooks may have no chapter file.
    return safe_filename(title), duration, track_starts(duration, breaks, pauses)


def export_mp3(source: Path, destination: Path, *, progress=None, cancel=None):
    """Publish a new album only after every track was successfully written."""
    cancel = cancel or threading.Event()
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise ExportError("V programu chybí převodník MP3. Nainstalujte znovu celý BookTr.")
    if source.suffix.lower() not in {".m4b", ".wav"} or not source.is_file():
        raise ExportError("Nahrávku se nepodařilo najít. Zkontrolujte původní soubor.")
    if not destination.is_dir():
        raise ExportError("Disk není dostupný. Připojte ho a zkuste to znovu.")
    title, duration, starts = _plan(ffmpeg, source, cancel)
    count = len(starts)
    # 128 kb/s plus headers and allocation overhead per track.
    needed = duration * 16 + count * 65536
    if shutil.disk_usage(destination).free < needed:
        raise ExportError(f"Na disku není dost místa. Potřebujete přibližně {needed // 1_000_000 + 1} MB.")
    folder = safe_filename(title, destination)
    width = max(3, len(str(count)))
    staging = Path(tempfile.mkdtemp(prefix=".booktr-", dir=destination))
    try:
        for i, start in enumerate(starts):
            _check(cancel)
            if progress:
                progress(i + 1, count)
            number = str(i + 1).zfill(width)
            output = staging / f"{number}.mp3"
            end = starts[i + 1] if i + 1 < count else duration
            limit = ["-t", f"{(end - start)/1000:.3f}"] if i + 1 < count else []
            written, _ = _run(ffmpeg, [
                "-ss", f"{start/1000:.3f}", "-i", str(source), *limit,
                "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                "-ar", "44100", "-ac", "2", "-c:a", "libmp3lame", "-b:a", "128k",
                "-id3v2_version", "3", "-metadata", f"album={title}",
                "-metadata", f"title={number} - {title}", "-metadata", f"track={i+1}/{count}",
                "-n", str(output)], cancel)
            if abs(written - (end - start)) > 250 or output.stat().st_size < 100:
                raise ExportError("Část nahrávky není úplná. Zkontrolujte volné místo na disku.")
        _check(cancel)
        target = destination / folder
        index = 1
        while os.path.lexists(target):
            index += 1
            target = destination / f"{folder} ({index})"
        staging.rename(target)
        return target, count
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
