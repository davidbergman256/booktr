"""Resumable parallel narration and streaming, atomic audiobook assembly."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import wave
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path

from ..errors import BookTrError
from ..paths import safe_filename, speech_cache, windows_cache_path
from ..state import has_audio_receipt
from ..engine.validation import FOOTNOTE_MARKER
from .chunking import split_text
from .encoding import StreamingEncoder, _make_m4b, _temporary_path, find_ffmpeg
from .joins import missing_pause, pause_targets, pcm_blocks
from .providers import eleven_edition, GEORGE_VOICE, HttpProvider, PcmAudio, make_provider
from .usage import apply_model_rates, estimate

_MANIFEST_VERSION = 2


@dataclass(frozen=True)
class SpeechChunk:
    index: int
    chapter_id: str
    chapter_title: str
    text: str
    previous_text: str = ""
    future_text: str = ""


def _write_json(destination: Path, data):
    temporary = _temporary_path(destination)
    try:
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _write_wav(destination: Path, audio: PcmAudio):
    temporary = _temporary_path(destination)
    try:
        with wave.open(str(temporary), "wb") as writer:
            writer.setnchannels(audio.channels)
            writer.setsampwidth(audio.sample_width)
            writer.setframerate(audio.sample_rate)
            writer.writeframes(audio.frames)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _wav_info(path: Path, pause_ms=None) -> tuple[tuple[int, int, int], int]:
    with wave.open(str(path), "rb") as reader:
        info = (reader.getnchannels(), reader.getsampwidth(), reader.getframerate())
        count = reader.getnframes()
        if count < 1 or reader.getcomptype() != "NONE":
            raise ValueError("Empty or compressed WAV checkpoint")
        # A valid header can still describe a truncated file after a failed copy.
        reader.setpos(count - 1)
        if len(reader.readframes(1)) != info[0] * info[1]:
            raise ValueError("Truncated WAV checkpoint")
        return info, count + missing_pause(reader, pause_ms)


def _layout(sources: list[Path], pauses=None):
    if not sources:
        raise ValueError("No speech chunks to assemble")
    formats_and_lengths = [_wav_info(path, pauses[i] if pauses else None) for i, path in enumerate(sources)]
    pcm_format = formats_and_lengths[0][0]
    if any(item[0] != pcm_format for item in formats_and_lengths):
        raise ValueError("Speech chunk audio format mismatch")
    rate = pcm_format[2]
    offsets = []
    position = 0
    for _, count in formats_and_lengths:
        offsets.append({"start_frame": position, "frames": count,
                        "start_ms": round(1000 * position / rate),
                        "end_ms": round(1000 * (position + count) / rate)})
        position += count
    return pcm_format, offsets


def stitch_wav(sources: list[Path], destination: Path, *, cancel_event=None, pauses=None) -> list[dict]:
    """Copy PCM frames in order, without loading the entire audiobook in RAM."""
    (channels, sample_width, rate), offsets = _layout(sources, pauses)
    total_frames = sum(item["frames"] for item in offsets)
    if total_frames * channels * sample_width > 0xFFFFFFFF - 36:
        raise BookTrError("unknown", "Audiobook exceeds the WAV 4 GB limit; split the source book")
    temporary = _temporary_path(destination)
    try:
        with wave.open(str(temporary), "wb") as writer:
            writer.setnchannels(channels)
            writer.setsampwidth(sample_width)
            writer.setframerate(rate)
            writer.setnframes(total_frames)
            for i, path in enumerate(sources):
                if cancel_event is not None and cancel_event.is_set():
                    raise BookTrError("cancelled", "Audiobook assembly cancelled")
                with wave.open(str(path), "rb") as reader:
                    for data in pcm_blocks(reader, pauses[i] if pauses else None):
                        writer.writeframesraw(data)
            if writer.tell() != total_frames:
                raise ValueError("Incomplete audiobook")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return offsets


def _speech_text(text: str) -> str:
    # Resolve the canonical document tokens before sending prose to a narrator.
    return re.sub(r"\[\^[^\]]+\]", "", FOOTNOTE_MARKER.sub("", str(text)))


def _with_pause(text: str) -> str:
    text = text.rstrip()
    return text if not text or text.rstrip('”’“»"\')]').endswith((".", "?", "!", "…", ":")) else text + "."


def _spoken_heading(title: str) -> str:
    """Give the narrator a pause and an unambiguous Czech chapter number."""
    title = title.strip()
    match = re.fullmatch(r"(?i)kapitola\s+([MDCLXVI]+)\.?", title)
    if match:
        roman = match[1].upper()
        if re.fullmatch(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})", roman):
            digits = dict(zip("MDCLXVI", [1000, 500, 100, 50, 10, 5, 1]))
            values = [digits[c] for c in roman] + [0]
            title = f"Kapitola {sum(-a if a < b else a for a, b in zip(values, values[1:]))}"
    return _with_pause(title)


def _plan(book: dict, final: dict, provider, *, legacy_pauses=False) -> list[SpeechChunk]:
    chunks = []
    notes = book.get("footnotes", [])
    spoken_pauses = getattr(provider, "spoken_pauses", False) and not legacy_pauses
    captions = {asset["caption_id"] for asset in book.get("images", []) if asset.get("caption_id")}
    note_ids = {note["id"] for note in notes}
    read_notes = set()
    anchored_notes = {note_id for chapter in book.get("chapters", [])
                      for source_id in [f"{chapter['id']}-h000"] + [p["id"] for p in chapter.get("paragraphs", [])]
                      for note_id in FOOTNOTE_MARKER.findall(str(final.get(source_id, "")))}

    def note_text(note_id):
        if note_id not in note_ids:
            raise BookTrError("unknown", "Audiobook has an unresolved footnote reference")
        translated = final.get(note_id)
        if not isinstance(translated, str) or not translated.strip():
            raise BookTrError("unknown", "Audiobook requires every translated footnote body")
        read_notes.add(note_id)
        spoken = _speech_text(translated)
        return f"Poznámka: {_with_pause(spoken) if spoken_pauses else spoken}"

    def following_notes(text):
        for note_id in FOOTNOTE_MARKER.findall(text):
            if note_id not in read_notes:
                yield note_text(note_id)

    for chapter_number, chapter in enumerate(book.get("chapters", []), 1):
        chapter_id = chapter["id"]
        heading = final.get(f"{chapter_id}-h000") or f"Kapitola {chapter_number}"
        title = _speech_text(heading).strip() or f"Kapitola {chapter_number}"
        text_parts = [_spoken_heading(title) if spoken_pauses else title]
        text_parts.extend(following_notes(heading))
        for paragraph in chapter.get("paragraphs", []):
            translated = final.get(paragraph["id"])
            if not isinstance(translated, str) or not translated.strip():
                raise BookTrError("unknown", "Audiobook requires a complete translated book")
            if paragraph.get("text", "").strip().casefold() != "[illustration]":
                prose = _speech_text(translated)
                caption = paragraph["id"] in captions or paragraph.get("style") == "caption"
                text_parts.append(_with_pause(prose) if spoken_pauses and caption else prose)
            # Read a repeated note only once, immediately after its first owner.
            text_parts.extend(following_notes(translated))
        source_pages = {page for paragraph in chapter.get("paragraphs", [])
                        for page in paragraph.get("source_pages", [paragraph.get("source_page")])}
        for note in notes:
            if note["id"] not in read_notes and note["id"] not in anchored_notes and (
                note.get("source_page") in source_pages or chapter_number == len(book.get("chapters", []))
            ):
                text_parts.append(note_text(note["id"]))
        texts = split_text("\n\n".join(text_parts), max_chars=provider.max_chars, max_bytes=provider.max_bytes)
        for i, text in enumerate(texts):
            chunks.append(SpeechChunk(len(chunks), chapter_id, title, text,
                                      texts[i - 1][-100:] if i > 0 else "",
                                      texts[i + 1][:100] if i + 1 < len(texts) else ""))
    if not chunks:
        raise BookTrError("unknown", "No translated chapters available for narration")
    return chunks


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _existing_export(job, destination: Path, fingerprint: str) -> tuple[Path, str] | None:
    """Validate both the expected audio and its locally registered manifest."""
    sidecar = destination.with_suffix(".chapters.json")
    try:
        data = sidecar.read_bytes()
        manifest = json.loads(data)
        digest = hashlib.sha256(data).hexdigest()
        if manifest["fingerprint"] != fingerprint or not has_audio_receipt(job, fingerprint, digest):
            return None
        for path in (destination.with_suffix(".m4b"), destination):
            if manifest["audio"] == path.name and path.is_file() and _digest(path) == manifest["sha256"]:
                if path.suffix == ".wav" and find_ffmpeg():
                    return None  # Upgrade a previous WAV fallback when possible.
                return path, digest
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def _checkpoint_path(directory: Path, chunk: SpeechChunk, uses_context: bool) -> Path:
    def path(previous, following):
        key = {"text": chunk.text, "previous_text": previous, "future_text": following}
        digest = hashlib.sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        return windows_cache_path(directory / (digest + ".wav"))

    if uses_context:
        return path(chunk.previous_text, chunk.future_text)
    plain = path("", "")
    if not plain.is_file() and (chunk.previous_text or chunk.future_text):
        # Older Google jobs included unused context in their key. Keep these
        # paid checkpoints valid without copying or modifying their contents.
        legacy = path(chunk.previous_text, chunk.future_text)
        if legacy.is_file():
            return legacy
    return plain


def _worker_count(config, provider):
    requested = getattr(config, "audio_workers", "auto")
    if requested != "auto":
        return max(1, min(8, int(requested)))
    return getattr(provider, "auto_workers", 3)


@dataclass
class SpeechPlan:
    title: str
    destination: Path
    fingerprint: str
    chunks: list[SpeechChunk]
    existing: tuple[Path, str] | None
    paths: list[Path]
    todo: dict[Path, tuple[SpeechChunk, int]]
    expected: tuple[int, int, int] | None


def _destination(directory, title, identity):
    """Keep editions in different voices side by side, including legacy files."""
    base = directory / f"{safe_filename(title, directory)} — audiokniha.wav"
    try:
        previous = json.loads(base.with_suffix(".chapters.json").read_text(encoding="utf-8"))
        if previous["provider"] == identity:
            return base
    except (OSError, ValueError, TypeError, KeyError):
        pass
    if identity.get("provider") == "google":
        edition = "Google " + identity["voice"].removeprefix("cs-CZ-Chirp3-HD-")
    elif identity.get("provider") == "elevenlabs":
        edition = eleven_edition(identity["model"])
        if identity["voice"] != GEORGE_VOICE:
            edition += " " + hashlib.sha256(identity["voice"].encode()).hexdigest()[:8]
    else:
        return base
    filename = safe_filename(f"{title} · {edition}", directory)
    return directory / f"{filename} — audiokniha.wav"


class AudiobookService:
    def __init__(self, job, config, progress_cb=None, pause_event: threading.Event | None = None, *, provider=None, cancel_event=None, output_mode="audio", provider_validated=False, credit_check=None):
        self.credit_check = credit_check
        self.job, self.config = job, config
        self.output_mode = output_mode
        self.progress_cb = progress_cb or (lambda stage, cur, tot: None)
        self.pause_event = pause_event if pause_event is not None else threading.Event()
        if pause_event is None:
            self.pause_event.set()
        self.provider = provider
        self.provider_validated = provider_validated
        self.cancel_event = cancel_event or threading.Event()
        self._stop_event = threading.Event()

    def _check_cancelled(self):
        if self.cancel_event.is_set() or self._stop_event.is_set():
            raise BookTrError("cancelled", "Audiobook generation cancelled")

    def _checkpoint_wait(self):
        self._check_cancelled()
        while not self.pause_event.wait(.2):
            self._check_cancelled()
        self._check_cancelled()

    def _report(self, cur: int, total: int, stage="audio"):
        self.job.set_progress(stage=stage, cur=cur, tot=total, status="running")
        self.progress_cb(stage, cur, total)

    def _prepare(self, book, final, provider):
        chunks = _plan(book, final, provider)
        title = _speech_text(str(final.get("book-title") or book.get("title") or self.job.title))
        directory = Path(self.config.output_path)
        destination = _destination(directory, title, provider.identity)
        provider_fingerprint = hashlib.sha256(json.dumps(provider.identity, sort_keys=True).encode()).hexdigest()
        checkpoint_dir = windows_cache_path(speech_cache(self.job.dir) / provider_fingerprint)
        if not checkpoint_dir.is_dir():
            checkpoint_dir = checkpoint_dir.with_name(provider_fingerprint[:32])
        elif getattr(provider, "spoken_pauses", False):
            # Older builds used the full hash as the folder name. Preserve
            # their paid chapter starts and splits when upgrading the reader.
            previous = _plan(book, final, provider, legacy_pauses=True)
            if any(_checkpoint_path(checkpoint_dir, c, True).is_file()
                   for c in previous if not c.previous_text):
                chunks = previous
        fingerprint_data = {"version": _MANIFEST_VERSION, "title": title, "provider": provider.identity,
                            "chunks": [chunk.__dict__ for chunk in chunks]}
        fingerprint = hashlib.sha256(json.dumps(fingerprint_data, ensure_ascii=False, sort_keys=True)
                                     .encode("utf-8")).hexdigest()
        if existing := _existing_export(self.job, destination, fingerprint):
            return SpeechPlan(title, destination, fingerprint, chunks, existing, [], {}, None)
        paths = [_checkpoint_path(checkpoint_dir, chunk, getattr(provider, "uses_context", True))
                 for chunk in chunks]
        expected = (1, 2, provider.identity.get("sample_rate", provider.identity.get("rate", 24000)))
        todo = {}
        for chunk, path in zip(chunks, paths):
            try:
                pcm_format, _ = _wav_info(path)
                if pcm_format != expected:
                    raise ValueError("Checkpoint audio format differs from provider settings")
            except (OSError, ValueError, EOFError, wave.Error):
                # Identical spoken text and neighboring context can share
                # one immutable checkpoint, even across repeated passages.
                previous = todo.get(path)
                todo[path] = (chunk, previous[1] + 1 if previous else 1)
        return SpeechPlan(title, destination, fingerprint, chunks, None, paths, todo, expected)

    def estimate(self, book, final):
        """Use exactly the export plan, without account lookup, billing or writes."""
        provider = self.provider or make_provider(self.config)
        try:
            plan = self._prepare(book, final, provider)
            return estimate(provider.identity, plan.chunks, plan.todo)
        finally:
            if self.provider is None:
                provider.close()

    def _finish(self, output, fingerprint, sidecar_sha, usage):
        progress = self.job.progress()
        receipts = progress.get("audio_receipts")
        receipts = dict(receipts) if isinstance(receipts, dict) else {}
        receipts.pop(fingerprint, None)
        receipts[fingerprint] = sidecar_sha
        if not usage["new_requests"]:
            usage.update(requests=0, responses=0, credits=0)
        self.job.write_json("audio-usage.json", usage)
        self.job.set_progress(status="done", output_mode=self.output_mode, audio_output=str(output),
                              audio_fingerprint=fingerprint, audio_manifest_sha256=sidecar_sha,
                              audio_receipts=dict(list(receipts.items())[-16:]))

    def run(self, book: dict, final: dict) -> Path:
        self._stop_event.clear()
        self._check_cancelled()
        provider = self.provider or make_provider(self.config, cancel_event=self.cancel_event)
        if isinstance(provider, HttpProvider):
            provider.pause_event = self.pause_event
            provider.stop_event = self._stop_event
        stream = None
        try:
            plan = self._prepare(book, final, provider)
            chunks, title, destination = plan.chunks, plan.title, plan.destination
            paths, todo, expected = plan.paths, plan.todo, plan.expected
            fingerprint = plan.fingerprint
            usage = estimate(provider.identity, chunks, todo)
            if existing := plan.existing:
                output, sidecar_sha = existing
                self._checkpoint_wait()
                self._report(len(chunks), len(chunks))
                self._report(100, 100, "encode")
                self._finish(output, fingerprint, sidecar_sha, usage)
                return output
            checkpoint_dir = paths[0].parent
            checkpoint_dir.mkdir(parents=True, exist_ok=True)
            completed = len(chunks) - sum(count for _, count in todo.values())
            self._report(completed, len(chunks))
            ffmpeg = find_ffmpeg()
            pauses = pause_targets(chunks) if isinstance(provider, HttpProvider) else None

            def start_encoder(writers):
                if ffmpeg and (pauses or len(writers) >= 8):
                    try:
                        return StreamingEncoder(ffmpeg, checkpoint_dir / "speech.m4a", expected[2],
                                                paths, writers, pauses)
                    except OSError:
                        pass  # The raw checkpoints are still available for a local rebuild.
                return None

            if todo:
                if not self.provider_validated:
                    provider.validate()  # Account/voice validation before paid generation.
                if self.credit_check and provider.identity.get("provider") == "elevenlabs":
                    from .balance import read_balance, review
                    balance = read_balance(provider.client, self.config.elevenlabs_api_key)
                    rates = None if balance.payg or balance.remaining is None else getattr(provider, "model_rates", None)
                    apply_model_rates(usage, provider.identity, todo, rates)
                    self.credit_check(*review(balance, usage))
                    self._checkpoint_wait()
                workers = _worker_count(self.config, provider)
                def narrate(chunk, path):
                    self._checkpoint_wait()
                    audio = provider.synthesize(chunk.text, previous_text=chunk.previous_text,
                                                future_text=chunk.future_text)
                    if (audio.channels, audio.sample_width, audio.sample_rate) != expected:
                        raise ValueError("Unexpected speech provider audio format")
                    if isinstance(provider, HttpProvider):
                        # A successful HTTP response can still end mid-passage.
                        # Reject silence or an implausibly short long recording
                        # before publishing it as a reusable paid checkpoint.
                        words = len(chunk.text.split())
                        seconds = len(audio.frames) / (audio.sample_width * audio.sample_rate)
                        if not any(audio.frames) or (words >= 40 and seconds * 8 < words):
                            raise BookTrError("audio_incomplete", "Silent or incomplete speech response")
                    _write_wav(path, audio)

                with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="booktr-audio") as pool:
                    # The encoder knows every path in reading order, but paid
                    # requests must only be admitted as progress is acknowledged.
                    writers = {path: Future() for path in todo}
                    remaining = iter(todo)
                    active = {}

                    def fill_slots():
                        while len(active) < workers and (path := next(remaining, None)) is not None:
                            self._check_cancelled()
                            active[pool.submit(narrate, todo[path][0], path)] = path

                    try:
                        fill_slots()
                        stream = start_encoder(writers)
                        while active:
                            ready, _ = wait(active, return_when=FIRST_COMPLETED)
                            for future in ready:
                                path = active.pop(future)
                                future.result()
                                writers[path].set_result(None)
                                self._check_cancelled()
                                completed += todo[path][1]
                                self._report(completed, len(chunks))
                            fill_slots()
                    except BaseException:
                        self._stop_event.set()
                        for future in active:
                            future.cancel()
                        for future in writers.values():
                            future.cancel()
                        raise
            else:
                stream = start_encoder({})
            self._checkpoint_wait()
            self._report(0, 100, "encode")
            _, offsets = _layout(paths, pauses)
            chapters = []
            for chunk, offset in zip(chunks, offsets):
                if not chapters or chapters[-1]["id"] != chunk.chapter_id:
                    chapters.append({"id": chunk.chapter_id, "title": chunk.chapter_title,
                                     "start_ms": offset["start_ms"], "end_ms": offset["end_ms"]})
                else:
                    chapters[-1]["end_ms"] = offset["end_ms"]
            manifest = {"version": _MANIFEST_VERSION, "fingerprint": fingerprint, "title": title,
                        "provider": provider.identity, "audio": destination.name,
                        "duration_ms": offsets[-1]["end_ms"], "chapters": chapters}
            if pauses:
                # Only joins after complete sentences or chapters are safe for car tracks.
                manifest["speech_breaks_ms"] = [part["end_ms"] for part, pause in zip(offsets, pauses)
                                                if pause]
            def encoding_progress(percent):
                self._report(percent, 100, "encode")

            output = None
            if stream is not None:
                frames = offsets[-1]["start_frame"] + offsets[-1]["frames"]
                if encoded := stream.finish(frames, self.cancel_event, encoding_progress):
                    output = _make_m4b(destination, manifest, ffmpeg, self.cancel_event, encoded=encoded)
            if ffmpeg and not output and not pauses:
                output = _make_m4b(destination, manifest, ffmpeg, self.cancel_event, sources=paths,
                                   on_progress=encoding_progress)
            if output is None:
                if ffmpeg and pauses:
                    # Retry a failed pipe/mux once using a local input file. Never
                    # feed unadjusted segments to chapter markers with added pauses.
                    temporary = _temporary_path(destination)
                    try:
                        stitch_wav(paths, temporary, cancel_event=self.cancel_event, pauses=pauses)
                        output = _make_m4b(destination, manifest, ffmpeg, self.cancel_event,
                                           wav_input=temporary, on_progress=encoding_progress)
                        if not output:
                            os.replace(temporary, destination)
                            output = destination
                    finally:
                        temporary.unlink(missing_ok=True)
                else:
                    stitch_wav(paths, destination, cancel_event=self.cancel_event, pauses=pauses)
                    output = destination
            manifest["audio"] = output.name
            manifest["sha256"] = _digest(output)
            sidecar = destination.with_suffix(".chapters.json")
            _write_json(sidecar, manifest)
            self._report(100, 100, "encode")
            if todo and hasattr(provider, "usage"):
                usage.update(provider.usage())
            self._finish(output, fingerprint, _digest(sidecar), usage)
            return output
        finally:
            if stream is not None:
                stream.close()
            if self.provider is None:
                provider.close()
