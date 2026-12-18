"""Chybová vrstva proti panice: každá výjimka se přeloží na klidnou českou zprávu.

Technické detaily jdou vždy do logu, nikdy na obrazovku.
"""
from __future__ import annotations

import errno
import logging
import re

from . import strings_cs

log = logging.getLogger("booktr")

# PDFium FPDF_ERR_PASSWORD (4) and FPDF_ERR_SECURITY (5): the file opens only with a password.
PDFIUM_LOCKED = (4, 5)


class BookTrError(Exception):
    """Chyba s kategorií, na kterou má GUI přátelskou českou hlášku."""

    def __init__(self, code: str, detail: str = "", permanent: bool = False):
        if code not in strings_cs.ERRORS:
            code = "unknown"
        self.code = code
        self.detail = detail
        # The input itself can never be processed (locked or unreadable file):
        # the job must not be offered for resuming on the next start.
        self.permanent = permanent or code == "encrypted"
        super().__init__(f"{code}: {detail}")


# Diagnostic tokens are identifiers only: a value that could carry prompt text,
# book content or a key (spaces, quotes, base64 padding...) is never recorded.
_TOKEN = re.compile(r"[A-Za-z0-9_.:/\[\]-]{1,80}")


def _token(value) -> str:
    value = str(value) if value is not None else ""
    return value if _TOKEN.fullmatch(value) and not value.startswith("sk-") else ""


def api_failure_detail(exc: Exception, stage: str = "") -> str:
    """Diagnostics of a failed API call for the log and the helper.

    Names the stage, HTTP status, provider error code/param, request id and
    endpoint; never the message, prompt, book text, images or credentials.
    """
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    request_id = getattr(exc, "request_id", None)
    if request_id is None:
        try:
            request_id = exc.response.headers.get("x-request-id")
        except AttributeError:
            pass
    try:
        endpoint = exc.request.url.path
    except AttributeError:
        endpoint = None
    fields = [
        ("stage", stage),
        ("type", type(exc).__name__),
        ("http", getattr(exc, "status_code", None)),
        ("code", getattr(exc, "code", None) or error.get("code")),
        ("param", getattr(exc, "param", None) or error.get("param")),
        ("request_id", request_id),
        ("endpoint", endpoint),
    ]
    return "API request failed: " + " ".join(
        f"{key}={val}" for key, raw in fields if (val := _token(raw)))


# A rate limit lifted only in hours (a daily or free-tier budget) cannot be
# waited out by retrying: tell the user the service is exhausted for now.
LONG_RATE_LIMIT_SECONDS = 600
_RETRY_IN = re.compile(r"try again in\s+(?:(\d+)h)?\s*(?:(\d+)m(?!s))?\s*(?:([\d.]+)s)?", re.I)


def long_rate_limit(exc: Exception) -> bool:
    """A 429 whose wait (Retry-After or "try again in 9h39m") is ten minutes or more."""
    if type(exc).__name__ != "RateLimitError" and getattr(exc, "status_code", None) != 429:
        return False
    wait = 0.0
    try:
        wait = float(getattr(exc, "response", None).headers.get("retry-after", 0) or 0)
    except (AttributeError, ValueError, TypeError):
        pass
    if match := _RETRY_IN.search(str(exc)):
        hours, minutes, seconds = match.groups()
        wait = max(wait, int(hours or 0) * 3600 + int(minutes or 0) * 60 + float(seconds or 0))
    return wait >= LONG_RATE_LIMIT_SECONDS


def api_status_category(status) -> str | None:
    """Category of an HTTP error status from the translation service."""
    if not isinstance(status, int):
        return None
    if status == 401:
        return "auth"
    if status in (403, 404):
        return "model"
    if status in (408, 409, 429) or status >= 500:
        return "network"
    if 400 <= status < 500:
        return "request"
    return None


def categorize(exc: Exception, stage: str = "") -> BookTrError:
    """Zařadí libovolnou výjimku do kategorie s českou hláškou.

    ``stage`` names the engine stage that failed; it is recorded in the
    diagnostics of translation-service failures.
    """
    if isinstance(exc, BookTrError):
        return exc
    name = type(exc).__name__
    text = str(exc)

    if name == "AuthenticationError":
        return BookTrError("auth", text)
    if name == "RateLimitError" and "insufficient_quota" in text:
        return BookTrError("quota", text)
    if long_rate_limit(exc):
        return BookTrError("quota", api_failure_detail(exc, stage))
    # Any other OpenAI status error (400 Bad Request, 422, 5xx...) is the
    # service's answer, not a crash: blame the service with a request id.
    if hasattr(exc, "response") and (kind := api_status_category(getattr(exc, "status_code", None))):
        return BookTrError(kind, api_failure_detail(exc, stage))
    if name in ("APIConnectionError", "APITimeoutError"):
        return BookTrError("network", api_failure_detail(exc, stage))
    if name == "PdfiumError" and getattr(exc, "err_code", None) in PDFIUM_LOCKED:
        return BookTrError("encrypted", text)
    # pdfplumber wraps pdfminer failures in "PdfminerException".
    if name == "PdfiumError" or "PDF" in name or name.startswith("Pdfminer"):
        return BookTrError("bad_pdf", text)
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return BookTrError("disk_full", text)
    if isinstance(exc, PermissionError):
        return BookTrError("output_locked", text)
    return BookTrError("unknown", f"{name}: {text}")


def friendly_message(err: BookTrError, config) -> str:
    """Česká hláška pro uživatele, doplněná o jméno a telefon pomocníka."""
    template = strings_cs.ERRORS[err.code]
    return template.format(
        helper_name=getattr(config, "helper_name", ""),
        helper_phone=getattr(config, "helper_phone", ""),
    ).strip()


def action_label(err: BookTrError) -> str:
    return strings_cs.ERROR_ACTIONS.get(err.code, strings_cs.QUIT)
