"""HTTP adapters for Czech Chirp 3 HD, Eleven v4 and Eleven Flash narration.

    Requests never put secrets in query strings or exception text. Provider
    errors are reported with a status code; neither book text nor response
    bodies containing account data are written to logs.
"""
from __future__ import annotations

import base64
import io
import random
import re
import threading
import time
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from ..errors import BookTrError

SAMPLE_RATE = 24000
DEFAULT_GOOGLE_VOICE = "cs-CZ-Chirp3-HD-Gacrux"
CHARON_VOICE = "cs-CZ-Chirp3-HD-Charon"
GEORGE_VOICE = "JBFqnCBsd6RMkjVDRZzb"
FLASH_MODEL = "eleven_flash_v2_5"
TURBO_MODEL = "eleven_v4_turbo"


def eleven_model(config):
    mode = getattr(config, "voice_mode", "advanced")
    if mode == "turbo":
        return TURBO_MODEL
    if mode in ("normal", "charon", "flash"):
        return FLASH_MODEL
    return getattr(config, "elevenlabs_model", "eleven_v4")


def eleven_edition(model):
    return {FLASH_MODEL: "ElevenLabs Flash", TURBO_MODEL: "ElevenLabs v4 Turbo"}.get(model, "ElevenLabs v4")

_TRANSIENT_STATUSES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class PcmAudio:
    """Interleaved little-endian PCM samples, with no file header."""
    frames: bytes
    sample_rate: int = SAMPLE_RATE
    channels: int = 1
    sample_width: int = 2

    def __post_init__(self):
        if self.sample_rate <= 0 or self.channels <= 0 or self.sample_width not in (1, 2, 3, 4):
            raise ValueError("Speech provider returned an invalid PCM format")
        if not self.frames or len(self.frames) % (self.channels * self.sample_width):
            raise ValueError("Speech provider returned empty or truncated PCM audio")

    @classmethod
    def from_wav(cls, data: bytes) -> "PcmAudio":
        with wave.open(io.BytesIO(data), "rb") as reader:
            count = reader.getnframes()
            frames = reader.readframes(count)
            if len(frames) != count * reader.getnchannels() * reader.getsampwidth():
                raise ValueError("Truncated WAV response")
            return cls(frames, reader.getframerate(), reader.getnchannels(), reader.getsampwidth())


class HttpProvider:
    auto_workers = 8
    spoken_pauses = True
    starting_limit = 8
    request_interval = 0.0

    def __init__(self, *, client: httpx.Client | None = None, sleep=time.sleep, cancel_event=None):
        self.client = client or httpx.Client(timeout=httpx.Timeout(240, connect=20))
        self._owns_client = client is None
        self._sleep = sleep
        self.cancel_event = cancel_event
        self._gate = threading.Condition()
        self._active = 0
        self._limit = self.starting_limit
        self._next_start = 0.0
        self._fatal = None
        self.pause_event = None
        self.stop_event = None
        self._attempts = self._successes = self._credits = self._reported = 0

    def usage(self):
        with self._gate:
            return {"requests": self._attempts, "responses": self._successes,
                    "credits": self._credits if self._successes == self._reported else None,
                    "concurrency": self._limit}

    def _admit(self):
        # All workers share one rate gate. A retry also consumes a request.
        with self._gate:
            while True:
                self._check_cancelled()
                if self._fatal:
                    raise BookTrError(*self._fatal)
                if self.pause_event is not None and not self.pause_event.is_set():
                    self._gate.wait(.2)
                    continue
                now = time.monotonic()
                if self._active < self._limit and now >= self._next_start:
                    self._active += 1
                    self._attempts += 1
                    self._next_start = now + self.request_interval
                    return
                self._gate.wait(min(.2, max(.005, self._next_start - now))
                                if self._active < self._limit else .2)

    def _release(self, response, error):
        with self._gate:
            self._active -= 1
            if error is not None:
                self._fatal = (error.code, error.detail)
            if response is not None:
                limit = response.headers.get("maximum-concurrent-requests", "")
                if limit.isascii() and limit.isdecimal() and len(limit) <= 6 and int(limit) > 0:
                    self._limit = min(self.auto_workers, int(limit))
                if response.status_code == 429:
                    self._limit = max(1, self._limit - 1)
                    retry = response.headers.get("retry-after")
                    if retry:
                        self._next_start = max(self._next_start, time.monotonic() + _retry_delay(retry, 0))
                if response.is_success:
                    self._successes += 1
                    cost = response.headers.get("character-cost", "")
                    if cost.isascii() and cost.isdecimal() and len(cost) <= 10:
                        self._credits += int(cost)
                        self._reported += 1
            self._gate.notify_all()

    def _check_cancelled(self):
        if any(event is not None and event.is_set() for event in (self.cancel_event, self.stop_event)):
            raise BookTrError("cancelled", "Audiobook generation cancelled")

    def _wait(self, seconds):
        self._check_cancelled()
        if self.stop_event is not None:
            # A different worker may have hit an account error while this
            # one is backing off. Don't delay shutdown for the full retry.
            deadline = time.monotonic() + seconds
            while (remaining := deadline - time.monotonic()) > 0:
                self.stop_event.wait(min(.2, remaining))
                self._check_cancelled()
        elif self.cancel_event is not None:
            if self.cancel_event.wait(seconds):
                self._check_cancelled()
        else:
            self._sleep(seconds)

    def close(self):
        if self._owns_client:
            self.client.close()

    def _request(self, method: str, url: str, *, json=None, params=None) -> httpx.Response:
        generation = method == "POST"
        for attempt in range(6):
            self._check_cancelled()
            headers = self._headers()
            if generation:
                self._admit()
            response = error = None
            try:
                response = self.client.request(method, url, headers=headers, json=json, params=params)
                if response.is_success:
                    return response
                if response.status_code in _TRANSIENT_STATUSES and attempt < 5:
                    delay = _retry_delay(response.headers.get("retry-after"), attempt)
                else:
                    code = {401: "auth", 403: "auth", 402: "audio_payment", 429: "quota"}.get(
                        response.status_code, "unknown")
                    if response.status_code in (400, 401):
                        # ElevenLabs can return 401 for a valid key with no
                        # remaining credits. Never log the account's message.
                        try:
                            reason = response.json()["detail"]["status"]
                            if reason == "quota_exceeded":
                                code = "audio_payment"
                            elif reason == "voice_not_found":
                                code = "audio_config"
                        except (KeyError, TypeError, ValueError):
                            pass
                    error = BookTrError(code, f"Speech service returned HTTP {response.status_code}")
            except httpx.TransportError as exc:
                if generation and not isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)):
                    # A lost response may already have spent the reader's credits.
                    error = BookTrError("audio_uncertain", "Speech response lost after sending a request")
                elif attempt == 5:
                    error = BookTrError("network", "Speech service connection failed after retries")
                else:
                    delay = min(30, 2 ** attempt) + random.random()
            finally:
                if generation:
                    self._release(response, error)
            if error:
                raise error
            self._wait(delay)
        raise AssertionError("unreachable")


def _retry_delay(header: str | None, attempt: int) -> float:
    if header:
        try:
            return min(60, max(0, float(header)))
        except ValueError:
            try:
                seconds = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
                return min(60, max(0, seconds))
            except (ValueError, TypeError):
                pass
    return min(30, 2 ** attempt) + random.random()


class GoogleProvider(HttpProvider):
    """Google's synchronous API returns a WAV container for LINEAR16."""
    uses_context = False
    request_interval = 1 / 3  # 180 starts/minute, including retries.
    max_chars = None
    max_bytes = 4500  # 5,000 byte API maximum; leave headroom.

    def __init__(self, config, **kwargs):
        super().__init__(**kwargs)
        self.voice = (CHARON_VOICE if getattr(config, "voice_mode", "") == "charon"
                      else getattr(config, "google_voice", DEFAULT_GOOGLE_VOICE))
        self.project = getattr(config, "google_cloud_project", "")
        self._api_key = getattr(config, "google_api_key", "")
        self._credentials_file = getattr(config, "google_credentials_file", None)
        self._credentials = None
        self._auth_lock = threading.Lock()
        self.identity = {"provider": "google", "voice": self.voice, "model": "chirp3-hd",
                         "language": "cs-CZ", "sample_rate": SAMPLE_RATE}

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["x-goog-api-key"] = self._api_key
        else:
            # Refresh credentials under a lock; HTTP requests remain concurrent.
            with self._auth_lock:
                try:
                    import google.auth
                    from google.auth.transport.requests import Request
                    if self._credentials is None:
                        scopes = ["https://www.googleapis.com/auth/cloud-platform"]
                        if self._credentials_file:
                            from google.oauth2.service_account import Credentials
                            self._credentials = Credentials.from_service_account_file(
                                self._credentials_file, scopes=scopes)
                        else:
                            self._credentials, discovered_project = google.auth.default(scopes=scopes)
                            self.project = self.project or discovered_project or ""
                    if not self._credentials.valid:
                        self._credentials.refresh(Request())
                    headers["Authorization"] = f"Bearer {self._credentials.token}"
                except Exception:
                    raise BookTrError("audio_config", "Google Cloud credentials unavailable") from None
        # A standard API key already selects its owning billing/quota project.
        # A user-project override requires an authenticated IAM principal and
        # should only accompany OAuth/ADC credentials, never an API key.
        if self.project and not self._api_key:
            headers["x-goog-user-project"] = self.project
        return headers

    def validate(self):
        if not self.voice.startswith("cs-CZ-Chirp3-HD-"):
            raise BookTrError("config", "Choose a Czech Chirp 3 HD voice")
        voices = self._request("GET", "https://texttospeech.googleapis.com/v1/voices",
                               params={"languageCode": "cs-CZ"}).json().get("voices", [])
        if not any(voice.get("name") == self.voice for voice in voices):
            raise BookTrError("config", "The configured Czech Google voice is unavailable")

    def synthesize(self, text: str, **_) -> PcmAudio:
        if len(text.encode("utf-8")) > 5000:
            raise ValueError("Google speech input exceeds 5,000 UTF-8 bytes")
        response = self._request("POST", "https://texttospeech.googleapis.com/v1/text:synthesize", json={
            "input": {"text": text},
            "voice": {"languageCode": "cs-CZ", "name": self.voice},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SAMPLE_RATE},
        })
        try:
            audio = PcmAudio.from_wav(base64.b64decode(response.json()["audioContent"], validate=True))
        except (KeyError, ValueError, EOFError, wave.Error):
            raise BookTrError("unknown", "Google returned invalid speech audio") from None
        if (audio.sample_rate, audio.channels, audio.sample_width) != (SAMPLE_RATE, 1, 2):
            raise BookTrError("unknown", "Google returned an unexpected speech audio format")
        return audio


class ElevenLabsProvider(HttpProvider):
    # Start with one request, then follow this account's model-specific
    # maximum-concurrent-requests header. The dialogue endpoint recommends
    # <=2,000 characters to prevent early termination.
    starting_limit = 1
    max_chars = 1800
    max_bytes = None

    def __init__(self, config, **kwargs):
        super().__init__(**kwargs)
        self._api_key = getattr(config, "elevenlabs_api_key", "")
        self.voice = getattr(config, "elevenlabs_voice_id", "") or GEORGE_VOICE
        self.flash = getattr(config, "voice_mode", "") == "flash"
        # Billing metadata must never change the audio cache fingerprint.
        self.model_rates = None
        self.model = eleven_model(config)
        self.turbo = getattr(config, "voice_mode", "") == "turbo"
        if self.flash:
            self.max_chars = 3000
        self.identity = {"provider": "elevenlabs", "voice": self.voice, "model": self.model,
                         "language": "cs", "sample_rate": SAMPLE_RATE}

    def _headers(self) -> dict:
        if not self._api_key:
            raise BookTrError("audio_config", "ElevenLabs credentials unavailable")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", self.voice):
            raise BookTrError("audio_config", "Invalid ElevenLabs voice ID")
        return {"xi-api-key": self._api_key, "Content-Type": "application/json"}

    def validate(self):
        if not self.flash and not self.turbo and self.model != "eleven_v4":
            raise BookTrError("config", "Advanced narration requires the Eleven v4 model")
        models = self._request("GET", "https://api.elevenlabs.io/v1/models").json()
        selected = next((model for model in models if model.get("model_id") == self.model
                         and model.get("can_do_text_to_speech")), None)
        if selected is None:
            raise BookTrError("audio_config", "The selected ElevenLabs model is unavailable")
        self.model_rates = selected.get("model_rates")
        voice = self._request("GET", f"https://api.elevenlabs.io/v1/voices/{self.voice}").json()
        if voice.get("voice_id") != self.voice:
            raise BookTrError("config", "The configured ElevenLabs narrator voice is unavailable")

    def synthesize(self, text: str, *, previous_text: str = "", future_text: str = "") -> PcmAudio:
        if len(text) > (self.max_chars if self.flash else 2000):
            raise ValueError("ElevenLabs speech input exceeds the chunk limit")
        body = {"model_id": self.model, "language_code": "cs"}
        if self.flash:
            endpoint = f"text-to-speech/{self.voice}"
            body.update(text=text, apply_text_normalization="auto")
        else:
            endpoint = "text-to-dialogue"
            body.update(inputs=[{"text": text, "voice_id": self.voice}], apply_text_normalization="on")
        if previous_text:
            body["previous_text"] = previous_text[-100:]
        if future_text:
            body["next_text" if self.flash else "future_text"] = future_text[:100]
        response = self._request("POST", f"https://api.elevenlabs.io/v1/{endpoint}", json=body,
                                 params={"output_format": "pcm_24000"})
        if "json" in response.headers.get("content-type", "").lower() or response.content.startswith(b"RIFF"):
            raise BookTrError("unknown", "Expected raw ElevenLabs PCM audio")
        try:
            return PcmAudio(response.content)
        except ValueError:
            raise BookTrError("unknown", "ElevenLabs returned empty or truncated speech audio") from None


def make_provider(config, **kwargs):
    mode = getattr(config, "voice_mode", "normal")
    if mode in ("normal", "charon"):
        return GoogleProvider(config, **kwargs)
    if mode in ("advanced", "flash", "turbo"):
        return ElevenLabsProvider(config, **kwargs)
    raise BookTrError("config", "Unknown audiobook voice mode")
