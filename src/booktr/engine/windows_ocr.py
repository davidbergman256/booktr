"""Offline line evidence from the optional, installed Windows OCR engine."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading

# Windows PowerShell includes the WinRT projections. The command is constant.
# File names and document contents never become shell syntax.
_COMMAND = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and
        $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } |
    Select-Object -First 1
function Read-Operation($operation, [Type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
$engine = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]::TryCreateFromUserProfileLanguages()
if (!$engine) { exit 1 }
$fileType = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$file = Read-Operation ($fileType::GetFileFromPathAsync($env:BOOKTR_SCAN)) $fileType
$stream = Read-Operation ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType,Windows.Storage.Streams,ContentType=WindowsRuntime])
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$decoder = Read-Operation ($decoderType::CreateAsync($stream)) $decoderType
$bitmap = Read-Operation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime])
$result = Read-Operation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime])
foreach ($line in $result.Lines) { [Console]::WriteLine($line.Text) }
"""
_SLOTS = threading.BoundedSemaphore(2)


def read_lines(path: Path) -> str:
    if sys.platform != "win32":
        return ""
    run = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        with _SLOTS:
            result = subprocess.run(
                [str(run), "-NoProfile", "-NonInteractive", "-Command", _COMMAND],
                env={**os.environ, "BOOKTR_SCAN": str(path.resolve())},
                stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        return result.stdout.decode("utf-8").strip() if result.returncode == 0 else ""
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        return ""
