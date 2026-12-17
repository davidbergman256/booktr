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
from .pdfguard import install as _guard_pdfminer

# Before any reader opens a source PDF: cyclic trailers must not hang pdfminer.
_guard_pdfminer()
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


class Engine:
    def __init__(self, job, api, config, progress_cb=None, pause_event: threading.Event | None = None,
                 cancel_event: threading.Event | None = None):
        self.job = job
        self.api = api
        self.config = config
        self._migrated_cover = False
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
                   validate=None, normalize=None) -> dict:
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
        self.report(stage, done, total)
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
            data = work(item)
            if validate:
                validate(item, data)
            self.job.save_chunk(stage, key, data)
            return key, data

        if todo:
            pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix=f"booktr-{stage}")
            futures = [pool.submit(one, key, item) for key, item in todo]
            try:
                for future in as_completed(futures):
                    key, data = future.result()
                    results[key] = data
                    done += 1
                    self.report(stage, done, total)
            finally:
                for future in futures:
                    future.cancel()
                # Running requests finish and checkpoint; queued requests are not
                # started after a failure. Resuming keeps every completed result.
                pool.shutdown(wait=True, cancel_futures=True)
        return {key: results[key] for key, _ in items}

    def _prepare_extraction(self, ingest, segment) -> None:
        from .document import SCHEMA_VERSION

        with self.job.source_pdf.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        def extraction_signature(version):
            return fingerprint(digest, SCHEMA_VERSION, version, ingest.OCR_SYSTEM,
                               ingest.ANCHOR_SYSTEM, segment.LANG_SYSTEM,
                               model_settings(self.config, self.config.model_draft))

        signature = extraction_signature(ingest.EXTRACTION_VERSION)
        artifacts = ["pages.json", "book.json", "layout.json", "extraction-report.json", "profiles.json",
                     "stylesheet.md", "chapter-guides.json", "synopses.json", "draft.json", "patches.json", "final.json",
                     "warnings.json"]
        # Source profiles and translations hash their complete inputs and are
        # validated on every load. Extraction changes may leave native prose
        # identical; retain that paid work while rebuilding document artifacts.
        # OCR keys are page indexes, so their extraction/model epoch must reset.
        chunk_stages = ["ingest"]
        # Version 10 changed native image extraction. An all-scan v9 book
        # has no native illustrations to rebuild. Require the identical PDF,
        # OCR contract, model and rendered inputs before keeping the OCR.
        # Version 11 only reroutes tiled/stripped raster pages that v9 did not
        # OCR; an all-scan v9 book lacks them, so it is safe too.
        # Version 12 reads FreeText/form-field text as page content; the
        # old scan is only kept for pages without such annotations.
        # Version 13 only stops reading native text that viewers never show.
        # Version 14 OCRs pages whose only text is a misaligned invisible
        # layer; old all-scan books have no text layer, so v9-v13 ones keep
        # their OCR.
        # Version 15 OCRs every image page of a text-free PDF; an all-scan
        # book already did.
        # Version 16 only changes native two-up landscape sheets.
        # Version 17 only reorders native two-column text, which a scanned
        # book lacks.
        # Version 18 rejoins U+2010/soft-hyphen wraps, expands ligatures and
        # drops raised folios in native text; OCR'd scan pages are unchanged.
        # Version 19 only changes pages with a native text layer (Type3
        # sizes, undecodable glyphs), which an all-scan book has none of.
        # Version 20 reads native Hebrew/Arabic lines in reading order; a
        # scan has no native text lines.
        # Version 21 only reads /ActualText of native glyph clusters; old
        # all-scan books have no native text, so v9-v20 ones keep their OCR.
        # Version 22 only changes how vertical native CJK text is read.
        # Version 23 only repairs native glyph text (symbol fonts, controls).
        # Version 24 only changes native body-size/heading estimates and
        # annotation reading; an all-scan book has neither.
        # Version 25 only changes native note rules, labels and endnote links.
        # Version 26 only reclassifies pictures on pages with a native text
        # layer (backgrounds, captioned plates); old scans had no text layer.
        # Version 27 only changes which reader pairs native text with PDFium's
        # pages in a damaged PDF; scan pages were always rendered by PDFium.
        # Version 28 only drops native roman/"Page X of Y" folio lines.
        # Version 29 only changes pages with live text (drawn panels behind
        # it, centred wrapped lines); an all-scan book has none.
        # Version 30 only maps native text into the visible CropBox frame.
        # Version 31 only drops native glyphs covered by later opaque boxes
        # and paper-white (whiteout) vector boxes; scans carry neither.
        # Version 32 only changes native glyphs of non-embedded and symbol
        # fonts and indented quote lines; an all-scan book has no text layer.
        # Version 33 only changes native glyph boxes of widthless CIDFonts and
        # synthetic italic, and justified inset native blocks.
        # Version 34 only keeps native diagram labels out of the prose.
        # Version 35 only reorders native lines drawn backwards; scans have none.
        # Version 36 only changes native table rows (no column gutter, one
        # block per row) and drawn cell grids behind live text.
        # Version 37 only drops diagonal native glyphs and native running
        # header/footer lines; an all-scan book has no text layer.
        # Version 38 only changes native maths (exponents, display formulas).
        # Version 39 only reroutes text pictures on pages with a native text
        # layer (scans under a stamp, screenshots of prose) to OCR.
        # Version 40 only changes native line grouping (hard line ends,
        # dual dialogue, screenplay pagination, revision marks).
        # Version 41 only keeps native verse line breaks (segmentation, which
        # always reruns, also stops taking lower-case roman numerals for
        # chapters); the OCR of an all-scan book stays valid.
        # Version 42 only stops reprinting 1-bit layers over a scan background
        # as pictures; matches_old_scan already refuses books that kept any.
        # Version 43 only reroutes vector lettering (text converted to
        # outlines) to OCR; an old all-scan book kept no vector pictures.
        # Version 44 only changes native horizontal CJK text (ruby, indents,
        # folios, page-turn carry, line joins).
        # Version 45 only changes native Hebrew/Arabic pages (/ActualText
        # clusters no longer judged undecodable, mirrored paragraph breaks).
        # Version 46 only changes native column gutters, hanging-indent
        # entries and guide words; an all-scan book has no text layer.
        # Version 47 only changes pages with form fields, which
        # matches_old_scan refuses.
        # Version 48 only changes native line and page-turn joins (tokens
        # wrapped by characters, paragraphs carried past a full last line).
        # Version 49 only hides View-usage-OFF layers and pictures in hidden
        # layers; an all-scan book has no text, and its renders (which
        # matches_old_scan compares) never showed hidden layers.
        # Version 50 only drops native glyphs under later opaque covers and
        # those covers' pictures; an all-scan book keeps its OCR.
        # Version 51 only drops native running heads found by their folios.
        # Version 52 only drops native shadow/echo copies of text runs and
        # call-out boxes behind live text; an all-scan book has neither.
        # Version 53 only regroups native glyphs: raised mark/gloss tiers and
        # overstruck Greek accents.
        # Version 54 only drops native footer folios set larger than body
        # type; an all-scan book has no text layer.
        # Version 55 only drops native mirrored reflections of text runs.
        # Version 56 only reads decorated initials beside native text lines as
        # letters; an all-scan book has no native text.
        # Version 57 only re-reads native letter-spaced ("Distributed") lines
        # and per-page leading; an all-scan book has no native text.
        # Version 58 only regroups native glyphs of vertical CJK text boxes
        # and keeps their frames out of the pictures.
        # Version 59 only regroups native text set beside the body in another
        # size (pull quotes, margin notes, sidebars); an all-scan book has none.
        # Version 60 only re-reads native glyph-id text layers of symbol
        # TrueType CID fonts through their embedded cmap; an all-scan book has
        # no text layer (pages OCR'd for such fonts stay valid transcriptions).
        # Version 61 only regroups native spacing accents with their letters.
        # Version 62 only regroups native two-column text in two languages and
        # short running heads; an all-scan book has no native text.
        # Version 63 only re-reads legacy-font words and Symbol-font Greek in
        # native text layers; an all-scan book has no text layer.
        # Version 64 only regroups native spacing accents, small-type
        # footnote starts and hanging references; an all-scan book has none.
        # Version 65 only re-reads books with damaged cross-reference data.
        # Version 66 only regroups native lines beside applied redaction boxes.
        # Version 67 only re-reads files holding several joined PDFs, which
        # matches_old_scan never accepts.
        # Version 68 only re-reads and flags cut-off downloads.
        # Version 69 only drops recto running heads of native text layers.
        # Version 70 only regroups native running heads and page turns.
        if ingest.EXTRACTION_VERSION in (10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27,
                                         28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45,
                                         46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63,
                                         64, 65, 66, 67, 68, 69, 70) and any(
                ingest.matches_old_scan(self, extraction_signature(old))
                for old in (9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29,
                            30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49,
                            50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69)):
            self.job.ensure_fingerprint("extraction", signature, [], [])
        self._migrated_cover = self._migrate_text_cover(ingest, segment, signature)
        self.job.ensure_fingerprint("extraction", signature, artifacts, chunk_stages)
        if (self.job.exists("pages.json") or self.job.exists("book.json")) and not ingest.artifacts_valid(self.job):
            log.warning("Rebuilding damaged extraction from individually validated pages")
            # The PDF, OCR contract and settings still match. ingest.run checks
            # each page and its artwork before reuse. Keep reviewed corrections
            # until _prepare_translation compares the complete rebuilt book.
            # Remove book.json first so a restart cannot trust an old index.
            for name in ("book.json", "layout.json", "extraction-report.json", "pages.json"):
                (self.job.dir / name).unlink(missing_ok=True)

    def _migrate_text_cover(self, ingest, segment, signature):
        """Remove the v8 source screenshot without rebilling a finished text-only book.

        Require the original content-addressed PDF, equal source entries after
        rebuilding its layout, and intact, fully reviewed maps. Custom settings
        and books with pictures/scans go through the ordinary extraction path.
        """
        from ..config import Config
        from .validation import source_entries, validate_publication

        job, cfg = self.job, self.config
        if (not job.exists("final.json") or getattr(cfg, "pin_models", False)
                or cfg.model_draft != Config.model_draft or cfg.model_review != Config.model_review):
            return False
        try:
            recorded = job.read_json("fingerprints.json")
            if (recorded.get("extraction") == signature or not recorded.get("extraction")
                    or not recorded.get("translation")):
                return False
            old = job.read_json("book.json")
            if not old.get("cover") or old.get("images"):
                return False
            with job.source_pdf.open("rb") as stream:
                if hashlib.file_digest(stream, "sha1").hexdigest() != job.dir.name:
                    return False
            pages = job.read_json("pages.json")
            if (not pages or not pages[0].get("blocks") or any(p.get("ocr_image") for p in pages)
                    or not ingest.artifacts_valid(job)):
                return False
            # Books segmented before boilerplate file names were replaced keep their title.
            if old.get("title") not in (job.title, segment.book_title(job, pages)):
                return False
            pages[0]["cover"] = None
            book = segment.build_book(pages, old["title"], old["source_lang"])
            if (source_entries(book) != source_entries(old) or not self._reviewed_maps_valid(book)
                    or not job.exists("stylesheet.md") or not job.exists("synopses.json")):
                return False
            final = validate_publication(book, job.read_json("final.json"))
            if final != {**job.read_json("draft.json"), **job.read_json("patches.json")}:
                return False
        except (OSError, ValueError, KeyError, AttributeError, TypeError, BookTrError):
            return False
        job.save_chunk("ingest", "p0000", pages[0])
        job.write_json("pages.json", pages)
        job.write_json("book.json", book)
        job.ensure_fingerprint("extraction", signature, [], [])
        return True

    def _reviewed_maps_valid(self, book):
        from .validation import source_entries, validate_publication, validate_text_map

        try:
            source = source_entries(book)
            draft = validate_text_map(source, self.job.read_json("draft.json"))
            patches = validate_text_map(source, self.job.read_json("patches.json"), partial=True)
            validate_publication(book, {**draft, **patches})
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _prepare_translation(self, stylesheet, translate, review) -> None:
        from ..config import Config
        from . import memory
        from .validation import CONTRACT_VERSION

        book = self.job.read_json("book.json")

        def signature_for(cfg, *, legacy=False):
            strategy = () if legacy else ("adaptive-guides-v2", stylesheet.SINGLE_PROFILE, stylesheet.WHOLE_BOOK_STYLE,
                                          memory.signature(cfg), translate.CONTEXT_WORDS)
            return fingerprint(
                book, CONTRACT_VERSION, stylesheet.SYSTEM, stylesheet.REDUCE_SYSTEM,
                stylesheet.reduction_signature(),
                translate.SYSTEM_TMPL, review.SYSTEM_TMPL, review.HEADINGS_SYSTEM,
                model_settings(cfg, cfg.model_draft), model_settings(cfg, cfg.model_review, review=True),
                getattr(cfg, "chunk_words", translate.MAX_CHUNK_WORDS), *strategy,
            )

        # The previous template used Sol. Reuse its exact job settings only
        # when the saved fingerprint proves this book was processed with them.
        cfg = self.config
        if self._migrated_cover:
            self.job.ensure_fingerprint("translation", signature_for(cfg), [], [])
            return
        candidates = [cfg]
        if (isinstance(cfg, Config) and not cfg.pin_models and cfg.model_draft == Config.model_draft
                and cfg.model_review == Config.model_review):
            candidates.extend(replace(cfg, model_review=model, reasoning_effort="low")
                              for model in ("gpt-6.1-terra", "gpt-6.1-sol"))
        if self.job.exists("stylesheet.md") and self.job.exists("synopses.json"):
            try:
                recorded = self.job.read_json("fingerprints.json")
            except (OSError, ValueError):
                recorded = {}
            if isinstance(recorded, dict):
                for candidate in candidates:
                    if recorded.get("translation") in (signature_for(candidate), signature_for(candidate, legacy=True)):
                        self.config = candidate
                        log.info("Resuming validated book settings with %s", candidate.model_review)
                        return
        signature = signature_for(cfg)
        self.job.ensure_fingerprint(
            "translation", signature,
            ["profiles.json", "stylesheet.md", "chapter-guides.json", "synopses.json", "draft.json", "patches.json", "final.json"],
            [],  # Per-item keys include their complete input, prompt and model;
                 # retaining them preserves independent paid work across changes.
        )

    def _refuse(self, err: BookTrError) -> None:
        """A permanent refusal is finished, not an unfinished book to resume."""
        if getattr(err, "permanent", False):
            try:
                self.job.set_progress(status="refused", stage="", cur=0, tot=0)
            except OSError:
                log.warning("Could not record the refused book")

    def run(self) -> Path:
        from . import ingest, merge, pipeline, review, segment, stylesheet, translate, typeset

        modules = {"ingest": ingest, "segment": segment, "stylesheet": stylesheet,
                   "translate": pipeline, "merge": merge, "typeset": typeset}
        started = time.monotonic()
        if hasattr(self.api, "start_job"):
            self.api.start_job()
        stage = "prepare"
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
                if stage == "segment" and complete:
                    # A truncated index is recoverable from the extracted pages.
                    # Keep downstream work until its content fingerprint is checked.
                    from .validation import source_entries
                    try:
                        book = self.job.read_json("book.json")
                        complete = bool(book["chapters"]) and bool(book["source_lang"])
                        source_entries(book)
                    except (OSError, ValueError, KeyError, TypeError, AttributeError):
                        complete = False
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
        except BookTrError as err:
            self._refuse(err)
            raise
        except Exception as exc:
            err = categorize(exc, stage)
            if err.detail.startswith("API request failed"):
                # Identifiers only (errors.api_failure_detail); the provider's
                # message and traceback can echo the request, so they stay out.
                log.error("engine failed: category=%s %s", err.code, err.detail)
            else:
                log.exception("engine failed")
            self._refuse(err)
            raise err from exc
        finally:
            if usage := getattr(self.api, "usage", None):
                try:
                    self.job.write_json("usage.json", {**usage.report(),
                                                       "elapsed_seconds": round(time.monotonic() - started, 3)})
                except OSError:
                    log.warning("Could not save usage totals")
