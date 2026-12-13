"""Fail closed on private files or provider tokens before distributing BookTr.

By default check exactly the files tracked by Git. Explicit paths can also be
unpacked application folders, voice pages or ZIP archives. Report paths only.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

SENSITIVE = {".env", ".ds_store", "preferences.json", "config.json", "credentials.json",
             "application_default_credentials.json", "booktr.log", "audio-usage.json",
             "progress.json", "book.json", "final.json", "publication.json"}
TOKENS = re.compile(
    rb"(?<![a-zA-Z0-9])(?:sk-(?:(?:proj|svcacct|admin)-)?[A-Za-z0-9_-]{32,}"
    rb"|sk_[0-9a-fA-F]{32,}|AIza[A-Za-z0-9_-]{35}|gh[pousr]_[A-Za-z0-9]{36,}"
    rb"|github_pat_[A-Za-z0-9_]{70,}|-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"
    rb"(?:\s|\\[nr])+[A-Za-z0-9+/]{24,})"
)


def check(name: str, data: bytes):
    path = Path(name)
    leaf = path.name.casefold()
    if (leaf in SENSITIVE or leaf.startswith(".env.") or leaf.endswith((".key", ".p12", ".pfx"))
            or leaf.endswith(".json") and ("credential" in leaf or "service-account" in leaf)
            or path.is_absolute() or ".." in path.parts):
        raise ValueError(f"Unexpected private file or unsafe path: {name}")
    if TOKENS.search(data):
        raise ValueError(f"Possible credential found in {name}. Value suppressed.")
    if leaf == "config.example.json":
        example = json.loads(data)
        if any(v for k, v in example.items() if k.endswith("_api_key") or k in (
                "google_credentials_file", "google_cloud_project", "helper_phone")):
            raise ValueError("Only empty credentials are allowed in the example.")


def inspect(path: Path):
    if path.is_dir():
        for item in path.rglob("*"):
            if item.is_file() and not item.is_symlink():
                check(item.relative_to(path).as_posix(), item.read_bytes())
    elif path.suffix.lower() == ".zip":
        with ZipFile(path) as z:
            for item in z.infolist():
                check(item.filename, z.read(item))
    else:
        check(path.name, path.read_bytes())


def main(paths):
    if paths:
        for path in paths:
            inspect(Path(path))
    else:
        tracked = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
        for name in filter(None, tracked):
            path = Path(name)
            if path.is_symlink():
                raise ValueError(f"Unexpected link in source: {name}")
            check(name, path.read_bytes())
    print("Checked public files for private configuration and credential patterns.")


if __name__ == "__main__":
    main(sys.argv[1:])
