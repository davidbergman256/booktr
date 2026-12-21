"""Build, check and zip an unpack-once Windows x64 release using uv on any host."""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import wave
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
NAME = "BookTr-Windows-x64"
PYTHON = "cpython-3.12.13-windows-x86_64-none"
TARGET = ["--python-platform", "x86_64-pc-windows-msvc", "--python-version", "3.12"]
LOCK = BUILD / "windows-x64.lock"
VOICE_SAMPLES = ("chirp-Gacrux.wav", "eleven-v4-turbo.wav", "eleven-v4.wav", "eleven-flash.wav")


def run(*args, **kwargs):
    subprocess.run([str(a) for a in args], cwd=ROOT, check=True, **kwargs)


def build_launcher(work: Path, output: Path):
    tools = work / "compiler"
    run("uv", "pip", "install", "--target", tools, "--only-binary", ":all:", "ziglang==0.14.1")
    zig = tools / "ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    run(zig, "cc", "-target", "x86_64-windows-gnu", "-Os", "-s", "-Wall", "-Werror",
        "-municode", "-Wl,--subsystem,windows", BUILD / "windows_launcher.c", "-o", output, "-luser32")


def install_runtime(work: Path, runtime: Path):
    run("uv", "python", "install", "--no-bin", "--install-dir", work / "python", PYTHON)
    python = work / "python" / PYTHON
    runtime.mkdir()
    for file in ("python.exe", "pythonw.exe", "python3.dll", "python312.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copyfile(python / file, runtime / file)
    for folder in ("Lib", "DLLs", "tcl"):
        shutil.copytree(python / folder, runtime / folder, ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", "site-packages", "ensurepip", "idlelib", "turtledemo",
            "_test*.pyd", "*.lib", "*.pdb", ".DS_Store"))
    site = runtime / "Lib" / "site-packages"
    run("uv", "pip", "install", "--target", site, *TARGET, "--only-binary", ":all:",
        "--require-hashes", "-r", LOCK)
    # Console scripts aren't used and can refer back to the build machine.
    if (site / "bin").exists():
        shutil.rmtree(site / "bin")
    # The CustomTkinter wheel ships Finder metadata in its theme directory.
    for metadata in site.rglob(".DS_Store"):
        metadata.unlink()
    src = ROOT / "src" / "booktr"
    for path in [*src.rglob("*.py"), *src.glob("assets/*.typ"), src / "assets" / "player.html",
                 *(src / "assets" / "voices" / name for name in VOICE_SAMPLES)]:
        target = site / "booktr" / path.relative_to(src)
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".py":
            compile(path.read_bytes(), str(target), "exec")
        shutil.copyfile(path, target)
    shutil.copyfile(BUILD / "launch.py", runtime / "launch.py")


def verify_pe(path: Path):
    """Reject host-native binaries and console launchers before shipping."""
    with path.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError(f"Missing DOS header in {path.name}")
        f.seek(60)
        offset = struct.unpack("<I", f.read(4))[0]
        f.seek(offset)
        if f.read(6) != b"PE\0\0\x64\x86":
            raise ValueError(f"Expected an x64 PE file for {path.name}")
        if path.name == "BookTr.exe":
            f.seek(offset + 24 + 68)
            if struct.unpack("<H", f.read(2))[0] != 2:
                raise ValueError("Expected a Windows GUI launcher")


def verify_folder(root: Path):
    required = [
        "BookTr.exe", "Verify.cmd", "START.txt", "runtime/pythonw.exe", "runtime/python.exe",
        "runtime/python312.dll", "runtime/launch.py", "runtime/DLLs/_tkinter.pyd", "runtime/DLLs/winsound.pyd",
        "runtime/tcl/tcl8.6/init.tcl", "runtime/tcl/tk8.6/tk.tcl",
    ]
    site = "runtime/Lib/site-packages/"
    required.extend(site + file for file in (
        "booktr/__main__.py", "booktr/assets/book.typ", "booktr/audio/providers.py", "typst/_typst.pyd",
        "pypdfium2_raw/pdfium.dll", "customtkinter/assets/themes/green.json",
        "google/auth/__init__.py", "openai/__init__.py", "certifi/cacert.pem",
        "booktr/audio/previews.py", "booktr/audio/player.py", "booktr/assets/player.html",
        "booktr/credentials.py", "booktr/gui_keys.py", "keyring/backends/Windows.py",
        "win32ctypes/pywin32/win32cred.py",
    ))
    for filename in required:
        if not (root / filename).is_file():
            raise ValueError(f"Missing {filename}")
    if not list((root / site / "imageio_ffmpeg/binaries").glob("ffmpeg-*.exe")):
        raise ValueError("No Windows FFmpeg")
    for name in VOICE_SAMPLES:
        recording = root / site / "booktr/assets/voices" / name
        with wave.open(str(recording), "rb") as reader:
            if (reader.getnchannels(), reader.getsampwidth(), reader.getframerate()) != (1, 2, 24000):
                raise ValueError(f"Invalid narrator sample: {name}")
            if len(reader.readframes(reader.getnframes())) != reader.getnframes() * 2:
                raise ValueError(f"Truncated narrator sample: {name}")
    for path in root.rglob("*"):
        if (path.is_symlink() or path.name.lower().startswith(".env")
                or path.name.lower() in {"config.json", "preferences.json", "credentials.json", ".ds_store"}
                or path.suffix.lower() in {".pyc", ".pyo", ".so", ".dylib", ".key", ".pfx"}):
            raise ValueError(f"Unexpected package file {path.relative_to(root)}")
        if path.suffix.lower() in {".dll", ".pyd", ".exe"}:
            verify_pe(path)


def enable_document_ai(root):
    (root / "runtime/Lib/site-packages/tessdata/document-ai").write_text("v5.1.2\n", encoding="ascii")
    shutil.copyfile(ROOT / "scripts/connect_document_ai.py", root / "runtime/connect_document_ai.py")
    (root / "Connect Google.cmd").write_text(
        '@echo off\n"%~dp0runtime\\python.exe" -I -B -X utf8 "%~dp0runtime\\connect_document_ai.py"\npause\n',
        encoding="ascii", newline="\r\n")
    (root / "OCR.txt").write_text(
        "BookTr V5.1.2 – Google Document AI (EU) + OpenAI\n"
        "Snímky skenovaných stránek se posílají Googlu a OpenAI. Překlad vyžaduje internet.\n"
        "Pro nové přihlášení nainstalujte Google Cloud CLI a spusťte Connect Google.cmd.\n"
        "Použijte účet s přístupem k projektu booktr-ocr-benchmark. Přihlášení se uloží do\n"
        "Správce pověření Windows pod názvem BookTr / Document AI. Zde jej můžete odebrat.\n"
        "Při nedostupnosti Google OCR použije aplikace místní OCR a upozorní na to ve zprávě.\n"
        "Pracovní soubory včetně rozpoznaného textu jsou v %APPDATA%\\BookTr\\jobs-v512.\n",
        encoding="utf-8-sig")


def build(destination: Path, *, ocr_first=False, document_ai=False):
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bt-") as tmp:
        work = Path(tmp)
        name = "BookTr-Windows-V5.1.2" if document_ai else "BookTr-Windows-OCRFirst" if ocr_first else NAME
        root = work / name
        root.mkdir()
        build_launcher(work, root / "BookTr.exe")
        install_runtime(work, root / "runtime")
        if ocr_first or document_ai:
            from install_windows_ocr import install
            install(root / "runtime/Lib/site-packages")
        if document_ai:
            enable_document_ai(root)
        for src, dest in (("Verify.cmd", "Verify.cmd"), ("windows-start.txt", "START.txt")):
            text = (BUILD / src).read_text(encoding="utf-8")
            (root / dest).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
        verify_folder(root)
        if os.name == "nt":
            run(root / "BookTr.exe", "--self-test", timeout=180)
        with tempfile.TemporaryDirectory(prefix=".booktr-", dir=destination) as staging:
            archive = Path(staging) / f"{name}.zip"
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as out:
                for path in sorted(root.rglob("*")):
                    if path.is_file():
                        out.write(path, path.relative_to(work).as_posix())
            with zipfile.ZipFile(archive) as z:
                if failed := z.testzip():
                    raise ValueError(f"Failed CRC for {failed}")
                print(f"Verified {len(z.infolist())} files")
            with archive.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            final = destination / archive.name
            os.replace(archive, final)
            final.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
            print(f"{final} ({final.stat().st_size / 2**20:.1f} MiB) {digest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--ocr-first", action="store_true", help="Bundle local OCR and use a separate job library")
    parser.add_argument("--document-ai", action="store_true", help="Google EU OCR, local fallback and line-based layout")
    parser.add_argument("--refresh-lock", action="store_true")
    args = parser.parse_args()
    if args.refresh_lock:
        run("uv", "pip", "compile", "pyproject.toml", *TARGET, "--only-binary", ":all:",
            "--generate-hashes", "--no-annotate", "--no-header", "--quiet", "-o", LOCK)
    build(args.output.resolve(), ocr_first=args.ocr_first, document_ai=args.document_ai)
