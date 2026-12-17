"""Run the stock harness with a pseudo-Czech mock that leaves [[FN:id]] note tokens intact.

The stock --mock pseudo appends "š" to every Latin word, including the "FN"/"fn"
inside [[FN:fn-p0001-001]], so BookTr (rightly) rejects every footnoted digital
English book with "footnote markers changed". Usage (app venv, like run.sh):
  PYTHONPATH=SNAP/src:SNAP/tests appvenv/bin/python local_run.py PDF --out DIR --mock pseudo
"""
import re
import sys

sys.path.insert(0, "/home/user/harden/harness")
import run_pdf  # noqa: E402

_orig = run_pdf.build_api
TOKEN = re.compile(r"(\[\[FN:[\w.-]+\]\])")


def build_api(mode, truth):
    api = _orig(mode, truth)
    if mode == "pseudo":
        def translate(text):
            parts = TOKEN.split(text)
            return "CZ: " + "".join(p if TOKEN.fullmatch(p) else re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", p)
                                    for p in parts)
        api.translate = translate
    return api


run_pdf.build_api = build_api
if __name__ == "__main__":
    sys.exit(run_pdf.main())
