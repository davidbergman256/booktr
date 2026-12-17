"""Offline BookTr harness: run one PDF through the real Engine with a mock OpenAI API.

Usage:
  harness/run.sh SNAPSHOT_DIR PDF OUT_DIR [--mock normal|pseudo|empty|echo|http400|garbage]
                [--ocr-truth truth.json] [--font-size N] [--timeout SECONDS]
run.sh puts SNAPSHOT_DIR/src and SNAPSHOT_DIR/tests first on PYTHONPATH.
Prints one JSON report on stdout (last line). Never uses the network.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path


def pdf_summary(path: Path, max_chars: int = 4000) -> dict:
    info: dict = {"path": str(path)}
    try:
        import pdfplumber
        with pdfplumber.open(str(path)) as pdf:
            pages = []
            for i, page in enumerate(pdf.pages):
                try:
                    text = page.extract_text() or ""
                except Exception as exc:  # noqa: BLE001
                    text = f"<extract error {exc!r}>"
                pages.append({
                    "index": i,
                    "size": [round(float(page.width), 1), round(float(page.height), 1)],
                    "images": len(page.images),
                    "chars": len(text),
                    "text": text[:max_chars],
                })
            info["page_count"] = len(pages)
            info["pages"] = pages
    except Exception as exc:  # noqa: BLE001
        info["error"] = repr(exc)
    return info


def build_api(mode: str, truth: list[str] | None):
    from mock_api import MockApi

    class HarnessApi(MockApi):
        def __init__(self):
            super().__init__()
            self._ocr_n = 0
            self._lock = threading.Lock()

        def translate(self, text):
            if mode == "empty":
                return ""
            if mode == "echo":
                return text
            if mode == "garbage":
                return "�" * 3
            if mode == "pseudo":
                # Mark every word as "translated" (RTL/CJK left alone) so BookTr's
                # copied-English detector accepts digital English prose.
                import re
                return "CZ: " + re.sub(r"\b([A-Za-z]{2,})\b", r"\1š", text)
            return f"CZ: {text}"

        def complete(self, model, system, user, images=None, json_mode=False, *, reasoning_effort=None):
            tag = system.split("]", 1)[0].lstrip("[")
            if mode == "http400":
                import httpx
                import openai
                req = httpx.Request("POST", "https://api.openai.com/v1/responses")
                resp = httpx.Response(400, request=req, json={"error": {"message": "Invalid request", "code": "invalid_value"}},
                                      headers={"x-request-id": "req_mock400"})
                self.calls.append(tag)
                raise openai.BadRequestError("Error code: 400 - Invalid request", response=resp,
                                             body={"error": {"message": "Invalid request", "code": "invalid_value"}})
            if tag == "OCR":
                with self._lock:
                    self._ocr_n += 1
                    n = self._ocr_n
                self.calls.append(tag)
                if truth:
                    # OCR runs concurrently, so page order is not guaranteed: round-robin.
                    return truth[(n - 1) % len(truth)]
                return f"Scanned paragraph number {n} recovered by OCR.\n\nSecond scanned paragraph {n}."
            return super().complete(model, system, user, images, json_mode, reasoning_effort=reasoning_effort)

    return HarnessApi()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mock", default="normal",
                    choices=["normal", "pseudo", "empty", "echo", "http400", "garbage"])
    ap.add_argument("--ocr-truth", help="JSON list of per-page OCR strings to return (round-robin)")
    ap.add_argument("--font-size", type=int, default=14)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--keep-name", action="store_true", help="do not copy the PDF; use it in place")
    args = ap.parse_args()

    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"pdf": str(Path(args.pdf).resolve()), "mock": args.mock, "success": False}

    def on_timeout(signum, frame):
        raise TimeoutError(f"harness timeout after {args.timeout}s")

    signal.signal(signal.SIGALRM, on_timeout)
    signal.alarm(args.timeout)
    started = time.monotonic()
    api = None
    job = None
    try:
        import booktr
        import booktr.engine
        report["booktr_module"] = booktr.engine.__file__
        from booktr.config import Config
        from booktr.engine import Engine
        from booktr.state import Job

        src = Path(args.pdf)
        report["source"] = pdf_summary(src)
        truth = json.loads(Path(args.ocr_truth).read_text("utf-8")) if args.ocr_truth else None
        cfg = Config(openai_api_key="mock", helper_name="Test", output_dir=str(out / "output"),
                     font_size=args.font_size)
        (out / "output").mkdir(exist_ok=True)
        job = Job.from_pdf(src, base_dir=out / "jobs")
        report["job_dir"] = str(job.dir)
        api = build_api(args.mock, truth)
        stages = []
        engine = Engine(job, api, cfg, progress_cb=lambda st, c, t: stages.append([st, c, t]))
        result = engine.run()
        report["success"] = True
        report["output_pdf"] = str(result)
        report["output"] = pdf_summary(Path(result))
        report["last_progress"] = stages[-5:]
    except BaseException as exc:  # noqa: BLE001
        report["exception"] = {
            "type": type(exc).__name__,
            "code": getattr(exc, "code", None),
            "detail": getattr(exc, "detail", None),
            "message": str(exc)[:2000],
            "traceback_tail": traceback.format_exc()[-6000:],
        }
    finally:
        signal.alarm(0)
    report["elapsed_s"] = round(time.monotonic() - started, 2)
    if api is not None:
        from collections import Counter
        report["api_calls"] = dict(Counter(api.calls))
    if job is not None:
        report["job_status"] = job.progress()
        for name in ("extraction-report.json", "book.json", "final.json"):
            p = job.dir / name
            if p.is_file():
                try:
                    data = json.loads(p.read_text("utf-8"))
                except Exception:  # noqa: BLE001
                    continue
                if name == "book.json":
                    report["book"] = {
                        "title": data.get("title"),
                        "source_lang": data.get("source_lang"),
                        "cover": bool(data.get("cover")),
                        "chapters": len(data.get("chapters", [])),
                        "paragraphs": sum(len(c.get("paragraphs", [])) for c in data.get("chapters", [])),
                        "images": len(data.get("images", []) or []),
                        "first_paragraphs": [p.get("text", "")[:300] for c in data.get("chapters", [])[:2]
                                             for p in c.get("paragraphs", [])[:4]],
                    }
                elif name == "final.json":
                    report["final_entries"] = len(data)
                else:
                    report["extraction_report"] = data
    text = json.dumps(report, ensure_ascii=False, default=str)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # lone surrogates (e.g. undecodable file names): \u-escape them
        text = json.dumps(report, ensure_ascii=True, default=str)
    (out / "report.json").write_text(text, "utf-8")
    print(text)
    return 0 if report["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
