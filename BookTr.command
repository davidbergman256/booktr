#!/bin/sh
# Run from this checkout even after its parent folder has moved.
set -eu
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if [ -x .venv/bin/python ] && .venv/bin/python -c 'import customtkinter, openai, typst, pdfplumber, pypdfium2, dotenv, keyring' 2>/dev/null; then
    exec .venv/bin/python -m booktr "$@"
fi
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if command -v uv >/dev/null 2>&1; then
    exec uv run --python 3.12 -m booktr "$@"
fi
python3 -m venv .venv
.venv/bin/python -m pip install -e .
exec .venv/bin/python -m booktr "$@"
