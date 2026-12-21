"""Create a portable Czech listening page containing only approved demo recordings.

Use --examples to include the eight matching chaptered editions from the local
listening test. By default the page only contains BookTr's four stock samples.
"""
from __future__ import annotations

import argparse
import array
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
VOICES = [
    ("Gacrux", "Google Chirp 3 HD", "chirp-Gacrux.wav", "Google-Chirp3-Gacrux"),
    ("George", "ElevenLabs Eleven v4 Turbo", "eleven-v4-turbo.wav", "Eleven-v4-Turbo-George"),
    ("George", "ElevenLabs Eleven v4", "eleven-v4.wav", "Eleven-v4-George"),
    ("George", "ElevenLabs Flash v2.5", "eleven-flash.wav", "Eleven-Flash-George"),
]
STORIES = [
    ("Krátká ukázka", "Návrat domů",
     "V září roku 1842 se Klára po sedmi letech vrátila domů. „Počkej,“ řekl otec tiše. „Slyšíš to taky?“ "
     "Za oknem zašustilo listí. Na okamžik se jí zdálo, že na pěšině někdo stojí.", ""),
    ("Místo u stolu", "Ranní dostavník",
     "Za svítání Clara zaslechla kola na kamenné dlažbě. Už od šesti čekala na dostavník z Bathu. "
     "Matka už dvakrát poslala podkoního dolů k bráně.", "Misto-u-stolu"),
    ("Pýcha a předsudek", "Kapitola první",
     "Je všeobecně uznávanou pravdou, že svobodný muž, který má značný majetek, musí toužit "
     "po manželce.", "Pycha-a-predsudek-01"),
]


def clip(path: Path):
    data = path.read_bytes()
    if path.suffix == ".wav":
        mime = "audio/wav"
        with wave.open(io.BytesIO(data)) as w:
            assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 24000)
            audio = w.readframes(w.getnframes())
    else:
        import imageio_ffmpeg
        manifest = json.loads(path.with_suffix(".chapters.json").read_text(encoding="utf-8"))
        if (manifest["audio"] != path.name or hashlib.sha256(data).hexdigest() != manifest["sha256"]):
            raise ValueError(f"Recording does not match its manifest: {path.name}")
        mime = "audio/mp4"
        audio = subprocess.check_output([
            imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-xerror", "-i", str(path),
            "-map", "0:a:0", "-ac", "1", "-ar", "24000", "-f", "s16le", "-"])
    samples = array.array("h", audio)
    if sys.byteorder == "big":
        samples.byteswap()
    # Each bar summarizes an equal time interval of the actual recording.
    levels = []
    for i in range(112):
        block = samples[len(samples)*i//112:len(samples)*(i+1)//112:9]
        levels.append((sum(x*x for x in block) / len(block))**.5)
    reference = max(levels)
    if not reference:
        raise ValueError(f"Silent demo: {path.name}")
    return dict(uri=f"data:{mime};base64," + base64.b64encode(data).decode(),
                seconds=len(samples)/24000, name=path.name,
                levels=[max(3, round(36 * x/reference)) for x in levels])


def build(destination: Path, examples: Path | None = None):
    stories = []
    for tab, title, text, prefix in STORIES:
        if prefix and examples is None:
            continue
        tracks = []
        for narrator, model, sample, edition in VOICES:
            path = (examples / f"{prefix}-{edition}.m4b" if prefix else
                    ROOT / "src" / "booktr" / "assets" / "voices" / sample)
            tracks.append(dict(narrator=narrator, model=model, **clip(path)))
        stories.append(dict(tab=tab, title=title, text=text, tracks=tracks))
    template = Path(__file__).with_name("voice_comparison.html").read_text(encoding="utf-8")
    data = json.dumps(stories, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(template.replace("/*RECORDINGS*/", data), encoding="utf-8")
    print(f"Saved {sum(len(s['tracks']) for s in stories)} recordings to {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "BookTr-Hlasy.html")
    args = parser.parse_args()
    build(args.output, args.examples)
