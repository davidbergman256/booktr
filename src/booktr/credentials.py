"""Desktop-only credentials. The CLI and provisioning tools keep their private profiles."""
from __future__ import annotations

from dataclasses import replace
import sys

import httpx

OPENAI = "openai_api_key"
GOOGLE = "google_api_key"
ELEVEN = "elevenlabs_api_key"
NAMES = {OPENAI: "OpenAI", GOOGLE: "Google Cloud", ELEVEN: "ElevenLabs"}
KEY_PAGES = {
    OPENAI: "https://platform.openai.com/api-keys",
    GOOGLE: "https://console.cloud.google.com/apis/credentials",
    ELEVEN: "https://elevenlabs.io/app/developers/api-keys",
}
GOOGLE_ENABLE = "https://console.cloud.google.com/apis/library/texttospeech.googleapis.com"


def speech_field(mode):
    return GOOGLE if mode in ("normal", "charon") else ELEVEN


def native_vault():
    """Select only a native vault. Never load a third-party file backend."""
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        vault = WinVaultKeyring()
        vault.persist = "local machine"
        return vault
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        return Keyring()
    return None


def valid_key(field, key):
    # Block common paste mistakes before a secret can go to another provider.
    if (field not in NAMES or not isinstance(key, str) or not key or len(key) > 1200
            or "VLOZTE" in key or "=" in key.rstrip("=")
            or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key)
            or any(c in key for c in '"\'<>')):
        return False
    for prefix, expected in (("sk-", OPENAI), ("sk_", ELEVEN), ("AIza", GOOGLE)):
        if key.startswith(prefix):
            return expected == field
    return True


class VaultError(Exception):
    """No provider response, file contents or backend exception belongs in a dialog."""


class ReaderKeys:
    """Only explicit user actions write or forget entries in the OS vault."""

    def __init__(self):
        self.session = {}
        self.saved = {}
        self.locked = set()
        try:
            self.vault = native_vault()
        except Exception:
            self.vault = None
        if self.vault is not None:
            for field in NAMES:
                try:
                    value = self.vault.get_password(*self._address(field))
                    if value and valid_key(field, value):
                        self.saved[field] = value
                    elif value:
                        self.locked.add(field)
                except Exception:
                    self.locked.add(field)

    @staticmethod
    def _address(field):
        return "BookTr / " + NAMES[field], field

    def put(self, field, key, *, remember):
        if not valid_key(field, key):
            raise ValueError("Invalid provider key")
        if not remember:
            self.session[field] = key
            return
        try:
            self.vault.set_password(*self._address(field), key)
        except Exception:
            raise VaultError("Cannot save credential") from None
        self.saved[field] = key
        self.session.pop(field, None)
        self.locked.discard(field)

    def forget(self, field):
        if field in self.saved:
            try:
                self.vault.delete_password(*self._address(field))
            except Exception:
                raise VaultError("Cannot remove credential") from None
            del self.saved[field]
        self.session.pop(field, None)

    def apply(self, config):
        # Keep the original, file-based profile intact, including after removal.
        return replace(config, **{**self.saved, **self.session})

    def status(self, field, config):
        if field in self.session:
            return "Používá se do zavření programu."
        if field in self.saved:
            return "Klíč je uložený v tomto počítači."
        if field in self.locked:
            return "Úložiště klíčů se nepodařilo otevřít."
        if valid_key(field, getattr(config, field)):
            return "Klíč se načetl ze soukromé konfigurace."
        if field == GOOGLE and config.google_credentials_file:
            return "Je nastavený účet služby Google Cloud."
        return "Klíč zatím není zadaný."


def check_connection(field, key, config, *, transport=None):
    """Check metadata only. Never send document data, synthesize, or follow redirects."""
    if not valid_key(field, key):
        return False, "Vložte samotný klíč pro vybranou službu."
    from .audio.providers import CHARON_VOICE, FLASH_MODEL, GEORGE_VOICE

    def get(url, headers):
        response = client.get(url, headers=headers)
        response.raise_for_status()
        return response.json()

    try:
        with httpx.Client(transport=transport, timeout=10, follow_redirects=False) as client:
            if field == OPENAI:
                data = get("https://api.openai.com/v1/models", {"Authorization": "Bearer " + key})
                names = {m["id"] for m in data["data"]}
                if not {config.model_vision, config.model_draft, config.model_review} <= names:
                    return False, "Připojeno. Ověřte v projektu přístup k vybraným modelům překladu."
            elif field == GOOGLE:
                voice = CHARON_VOICE if config.voice_mode == "charon" else config.google_voice
                data = get("https://texttospeech.googleapis.com/v1/voices?languageCode=cs-CZ",
                           {"x-goog-api-key": key})
                if not any(v["name"] == voice for v in data["voices"]):
                    return False, "Připojeno. Vybraný český hlas není dostupný."
            else:
                headers = {"xi-api-key": key}
                model = config.elevenlabs_model if config.voice_mode == "advanced" else FLASH_MODEL
                models = get("https://api.elevenlabs.io/v1/models", headers)
                if not any(m.get("model_id") == model and m.get("can_do_text_to_speech") for m in models):
                    return False, "Připojeno. Vybraný model hlasu není dostupný."
                from urllib.parse import quote
                voice = config.elevenlabs_voice_id or GEORGE_VOICE
                data = get("https://api.elevenlabs.io/v1/voices/" + quote(voice, safe=""), headers)
                if data.get("voice_id") != voice:
                    return False, "Připojeno. Vybraný hlas není dostupný."
                from .audio.balance import read_balance
                return True, "Hlas je dostupný. " + read_balance(client, key).description()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 429:
            return False, "Služba teď omezuje požadavky. Zkuste to později."
        if exc.response.status_code in (400, 401, 403):
            return False, "Ověřte klíč a oprávnění ke čtení seznamu modelů nebo hlasů."
        return False, "Služba neověřila přístup. Zkontrolujte nastavení účtu."
    except Exception:
        return False, "Připojení se nepodařilo ověřit. Zkuste to později."
    return True, "Přístup k seznamu modelů nebo hlasů funguje. Kredit se nekontroloval."
