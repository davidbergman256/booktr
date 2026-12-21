"""Chybová vrstva proti panice: každá výjimka se přeloží na klidnou českou zprávu.

Podrobnosti pro podporu obsahují jen ověřené údaje, nikdy celý text výjimky.
"""
from __future__ import annotations

import errno
import logging
import re
import traceback

from . import strings_cs

log = logging.getLogger("booktr")


class BookTrError(Exception):
    """Chyba s kategorií, na kterou má GUI přátelskou českou hlášku."""

    def __init__(self, code: str, detail: str = ""):
        if code not in strings_cs.ERRORS:
            code = "unknown"
        self.code = code
        self.detail = detail
        self.stage = ""
        self.chunk = ""
        self.pages = ()
        super().__init__(f"{code}: {detail}")


def quota_exhausted(exc: Exception) -> bool:
    # SDK versions differ in whether the message includes the provider fields.
    return (getattr(exc, "type", None) == "insufficient_quota"
            or getattr(exc, "code", None) in ("insufficient_quota", "credit_balance_exhausted")
            or "insufficient_quota" in str(exc))


def categorize(exc: Exception) -> BookTrError:
    """Zařadí libovolnou výjimku do kategorie s českou hláškou."""
    if isinstance(exc, BookTrError):
        return exc
    name = type(exc).__name__
    text = str(exc)

    if name == "AuthenticationError":
        return BookTrError("auth", text)
    if name == "RateLimitError" and quota_exhausted(exc):
        return BookTrError("quota", "Provider credit exhausted")
    if name == "PdfiumError" or "PDF" in name:
        return BookTrError("bad_pdf", text)
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return BookTrError("disk_full", text)
    if isinstance(exc, PermissionError):
        if str(exc.filename2 or exc.filename).lower().endswith((".json", ".md", ".typ")):
            return BookTrError("state_locked", "Cannot save internal checkpoint")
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


def diagnostic(err: BookTrError, progress: dict, original=None) -> str:
    """Safe to copy. Never include paths, provider bodies, source text or keys."""
    lines = [f"BookTr · {err.code}"]
    stage = err.stage or progress.get("stage")
    if isinstance(stage, str) and stage in strings_cs.STAGE_LABELS:
        cur, tot = progress.get("cur"), progress.get("tot")
        count = (f" · {cur}/{tot}" if stage == progress.get("stage") and
                 isinstance(cur, int) and isinstance(tot, int) and tot else "")
        lines.append(f"Fáze: {stage}{count}")
    detail = str(err.detail)
    reasons = {
        "No body text passed review": "Nepodařilo se zkontrolovat žádnou část překladu.",
        "No body text extracted": "Z předlohy se nepodařilo získat souvislý text.",
        "Untranslated or incomplete prose": "V překladu zůstal původní nebo zkrácený text i po opravě.",
        "footnote markers changed": "Nesouhlasí odkazy na poznámky pod čarou.",
        "unreadable scan gaps changed": "Nesouhlasí označení nečitelných míst.",
        "ID mismatch": "V odpovědi chybí části textu nebo jsou navíc.",
        "Possible missing text": "Při kontrole stránky chybí část textu.",
        "No content read": "Ze stránky se nepodařilo získat text.",
        "PDF publication stopped": "Výstup neprošel kontrolou před uložením PDF.",
        "Invalid OCR layout": "Nepodařilo se rozpoznat rozložení stránky.",
        "Model refused": "Model odmítl požadavek.",
        "unreadable config": "Nelze načíst config.json.",
        "unreadable reader preferences": "Nelze načíst preferences.json.",
        "unreadable private environment": "Nelze načíst soubor .env.",
        "Translation validation failed": "Odpověď překladače neprošla kontrolou.",
        "Review validation failed": "Oprava překladu neprošla kontrolou.",
        "Continued note without original": "Chybí začátek poznámky pod čarou.",
    }
    for marker, reason in reasons.items():
        if marker in detail:
            lines.append(reason)
            break
    if err.pages:
        lines.append("Strany PDF: " + ", ".join(map(str, err.pages[:10])))
    elif match := re.search(r"\bpage (\d{1,6})\b", detail):
        lines.append(f"Strana PDF: {match[1]}")
    elif re.fullmatch(r"p\d{4,6}", err.chunk):
        lines.append(f"Strana PDF: {int(err.chunk[1:]) + 1}")
    if match := re.fullmatch(r"(ch\d+-\d+|footnotes-\d+|whole)-[a-f0-9]{24}", err.chunk):
        lines.append(f"Část: {match[1]}")
    ids = re.findall(r"\b(?:ch\d+-[ph]\d+|fn-\d+|book-title)\b", detail)
    if ids:
        lines.append("Odstavce: " + ", ".join(ids[:5]))
    if match := re.search(r"\bHTTP (\d{3})\b", detail):
        lines.append(f"HTTP {match[1]}")
    cause = err.__cause__ or original or err
    if number := getattr(cause, "winerror", None):
        lines.append(f"WinError {number}")
    elif isinstance(cause, OSError) and cause.errno:
        lines.append(f"OS error {cause.errno}")
    frames = [f"{frame.f_globals['__name__']}.{frame.f_code.co_name}:{line}"
              for frame, line in traceback.walk_tb(cause.__traceback__)
              if frame.f_globals.get("__name__", "").startswith("booktr.")]
    if frames:
        lines.append(type(cause).__name__ + " · " + " → ".join(frames[-3:]))
    return "\n".join(lines)
