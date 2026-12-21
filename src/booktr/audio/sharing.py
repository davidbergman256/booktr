"""Local audiobook exports. Only the user sends the email."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode, quote

MAIL_LIMIT = 25_000_000


def compose_link(path, url):
    body = ("Stáhnout audioknihu (odkaz platí 7 dní od vytvoření):\r\n\r\n"
            + url + "\r\n\r\nSoubor může stáhnout každý, kdo má tento odkaz.")
    query = urlencode({"subject": "Audiokniha – " + path.stem[:90], "body": body}, quote_via=quote)
    address = "mailto:?" + query
    if sys.platform == "win32":
        os.startfile(address)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", address])


def save_copy(source: Path, destination: Path):
    if destination.exists() and destination.samefile(source):
        return
    # Leave existing files intact if a USB drive runs out of space.
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as tmp:
        staging = Path(tmp.name)
    try:
        shutil.copyfile(source, staging)
        os.replace(staging, destination)
    finally:
        staging.unlink(missing_ok=True)


def outlook_path():
    import winreg

    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\OUTLOOK.EXE"
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | view) as app:
                exe = Path(winreg.QueryValueEx(app, "")[0].strip('"'))
                if exe.is_absolute() and exe.is_file():
                    return str(exe)
        except OSError:
            continue
    raise FileNotFoundError("Outlook")


def compose_audio(path: Path):
    path = path.resolve(strict=True)
    if path.suffix.lower() not in {'.m4b', '.wav'} or not path.is_file():
        raise ValueError("Invalid recording")
    if path.stat().st_size > MAIL_LIMIT:
        raise ValueError("Attachment exceeds 25 MB")
    if sys.platform == 'win32':
        subprocess.Popen([outlook_path(), '/a', str(path)])
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', '-a', 'Mail', str(path)])
    else:
        subprocess.Popen(['xdg-email', '--attach', str(path)])
