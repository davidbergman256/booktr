"""Output and cache paths shared by the desktop and command-line flows."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import sys


def _windows_desktop() -> Path | None:
    """Ask Windows for the actual Desktop, including redirected OneDrive folders."""
    import ctypes
    from uuid import UUID

    # FOLDERID_Desktop, in the little-endian layout used by Windows GUID.
    guid = ctypes.create_string_buffer(UUID("B4BFCC3A-DB2C-424C-B029-7FE99A87C641").bytes_le)
    output = ctypes.c_wchar_p()
    try:
        status = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(output))
        if status == 0 and output.value:
            return Path(output.value)
    except (AttributeError, OSError):
        pass
    finally:
        if output:
            ctypes.windll.ole32.CoTaskMemFree(output)
    return None


def desktop() -> Path:
    if sys.platform == "win32":
        known = _windows_desktop()
        if known and known.is_dir():
            return known
    folder = Path.home() / "Desktop"
    return folder if folder.is_dir() else Path.home()


def safe_filename(name: str, directory: Path | None = None) -> str:
    """Leave room for format suffixes on NTFS and UTF-8 filesystems."""
    value = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", name).strip(" .") or "kniha"
    if re.match(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)", value, re.I):
        value = "_" + value
    limit = 120
    if directory is not None and sys.platform == "win32":
        units = len(str(directory.absolute()).encode("utf-16-le")) // 2
        limit = max(16, min(limit, 220 - units))
    # Account for multibyte filenames (Czech, Japanese, emoji). A digest keeps
    # truncated names distinct even for a series sharing one long title.
    if len(value) > limit or len(value.encode("utf-8")) > 210:
        suffix = "-" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
        prefix = value.encode("utf-16-le")[:2 * (limit - len(suffix))].decode("utf-16-le", "ignore")
        prefix = prefix.encode("utf-8")[:210 - len(suffix)].decode("utf-8", "ignore")
        return prefix.rstrip(" .") + suffix
    return value


def windows_cache_path(path: Path) -> Path:
    """Use Win32 extended paths for internal cache files without changing their keys."""
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith("\\\\?\\") or len(absolute.encode("utf-16-le")) // 2 < 248:
        return path
    if absolute.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + absolute[2:])
    return Path("\\\\?\\" + absolute)


def speech_cache(job_dir: Path) -> Path:
    """Keep new large WAV checkpoints off roaming Windows profiles."""
    old = job_dir / "audio"
    local = os.environ.get("LOCALAPPDATA")
    roaming = os.environ.get("APPDATA")
    if sys.platform != "win32" or not local or not roaming or old.is_dir():
        return old
    # Explicit saved-job directories outside BookTr should stay self-contained.
    libraries = ("jobs", "jobs-ocr", "jobs-v5", "jobs-v51", "jobs-v511", "jobs-v512")
    if not any(job_dir.is_relative_to(Path(roaming) / "BookTr" / name) for name in libraries):
        return old
    key = hashlib.sha256(os.path.normcase(str(job_dir)).encode("utf-8")).hexdigest()[:32]
    return Path(local) / "BookTr" / "audio" / key
