"""Optional self-contained Windows OCR reader. Downloads occur only at build time."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile

WHEEL = ("https://files.pythonhosted.org/packages/29/85/"
         "a830f1af6c24f8bf11d6ef6c650a8b4bd4536af2a93f1f082489189dd1b7/")
DATA = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/"
FILES = {
    "ces.traineddata": "934bcaf97ef3348413263331131c9fa7f55f30db333c711929c124fb635f7e1b",
    "deu.traineddata": "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d",
    "eng.traineddata": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "fra.traineddata": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca",
    "ita.traineddata": "b8f89e1e785118dac4d51ae042c029a64edb5c3ee42ef73027a6d412748d8827",
    "lat.traineddata": "3859d8ba60404f4b79830622625bbc76fb4ee2808eac1ad360ffa77f0a533328",
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "pol.traineddata": "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2",
    "spa.traineddata": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
    "tesserocr-2.13.0-cp312-cp312-win_amd64.whl": "2659f0ebd5b203e976a738140e1f9ccb25bb22cb672aa6a6efb809ae348551fd"
}


def install(site: Path) -> None:
    data = site / "tessdata"
    data.mkdir(parents=True, exist_ok=True)
    for name, digest in FILES.items():
        wheel = name.endswith(".whl")
        with urllib.request.urlopen((WHEEL if wheel else DATA) + name, timeout=90) as response:
            payload = response.read()
        if hashlib.sha256(payload).hexdigest() != digest:
            raise ValueError(f"OCR dependency checksum mismatch: {name}")
        if wheel:
            # CPython 3.12 x64 wheel includes the DLLs and their license notices.
            with zipfile.ZipFile(io.BytesIO(payload)) as archive:
                archive.extractall(site)
        else:
            (data / name).write_bytes(payload)
