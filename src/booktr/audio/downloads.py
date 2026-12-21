"""Short-lived, private-bucket downloads for the configured Windows edition."""
from datetime import timedelta
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from ..credentials import native_vault

PROJECT = "booktr-ocr-benchmark"
NUMBER = "686221392475"
BUCKET = "booktr-audio-" + NUMBER
SIGNER = "booktr-link-reader@" + PROJECT + ".iam.gserviceaccount.com"
LIFETIME = timedelta(days=7)
DOWNLOAD_TYPE = "application/octet-stream"


def _attachment(path):
    # Older mail viewers only understand the ASCII filename parameter.
    stem = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^a-zA-Z0-9 _.-]", "_", stem).strip(" .") or "Audiokniha"
    return (f'attachment; filename="{stem}{path.suffix}"; '
            + "filename*=UTF-8''" + quote(path.name, safe=""))


class DownloadError(Exception):
    """Only show stage-specific messages. Never log signed or session URLs."""


def _client():
    from google.cloud import storage
    from google.oauth2.credentials import Credentials

    data = json.loads(native_vault().get_password("BookTr / Document AI", "eu-ocr") or "{}")
    if data.get("processor", "").split("/")[:2] not in (["projects", NUMBER], ["projects", PROJECT]):
        raise ValueError("Unexpected project")
    credentials = Credentials.from_authorized_user_info(data).with_quota_project(PROJECT)
    return storage.Client(project=PROJECT, credentials=credentials)


def _identity():
    from google.oauth2.service_account import Credentials

    # IAM signBlob keys can rotate after 12h. This read-only account has a
    # stable key split to fit Windows Credential Manager's UTF-16 entry limit.
    vault = native_vault()
    pem = ''.join(vault.get_password(f'BookTr / Audio downloads {i}', SIGNER) or ''
                  for i in (1, 2))
    return Credentials.from_service_account_info({
        'private_key': pem, 'client_email': SIGNER,
        'token_uri': 'https://oauth2.googleapis.com/token',
    })


def _sign(blob, identity):
    return blob.generate_signed_url(version="v4", expiration=LIFETIME,
                                    method="GET", credentials=identity,
                                    response_type=DOWNLOAD_TYPE,
                                    response_disposition=blob.content_disposition)


def _verify(url, size):
    # Isolated request without the uploader's Google identity.
    with urlopen(Request(url, headers={"Range": "bytes=0-0"}), timeout=30) as response:
        if (response.status != 206 or
                response.headers.get_content_type() != DOWNLOAD_TYPE or
                response.headers.get_content_disposition() != "attachment" or
                not response.headers.get_filename() or
                response.headers.get("Content-Range") != f"bytes 0-0/{size}" or
                len(response.read(2)) != 1):
            raise DownloadError("Odkaz se nepodařilo ověřit. Zkuste to znovu.")


def share_recording(path: Path, progress):
    if path.is_symlink() or path.suffix.lower() not in {".m4b", ".wav"} or not path.is_file():
        raise DownloadError("Vyberte soubor M4B nebo WAV.")
    size = path.stat().st_size
    if not size:
        raise DownloadError("Soubor je prázdný.")
    try:
        identity = _identity()
    except Exception:
        raise DownloadError("V tomto počítači chybí klíč pro vytvoření odkazu.") from None
    try:
        client = _client()
    except Exception:
        raise DownloadError("Nelze načíst přihlášení ke službě Google Cloud.") from None
    stage = "Nahrávání se nezdařilo. Zkontrolujte připojení a zkuste to znovu."
    try:
        blob = client.bucket(BUCKET).blob("audio/" + uuid4().hex + path.suffix.lower(),
                                          chunk_size=8 * 1024 * 1024)
        blob.cache_control = "private, no-store"
        blob.content_disposition = _attachment(path)
        with path.open("rb") as stream:
            class Reader:
                def read(self, count=-1):
                    block = stream.read(count)
                    progress(stream.tell(), size)
                    return block

                def __getattr__(self, name):
                    return getattr(stream, name)

            blob.upload_from_file(Reader(), size=size, content_type=DOWNLOAD_TYPE,
                                  if_generation_match=0, checksum="crc32c", timeout=120)
        stage = "Soubor je nahraný, ale Google nepovolil vytvoření odkazu."
        url = _sign(blob, identity)
        stage = "Odkaz se nepodařilo ověřit. Zkontrolujte připojení a zkuste to znovu."
        _verify(url, size)
        return url
    except Exception:
        raise DownloadError(stage) from None
    finally:
        client.close()
