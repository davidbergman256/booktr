"""Stav a obnova: každý kousek práce se hned ukládá, pád programu nic neztratí.

Adresář úlohy: <app_dir>/jobs/<sha1 PDF>/ — artefakty fází + progress.json.
Zápisy jsou atomické (zápis do dočasného souboru a přejmenování).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import uuid
from pathlib import Path

from .config import app_dir

log = logging.getLogger(__name__)


def jobs_base_dir() -> Path:
    d = app_dir() / "jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _json_text(data, **options) -> str:
    """JSON that UTF-8 can store even when a string holds lone surrogates.

    A Windows file name may hold half of an emoji (a lone UTF-16 surrogate);
    on other systems undecodable bytes become surrogate escapes. Such text
    falls back to \\u escapes, which json.loads restores unchanged.
    """
    text = json.dumps(data, ensure_ascii=False, **options)
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        text = json.dumps(data, ensure_ascii=True, **options)
    return text


def readable_name(stem: str) -> str:
    """File-name stem without lone surrogates (an emoji cut in half) or doubled spaces."""
    return " ".join(re.sub(r"[\ud800-\udfff]", "", stem).split())


PDF_HEADER_WINDOW = 64 * 1024


def _pdf_header_offset(head: bytes) -> int:
    """Offset of the %PDF- header after leading junk, or 0 when there is none."""
    offset = head.find(b'%PDF-')
    if offset <= 0 or not head[offset + 5:offset + 6].isdigit():
        return 0
    return offset


class Job:
    """Jedna kniha = jedna úloha s vlastním adresářem artefaktů."""

    def __init__(self, job_dir: Path):
        self._lock = threading.RLock()
        self.dir = Path(job_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "chunks").mkdir(exist_ok=True)

    # ---- vytvoření / nalezení -------------------------------------------------
    @classmethod
    def from_pdf(cls, pdf_path: Path, base_dir: Path | None = None) -> "Job":
        return cls._from_source(Path(pdf_path), 'source.pdf', base_dir or jobs_base_dir())

    @classmethod
    def from_text(cls, text_path: Path, base_dir: Path | None = None) -> "Job":
        return cls._from_source(Path(text_path), 'source.txt',
                                base_dir or jobs_base_dir() / 'narration', prefix='text-')

    @classmethod
    def _from_source(cls, source_path: Path, filename: str, base_dir: Path, prefix: str = '') -> "Job":
        # Bytes before the %PDF- header (a server warning or MIME header saved
        # into a download) are not part of the PDF; PDFium only looks for the
        # header in the first 1 KB, so the job keeps the PDF without them.
        # Its folder stays named by the file as the user chose it.
        whole, copied = hashlib.sha1(), hashlib.sha1()
        with source_path.open('rb') as stream:
            head = stream.read(PDF_HEADER_WINDOW)
            offset = _pdf_header_offset(head) if filename == 'source.pdf' else 0
            whole.update(head)
            copied.update(head[offset:])
            for chunk in iter(lambda: stream.read(1 << 20), b''):
                whole.update(chunk)
                copied.update(chunk)
        digest, expected = whole.hexdigest(), copied.hexdigest()
        # A PDF Portfolio or an "open the attachment" cover sheet only wraps
        # the book: the job keeps the embedded book PDF and its name.
        book = None
        if filename == 'source.pdf':
            from .engine.attachments import attached_book

            book = attached_book(source_path if not offset else source_path.read_bytes()[offset:])
            if book is not None:
                expected = hashlib.sha1(book[0]).hexdigest()
        job = cls(base_dir / f'{prefix}{digest}')
        destination = job.dir / filename
        copied_digest = None
        if destination.exists():
            with destination.open('rb') as stream:
                copied_digest = hashlib.file_digest(stream, 'sha1').hexdigest()
        if copied_digest != expected:
            temporary = job.dir / f'.source-{uuid.uuid4().hex}.tmp'
            try:
                if book is not None:
                    temporary.write_bytes(book[0])
                elif offset:
                    with source_path.open('rb') as source, temporary.open('wb') as target:
                        source.seek(offset)
                        shutil.copyfileobj(source, target, 1 << 20)
                else:
                    shutil.copyfile(source_path, temporary)
                with temporary.open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha1').hexdigest() != expected:
                        raise OSError('Source changed while copying')
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
        if not job.progress():
            job.set_progress(title=readable_name((book and book[1]) or source_path.stem) or "kniha", status="new", stage="", cur=0, tot=0)
        return job

    @property
    def source_pdf(self) -> Path:
        return self.dir / "source.pdf"

    def normalize_source_pdf(self) -> bool:
        """Keep only the book in a source.pdf copied before junk stripping and unwrapping.

        Jobs started by v0.3.0 hold the download as it was: bytes before the
        %PDF- header or a portfolio/cover sheet wrapping the book. Resuming
        such a job reads the same book a fresh pick of the file would.
        """
        path = self.source_pdf
        if not path.is_file():
            return False
        from .engine.attachments import attached_book

        with path.open('rb') as stream:
            offset = _pdf_header_offset(stream.read(PDF_HEADER_WINDOW))
        data = path.read_bytes()[offset:] if offset else None
        book = attached_book(path if data is None else data)
        if book is not None:
            data = book[0]
        if data is None:
            return False
        log.info("Normalizing the source PDF of a job from an older version")
        temporary = self.dir / f'.source-{uuid.uuid4().hex}.tmp'
        try:
            temporary.write_bytes(data)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return True

    # ---- artefakty fází -------------------------------------------------------
    def exists(self, name: str) -> bool:
        return (self.dir / name).is_file()

    def read_json(self, name: str):
        return json.loads((self.dir / name).read_text(encoding="utf-8"))

    def write_json(self, name: str, data) -> None:
        atomic_write_text(self.dir / name, _json_text(data, indent=1))

    def read_text(self, name: str) -> str:
        return (self.dir / name).read_text(encoding="utf-8")

    def write_text(self, name: str, text: str) -> None:
        atomic_write_text(self.dir / name, text)

    # ---- dílčí kousky (checkpoint po každém chunku) ---------------------------
    def _chunk_path(self, stage: str, key: str) -> Path:
        if not stage.replace("_", "").replace("-", "").isalnum():
            raise ValueError("invalid checkpoint stage")
        safe = key.replace("/", "_").replace("\\", "_")
        return self.dir / "chunks" / f"{stage}-{safe}.json"

    def ensure_fingerprint(self, scope: str, signature: str, artifacts: list[str], chunk_stages: list[str]) -> bool:
        """Discard only incompatible derived data, including legacy unversioned work."""
        with self._lock:
            try:
                fingerprints = self.read_json("fingerprints.json") if self.exists("fingerprints.json") else {}
                if not isinstance(fingerprints, dict):
                    fingerprints = {}
            except (OSError, ValueError):
                fingerprints = {}
            if fingerprints.get(scope) == signature:
                return True
            for name in artifacts:
                path = self.dir / name
                if path.parent != self.dir or name == "source.pdf":
                    raise ValueError("invalid derived artifact")
                path.unlink(missing_ok=True)
            for stage in chunk_stages:
                self._chunk_path(stage, "validate")
                for path in (self.dir / "chunks").glob(f"{stage}-*.json"):
                    path.unlink()
            fingerprints[scope] = signature
            self.write_json("fingerprints.json", fingerprints)
            return False

    def has_chunk(self, stage: str, key: str) -> bool:
        return self._chunk_path(stage, key).is_file()

    def load_chunk(self, stage: str, key: str):
        return json.loads(self._chunk_path(stage, key).read_text(encoding="utf-8"))

    def save_chunk(self, stage: str, key: str, data) -> None:
        atomic_write_text(self._chunk_path(stage, key), _json_text(data))

    # ---- průběh ---------------------------------------------------------------
    def progress(self) -> dict:
        try:
            return self.read_json("progress.json")
        except (OSError, ValueError):
            return {}

    def set_progress(self, **fields) -> None:
        with self._lock:
            data = self.progress()
            data.update(fields)
            self.write_json("progress.json", data)

    @property
    def title(self) -> str:
        return self.progress().get("title", "kniha")


def has_audio_receipt(job: Job, fingerprint: str, manifest_sha256: str) -> bool:
    """Trust an exact export from this job or the same local BookTr library.

    A reader can open a translation and later drop its finished PDF into the
    narrator. Both paths should accept the same *verified* audiobook without
    paying twice. Never follow paths supplied by the book or audio sidecar.
    """
    def matches(data):
        if not isinstance(data, dict):
            return False
        receipts = data.get("audio_receipts")
        if isinstance(receipts, dict) and receipts.get(fingerprint) == manifest_sha256:
            return True
        return (data.get("audio_fingerprint") == fingerprint
                and data.get("audio_manifest_sha256") == manifest_sha256)

    if matches(job.progress()):
        return True
    pattern = r"(?:text-)?[a-f0-9]{40}"
    if not re.fullmatch(pattern, job.dir.name):
        return False
    root = jobs_base_dir()
    if job.dir.parent not in (root, root / "narration"):
        return False  # An explicitly opened external job stays self-contained.
    for folder in (root, root / "narration"):
        for path in folder.glob("*/progress.json"):
            if (path.parent == job.dir or not re.fullmatch(pattern, path.parent.name)
                    or path.parent.is_symlink() or path.is_symlink()):
                continue
            try:
                if matches(json.loads(path.read_text(encoding="utf-8"))):
                    return True
            except (OSError, ValueError):
                continue
    return False


def _stored_jobs(base_dir: Path | None = None) -> list[Job]:
    base = base_dir or jobs_base_dir()
    directories = []
    for d in sorted(base.iterdir() if base.is_dir() else []):
        if d.is_dir() and d.name != 'narration':
            directories.append(d)
        elif d.is_dir() and d.name == 'narration':
            directories.extend(child for child in sorted(d.iterdir()) if child.is_dir())
    return [Job(directory) for directory in directories]


def list_ready_books(base_dir: Path | None = None) -> list[Job]:
    """Hotový český text, ze kterého lze vytvořit nebo obnovit audioknihu."""
    books = [job for job in _stored_jobs(base_dir)
             if job.exists('book.json') and job.exists('final.json')]
    return sorted(books, key=lambda job: (job.dir / 'final.json').stat().st_mtime, reverse=True)


def list_unfinished(base_dir: Path | None = None) -> list[Job]:
    """Překlady i samostatné audioknihy, které lze bezpečně obnovit."""
    found = []
    for job in _stored_jobs(base_dir):
        progress = job.progress()
        if progress.get('status') != 'running':
            continue
        if (job.source_pdf.exists() or
                (progress.get('audio_source_kind') == 'czech_text' and job.exists('source.txt')) or
                (progress.get('output_mode') == 'audio_saved' and
                 job.exists('book.json') and job.exists('final.json'))):
            found.append(job)
    return found
