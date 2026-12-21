"""Authorize a local Windows user. No credentials in the portable folder."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
import httpx

from booktr.credentials import native_vault


def main():
    cli = (sys.argv[1] if len(sys.argv) > 1 else shutil.which("gcloud.cmd"))
    if not cli:
        raise SystemExit("Install Google Cloud CLI, then run this tool again.")
    project = "booktr-ocr-benchmark"
    vault = native_vault()
    print("Sign in to Google for BookTr. This saves the login in Windows Credential Manager.")
    print("The Document AI edition sends scanned sheets to the EU OCR processor.")
    with tempfile.TemporaryDirectory(prefix="booktr-adc-") as directory:
        env = dict(os.environ, CLOUDSDK_CONFIG=directory,
                   CLOUDSDK_CORE_DISABLE_USAGE_REPORTING="true")
        subprocess.run([cli, "auth", "application-default", "login",
                        "--disable-quota-project", "--scopes=https://www.googleapis.com/auth/cloud-platform"],
                       env=env, check=True)
        info = json.loads((Path(directory) / "application_default_credentials.json").read_bytes())
        cred = Credentials.from_authorized_user_info(info)
        cred.refresh(Request())
        result = httpx.get(f"https://eu-documentai.googleapis.com/v1/projects/{project}/locations/eu/processors",
                           headers={"Authorization": "Bearer " + cred.token, "x-goog-user-project": project},
                           timeout=40)
        result.raise_for_status()
        processor = next(p for p in result.json()["processors"] if p["type"] == "OCR_PROCESSOR"
                         and p["state"] == "ENABLED" and p["displayName"] == "booktr-ocr-benchmark")
        info["processor"] = processor["name"]
        vault.set_password("BookTr / Document AI", "eu-ocr", json.dumps(info))
        print("Google Document AI connected.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Sign-in failed:", type(exc).__name__)
        sys.exit(1)
