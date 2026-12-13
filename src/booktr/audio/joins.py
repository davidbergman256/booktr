"""Join mono 16-bit speech without changing the original paid checkpoints."""
from __future__ import annotations

import array
import sys


def pause_targets(chunks):
    """Allow a longer breath before a chapter than inside a paragraph."""
    targets = []
    for previous, following in zip(chunks, chunks[1:]):
        if previous.chapter_id != following.chapter_id:
            targets.append(1000)
        elif previous.text.rstrip('”’“»"\')]').endswith(('.', '!', '?', '…')):
            targets.append(220)
        else:
            targets.append(0)  # Forced split inside a very long sentence.
    return targets + [0]


def _samples(data):
    values = array.array("h", data)
    if sys.byteorder == "big":
        values.byteswap()
    return values


def missing_pause(reader, target_ms):
    """Return extra frames needed after the voice's own trailing quiet.

    Check 10 ms windows from the end, up to the requested pause. No trimming
    or resampling is involved. Preserve even very quiet syllables in full.
    """
    if not target_ms:
        return 0
    rate = reader.getframerate()
    target = round(rate * target_ms / 1000)
    start = max(0, reader.getnframes() - target)
    pos = reader.tell()
    reader.setpos(start)
    samples = _samples(reader.readframes(target))
    reader.setpos(pos)
    step = max(1, rate // 100)
    quiet = 0
    for stop in range(len(samples), 0, -step):
        block = samples[max(stop - step, 0):stop]
        if sum(x*x for x in block) > len(block) * 180**2:
            break
        quiet += len(block)
    return target - quiet


def _taper(data, fade_in):
    """Bring a nonzero edge to zero in 3 ms to prevent a click."""
    samples = _samples(data)
    if abs(samples[0 if fade_in else -1]) < 64:
        return data
    scale = max(1, len(samples) - 1)
    for i in range(len(samples)):
        idx = i if fade_in else -1 - i
        samples[idx] = round(samples[idx] * i / scale)
    if sys.byteorder == "big":
        samples.byteswap()
    return samples.tobytes()


def pcm_blocks(reader, pause_ms=None):
    """The AAC stream and WAV fallback must use identical joins and frame counts."""
    padding = missing_pause(reader, pause_ms)
    if pause_ms is None:
        while data := reader.readframes(65536):
            yield data
        return
    if (reader.getnchannels(), reader.getsampwidth()) != (1, 2):
        raise ValueError("Speech joins require mono 16-bit PCM")
    frames = reader.getnframes()
    edge = min(round(reader.getframerate() * .003), frames // 2)
    if edge:
        yield _taper(reader.readframes(edge), True)
    while reader.tell() < frames - edge:
        data = reader.readframes(min(65536, frames - edge - reader.tell()))
        if not data:
            raise ValueError("Truncated speech recording")
        yield data
    if edge:
        yield _taper(reader.readframes(edge), False)
    if padding:
        yield bytes(2 * padding)
