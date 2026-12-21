"""Jediné místo, kudy jdou volání modelů.

- 5 pokusů s exponenciálním čekáním (2 s → 60 s, s náhodným rozptylem)
- výpadek internetu nevyhazuje chybu: čeká, každých 30 s zkouší spojení
  a sám pokračuje (GUI mezitím ukazuje klidný proužek)
- JSON odpovědi se vynucují přes response_format, parsování má jeden opravný dotaz
"""
from __future__ import annotations

import base64
import json
import logging
import random
import socket
import threading
import time
from contextlib import contextmanager

from .errors import BookTrError, quota_exhausted
from .usage import Usage

log = logging.getLogger("booktr.api")

PROBE_HOST = ("api.openai.com", 443)
OFFLINE_POLL_SECONDS = 30
MAX_ATTEMPTS = 5
MAX_PARALLEL = 160


def concurrency_limit(headers: object) -> int | None:
    """Leave headroom for ~5k tokens per request and ~10 calls/slot/min."""
    try:
        rpm = int(headers.get("x-ratelimit-limit-requests"))
        tpm = int(headers.get("x-ratelimit-limit-tokens"))
    except (AttributeError, TypeError, ValueError):
        return None
    return max(1, min(MAX_PARALLEL, rpm // 12, tpm // 60000))


class ApiClient:
    def __init__(self, config, on_offline=None, on_online=None, cancel_event=None):
        self.cfg = config
        self.on_offline = on_offline or (lambda: None)
        self.on_online = on_online or (lambda: None)
        self.offline = threading.Event()
        self._client = None
        self._client_lock = threading.Lock()
        self.cancel_event = cancel_event or threading.Event()
        self.usage = Usage()
        self._gate = threading.Condition()
        self._active = 0
        self._blocked_until = 0.0
        self._ceiling = MAX_PARALLEL
        self._limits: dict[str, int] = {}
        self._fatal: BookTrError | None = None

    def start_job(self):
        """Keep learned account limits, but report only usage from this run."""
        with self._gate:
            self.usage = Usage()
            if self._fatal:
                self._fatal = None
                self._client = None

    @property
    def capacity(self):
        explicit = self.cfg.translation_workers
        slots = min(self._limits.values(), default=8) if explicit == "auto" else explicit
        return min(slots, self._ceiling)

    @contextmanager
    def _request_slot(self):
        with self._gate:
            while True:
                self._check_cancelled()
                if self._fatal:
                    raise BookTrError(self._fatal.code, self._fatal.detail)
                if self._active < self.capacity and time.monotonic() >= self._blocked_until:
                    self._active += 1
                    break
                self._gate.wait(.25)
        try:
            yield
        finally:
            with self._gate:
                self._active -= 1
                self._gate.notify()

    def _backoff(self, delay):
        with self._gate:
            now = time.monotonic()
            # A burst of simultaneous 429s is a single congestion event.
            if now >= self._blocked_until:
                self._ceiling = max(1, self.capacity // 2)
            self._blocked_until = max(self._blocked_until, now + delay)

    def _check_cancelled(self):
        if self.cancel_event.is_set():
            raise BookTrError("cancelled", "API request cancelled")

    # ---- veřejné rozhraní -----------------------------------------------------
    def complete(self, model: str, system: str, user: str,
                 images: list[bytes] | None = None, json_mode: bool | dict = False,
                 *, reasoning_effort: str | None = None) -> str:
        attempts = 0
        while True:
            self._check_cancelled()
            self._wait_until_online()
            try:
                with self._request_slot():
                    return self._request(model, system, user, images, json_mode, reasoning_effort)
            except BookTrError:
                raise
            except Exception as exc:  # noqa: BLE001 — klasifikujeme níže
                kind = self._classify(exc)
                if kind == "offline":
                    self._go_offline()
                    self._wait_until_online()
                    # A reachable TCP port doesn't imply a working TLS/proxy
                    # connection. Bound failed reconnects instead of spinning.
                    kind = "retry"
                if kind == "retry":
                    attempts += 1
                    if attempts >= MAX_ATTEMPTS:
                        raise BookTrError("network", f"API failed after retries ({type(exc).__name__})") from None
                    delay = min(60.0, 2.0 * (2 ** (attempts - 1))) + random.uniform(0, 1)
                    response = getattr(exc, "response", None)
                    try:
                        delay = max(delay, min(120.0, float(response.headers.get("retry-after", 0))))
                    except (AttributeError, ValueError, TypeError):
                        pass
                    if getattr(exc, "status_code", None) == 429 or type(exc).__name__ == "RateLimitError":
                        self._backoff(delay)
                    log.warning("API retry %d/%d in %.1fs (%s)", attempts, MAX_ATTEMPTS, delay, type(exc).__name__)
                    if self.cancel_event.wait(delay):
                        self._check_cancelled()
                    continue
                log.warning("API failure category=%s type=%s status=%s", kind, type(exc).__name__,
                            getattr(exc, "status_code", None))
                failure = BookTrError(kind, f"API request failed ({type(exc).__name__}, HTTP {getattr(exc, 'status_code', 'unknown')})")
                if kind in ("auth", "quota", "model"):
                    with self._gate:
                        self._fatal = failure
                        self._gate.notify_all()
                raise failure from None

    # ---- interní --------------------------------------------------------------
    def _ensure_client(self):
        with self._client_lock:
            if self._client is None:
                from openai import OpenAI

                self.cfg.require_translation()
                self._client = OpenAI(api_key=self.cfg.openai_api_key, timeout=self.cfg.api_timeout, max_retries=0)
        return self._client

    def _request(self, model, system, user, images, json_mode, reasoning_effort=None) -> str:
        client = self._ensure_client()
        if images:
            content = [{"type": "text", "text": user}]
            for png in images:
                b64 = base64.b64encode(png).decode("ascii")
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64}"},
                })
        else:
            content = user
        kwargs = {}
        if model.startswith("gpt-6"):
            # Each translated passage is unique, so writing its entire input
            # to a paid provider cache is wasteful. Reuse local checkpoints.
            kwargs["extra_body"] = {"prompt_cache_options": {"mode": "explicit"}}
        if isinstance(json_mode, dict) and model.startswith(("gpt-5", "gpt-6")):
            kwargs["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "translated_entries", "strict": True, "schema": json_mode,
            }}
        elif json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if model.startswith(("gpt-5", "gpt-6", "o3", "o4")):
            default = self.cfg.draft_reasoning_effort if model == self.cfg.model_draft else self.cfg.reasoning_effort
            kwargs["reasoning_effort"] = reasoning_effort or default
        response = client.chat.completions.with_raw_response.create(
            model=model,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": content}],
            **kwargs,
        )
        limit = concurrency_limit(response.headers)
        if limit is not None:
            with self._gate:
                if self._limits.get(model) != limit:
                    self._limits[model] = limit
                    self._gate.notify_all()
        resp = response.parse()
        usage = getattr(resp, "usage", None)
        self.usage.add(model, system.partition("]")[0].lstrip("[")[:24], usage,
                       request_id=response.headers.get("x-request-id"), response_id=getattr(resp, "id", None))
        if usage:
            log.info("api call model=%s in=%s out=%s", model,
                     usage.prompt_tokens, usage.completion_tokens)
        choice = resp.choices[0]
        if choice.finish_reason == "length":
            raise BookTrError("truncated", "Model response truncated; reduce chunk_words")
        if choice.finish_reason == "content_filter" or getattr(choice.message, "refusal", None):
            raise BookTrError("refused", "Model refused this translation request")
        return choice.message.content or ""

    @staticmethod
    def _classify(exc: Exception) -> str:
        name = type(exc).__name__
        if name in ("APITimeoutError", "TimeoutError"):
            return "retry"
        if name in ("APIConnectionError", "ConnectionError"):
            return "offline"
        if name == "AuthenticationError":
            return "auth"
        if name == "RateLimitError":
            return "quota" if quota_exhausted(exc) else "retry"
        status = getattr(exc, "status_code", None)
        if name in ("NotFoundError", "PermissionDeniedError") or status in (403, 404):
            return "model"
        if name in ("InternalServerError", "APIStatusError") and status is None:
            return "retry"
        if status in (408, 409, 429) or isinstance(status, int) and status >= 500:
            return "retry"
        if name in ("BadRequestError", "UnprocessableEntityError") or status in (400, 422):
            return "request"
        return "unknown"

    def _go_offline(self):
        if not self.offline.is_set():
            self.offline.set()
            log.warning("network offline — waiting")
            self.on_offline()

    def _wait_until_online(self):
        fir = True
        while self.offline.is_set():
            self._check_cancelled()
            if not fir:
                if self.cancel_event.wait(OFFLINE_POLL_SECONDS):
                    self._check_cancelled()
            fir = False
            try:
                socket.create_connection(PROBE_HOST, timeout=5).close()
            except OSError:
                continue
            self.offline.clear()
            log.info("network back online")
            self.on_online()


def parse_json_map(text: str) -> dict[str, str]:
    """Vytáhne z odpovědi JSON objekt {id: text}; toleruje ```json ploty."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else ""
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3]
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON ID: {key}")
            result[key] = value
        return result

    data = json.loads(cleaned, object_pairs_hook=unique_object)
    if not isinstance(data, dict):
        raise ValueError("expected JSON object")
    if any(not isinstance(k, str) or not isinstance(v, str) for k, v in data.items()):
        raise ValueError("expected string ids and string translation values")
    return data
