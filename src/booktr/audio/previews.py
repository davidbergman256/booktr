"""Play the same short Czech passage from each API, without a live request."""
from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path

from .providers import CHARON_VOICE, DEFAULT_GOOGLE_VOICE, GEORGE_VOICE

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "assets" / "voices"
SAMPLES = {"normal": "chirp-Gacrux.wav", "turbo": "eleven-v4-turbo.wav",
           "advanced": "eleven-v4.wav", "flash": "eleven-flash.wav"}


def voice_label(config, mode=None):
    mode = mode or config.voice_mode
    if mode in ("normal", "charon"):
        voice = CHARON_VOICE if mode == "charon" else config.google_voice
        return f"Google Chirp 3 HD · {voice.removeprefix('cs-CZ-Chirp3-HD-')}"
    model = {"flash": "Flash v2.5", "turbo": "Eleven v4 Turbo"}.get(mode, "Eleven v4")
    return f"ElevenLabs · {model}"


def preview_path(config, mode):
    if mode not in SAMPLES:
        return None
    # Avoid playing a demo of a different speaker for a custom configuration.
    if mode == "normal" and config.google_voice != DEFAULT_GOOGLE_VOICE:
        return None
    if mode in ("advanced", "flash", "turbo") and config.elevenlabs_voice_id not in ("", GEORGE_VOICE):
        return None
    if mode == "advanced" and config.elevenlabs_model != "eleven_v4":
        return None
    return SAMPLE_DIR / SAMPLES[mode]


class PreviewPlayer:
    """One stoppable preview per settings window, with no volume changes."""
    def __init__(self):
        self.process = None
        self.active = False

    def play(self, path):
        self.stop()
        with wave.open(str(path), "rb") as recording:
            duration_ms = round(recording.getnframes() * 1000 / recording.getframerate())
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        else:
            executable = "/usr/bin/afplay" if sys.platform == "darwin" else "aplay"
            self.process = subprocess.Popen([executable, str(path)], stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self.active = True
        return duration_ms

    def stop(self):
        if not self.active:
            return
        self.active = False
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(None, 0)
        elif self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=.3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
            self.process = None
