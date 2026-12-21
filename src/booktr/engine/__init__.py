"""Resumable document pipeline with bounded concurrency and measured stages."""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path

from ..errors import BookTrError, categorize
from ..api import MAX_PARALLEL
from .checkpoints import fingerprint, model_settings

log = logging.getLogger("booktr.engine")
MAX_WORKERS = 12
STAGES: list[tuple[str, str | None]] = [
    ("ingest", "pages.json"),
    ("segment", "book.json"),
    ("stylesheet", "synopses.json"),
    ("translate", "patches.json"),
    ("merge", "final.json"),
    ("typeset", None),
]


class JobContext:
    """Shared checkpointing, cancellation and usage for translation and narration imports."""

    def __init__(self, job, api, config, progress_cb=None, pause_event: threading.Event | None = None,
                 cancel_event: threading.Event | None = None):
        self.job = job
        self.api = api
        self.config = config
        self._progress_cb = progress_cb or (lambda stage, cur, tot: None)
        self.pause_event = pause_event if pause_event is not None else threading.Event()
        if pause_event is None:
            self.pause_event.set()
        self.cancel_event = cancel_event if cancel_event is not None else threading.Event()

    def report(self, stage: str, cur: int, tot: int) -> None:
        self.job.set_progress(stage=stage, cur=cur, tot=tot, status="running")
        self._progress_cb(stage, cur, tot)

    def checkpoint_wait(self) -> None:
        while True:
            if self.cancel_event.is_set():
                raise BookTrError("cancelled", "Book processing cancelled")
            if self.pause_event.wait(timeout=0.2):
                return

    def run_chunks(self, stage: str, items: list[tuple[str, object]], work, max_workers: int | None = None,
                   validate=None, normalize=None, progress_stage=None) -> dict:
        """Concurrent API-only work, ordered results and durable per-item commits.

        PDF page parsing/rendering stays outside this pool; PDFium is not thread
        safe. An item may itself draft then review, sharing this concurrency cap.
        """
        results: dict[str, object] = {}
        self.checkpoint_wait()
        todo: list[tuple[str, object]] = []
        for key, item in items:
            if self.job.has_chunk(stage, key):
                try:
                    cached = self.job.load_chunk(stage, key)
                    original = cached
                    if normalize:
                        cached = normalize(item, cached)
                    if validate:
                        validate(item, cached)
                    if cached != original:
                        self.job.save_chunk(stage, key, cached)
                    results[key] = cached
                    continue
                except (OSError, ValueError, TypeError, KeyError):
                    log.warning("ignoring unreadable checkpoint %s/%s", stage, key)
            todo.append((key, item))
        total = len(items)
        done = len(results)
        # Multiple passes can share a cache without resetting the same progress label.
        progress_stage = progress_stage or stage
        self.report(progress_stage, done, total)
        workers = max_workers if max_workers is not None else getattr(self.config, "translation_workers", MAX_WORKERS)
        if workers == "auto":
            # The live client gates actual requests and can raise concurrency
            # after learning the account limits from the first successful call.
            workers = MAX_PARALLEL if hasattr(self.api, "capacity") else MAX_WORKERS
        workers = max(1, min(MAX_PARALLEL, int(workers)))
        if stage == "ingest":
            workers = min(16, workers)  # bound memory for decoded scan images

        def one(key: str, item: object):
            self.checkpoint_wait()
            try:
                data = work(item)
                if validate:
                    validate(item, data)
                self.job.save_chunk(stage, key, data)
            except BookTrError as exc:
                exc.stage = progress_stage
                exc.chunk = key
                raise
            return key, data

        if todo:
            pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"booktr-{stage}")
            futures = [pool.submit(one, key, item) for key, item in todo]
            try:
                for future in as_completed(futures):
                    key, data = future.result()
                    results[key] = data
                    done += 1
                    self.report(progress_stage, done, total)
            finally:
                for future in futures:
                    future.cancel()
                # Running requests finish and checkpoint; queued requests are not
                # started after a failure. Resuming keeps every completed result.
                pool.shutdown(wait=True, cancel_futures=True)
                # A failure can arrive before other paid requests finish saving.
                saved = total - len(todo) + sum(not f.cancelled() and f.exception() is None for f in futures)
                if saved > done:
                    self.report(progress_stage, saved, total)
        return {key: results[key] for key, _ in items}

    def save_usage(self, started):
        if usage := getattr(self.api, "usage", None):
            try:
                report = {**usage.report(), "elapsed_seconds": round(time.monotonic() - started, 3)}
                if report["by_stage"]:
                    self.job.write_json(f"usage-{time.time_ns()}.json", report)
                self.job.write_json("usage.json", report)
            except OSError:
                log.warning("Could not save usage totals")


class Engine(JobContext):
    def _prepare_extraction(self, ingest, segment) -> None:
        from .document import SCHEMA_VERSION

        with self.job.source_pdf.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        signature = fingerprint(digest, SCHEMA_VERSION, ingest.EXTRACTION_VERSION, ingest.OCR_SYSTEM,
                                ingest.SCAN_CHECK, ingest.scans.SURVEY, ingest.scans.LAYOUT,
                                segment.LANG_SYSTEM, model_settings(self.config, self.config.model_vision))
        if ingest.ocr_first.ENABLED:
            signature = fingerprint(signature, "ocr-first-v2-coverage", ingest.ocr_first.ALIGN, ingest.ocr_first.INSPECT)
            from . import document_ai, line_layout
            if document_ai.ENABLED:
                signature = fingerprint(signature, "document-ai-v1", document_ai.VERSION, line_layout.PROMPT, line_layout.VERIFY)
                if document_ai.STRUCTURE:
                    from . import structure, evidence_review
                    signature = fingerprint(signature, "v5.1", structure.OUTLINE, evidence_review.CHECK)
        artifacts = ["pages.json", "book.json", "layout.json", "extraction-report.json"]
        job = self.job
        # A published pre-upgrade book can still be resized offline. Only adopt
        # a verified manuscript once, never a title-only or unrelated job.
        self._legacy_reprint = False
        try:
            recorded = job.read_json("fingerprints.json")
            if ("scan_reader" not in recorded and recorded.get("translation")
                    and any(recorded.get(k) for k in ("structured_reader", "reader", "extraction"))):
                book = job.read_json("book.json")
                published = job.read_json("publication.json").get("manuscript_sha256")
                final = job.read_json("final.json")
                with job.source_pdf.open("rb") as stream:
                    original = hashlib.file_digest(stream, "sha1").hexdigest() == job.dir.name
                if (original and segment.has_body(book) and ingest.artifacts_valid(job)
                        and self._reviewed_maps_valid(book)
                        and final == {**job.read_json("draft.json"), **job.read_json("patches.json")}):
                    if published != fingerprint(book, final):
                        from .publication import audit
                        audit(job.dir / "book.pdf", book, final)
                    self._legacy_reprint = True
                    job.ensure_fingerprint("scan_reader", signature, [], [])
        except (OSError, ValueError, TypeError, KeyError, AttributeError, BookTrError):
            pass
        # Translation checkpoints are independently bound to the whole book.
        job.ensure_fingerprint("scan_reader", signature, artifacts, ["ingest"])
        if (self.job.exists("pages.json") or self.job.exists("book.json")) and not ingest.artifacts_valid(self.job):
            log.warning("Rebuilding damaged extraction from individually validated pages")
            # The PDF, OCR contract and settings still match. ingest.run checks
            # each page and its artwork before reuse. Keep reviewed corrections
            # until _prepare_translation compares the complete rebuilt book.
            # Remove book.json first so a restart cannot trust an old index.
            for name in ("book.json", "layout.json", "extraction-report.json", "pages.json"):
                (self.job.dir / name).unlink(missing_ok=True)

    def _reviewed_maps_valid(self, book):
        from .validation import source_entries, validate_publication, validate_text_map

        try:
            source = source_entries(book)
            draft = validate_text_map(source, self.job.read_json("draft.json"))
            patches = validate_text_map(source, self.job.read_json("patches.json"), partial=True)
            validate_publication(book, {**draft, **patches}, self.job)
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _prepare_translation(self, stylesheet, translate, review) -> None:
        from ..config import Config
        from .validation import CONTRACT_VERSION

        cfg, job = self.config, self.job
        book = job.read_json("book.json")

        def signature_for(cfg):
            return fingerprint(
                book, CONTRACT_VERSION, stylesheet.WHOLE_BOOK_STYLE, stylesheet.PASSAGE_WORDS,
                stylesheet.READ, stylesheet.DIRECT, stylesheet.COMBINE, translate.CONTEXT_WORDS,
                translate.SYSTEM_TMPL, review.SYSTEM_TMPL, review.HEADINGS_SYSTEM,
                model_settings(cfg, cfg.model_draft), model_settings(cfg, cfg.model_review, review=True),
                cfg.chunk_words,
            )

        signature = signature_for(cfg)
        # Keep paid reviews from earlier defaults, unless the user pinned a model.
        if not cfg.pin_models and cfg.model_draft == Config.model_draft and cfg.model_review == Config.model_review:
            try:
                last = job.read_json("fingerprints.json").get("translation")
            except (OSError, ValueError, AttributeError):
                last = None
            if self._legacy_reprint:
                job.ensure_fingerprint("translation", signature, [], [])
            elif last and last != signature:
                for model in ("gpt-6.1-sol", "gpt-6.1-terra"):
                    prior = replace(cfg, model_review=model, reasoning_effort="low")
                    if last == signature_for(prior):
                        self.config = prior
                        return
        self.job.ensure_fingerprint(
            "translation", signature,
            ["profiles.json", "stylesheet.md", "chapter-guides.json", "synopses.json", "draft.json", "patches.json", "final.json", "quality.json", "warnings.json"],
            [],  # Per-item keys include their complete input, prompt and model;
                 # retaining them preserves independent paid work across changes.
        )

    def run(self) -> Path:
        from . import ingest, merge, pipeline, review, segment, stylesheet, translate, typeset

        modules = {"ingest": ingest, "segment": segment, "stylesheet": stylesheet,
                   "translate": pipeline, "merge": merge, "typeset": typeset}
        started = time.monotonic()
        if hasattr(self.api, "start_job"):
            self.api.start_job()
        stage = "ingest"
        try:
            self.job.set_progress(status="running")
            self._prepare_extraction(ingest, segment)
            output: Path | None = None
            timings = {}
            for stage, artifact in STAGES:
                self.checkpoint_wait()
                if stage == "stylesheet":
                    self._prepare_translation(stylesheet, translate, review)
                # Both output maps are needed to resume the overlapped stage.
                complete = artifact and self.job.exists(artifact)
                if stage == "ingest" and complete:
                    ingest.write_report(self.job, self.job.read_json("pages.json"))
                if stage == "segment" and complete:
                    # A truncated index is recoverable from the extracted pages.
                    # Keep downstream work until its content fingerprint is checked.
                    from .validation import source_entries
                    try:
                        book = self.job.read_json("book.json")
                        complete = segment.has_body(book) and bool(book["source_lang"])
                        source_entries(book)
                    except (OSError, ValueError, KeyError, TypeError, AttributeError):
                        complete = False
                    if complete:
                        segment.recover_czech_source(self, book)
                if stage == "translate":
                    complete = complete and self.job.exists("draft.json") and self._reviewed_maps_valid(
                        self.job.read_json("book.json"))
                if stage == "stylesheet":
                    complete = complete and self.job.exists("stylesheet.md")
                if stage == "merge" and complete:
                    try:
                        complete = self.job.read_json("final.json") == {
                            **self.job.read_json("draft.json"), **self.job.read_json("patches.json")}
                    except (ValueError, TypeError, OSError):
                        complete = False
                if complete:
                    log.info("stage %s resumed from validated fingerprint", stage)
                    self.report(stage, 1, 1)
                    continue
                start = time.monotonic()
                log.info("stage %s start", stage)
                result = modules[stage].run(self)
                timings[stage] = round(time.monotonic() - start, 3)
                if stage == "typeset":
                    output = result
                log.info("stage %s done in %.2fs", stage, timings[stage])
                self.job.write_json("timings.json", timings)
            if output is None:
                raise BookTrError("unknown", "Typesetting produced no output")
            self.job.set_progress(status="done", output=str(output))
            return output
        except Exception as exc:
            error = categorize(exc)
            error.stage = error.stage or stage
            if error is exc:
                raise
            raise error from exc
        finally:
            self.save_usage(started)
