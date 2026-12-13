"""Offline distribution smoke test: packaged assets, native PDF and M4B tools."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from unittest.mock import patch
from pathlib import Path

from PIL import Image

from .audio.providers import PcmAudio
from .audio import run_saved, run_source
from .config import Config
from .engine import Engine
from .engine.typeset import run as typeset
from .state import Job


def _configuration_self_test(directory: Path) -> None:
    """Exercise the packaged loader in isolation from every real account."""
    from . import config
    from .credentials import OPENAI, ReaderKeys, native_vault
    if sys.platform in ("win32", "darwin"):
        assert native_vault().priority > 0, "Missing native credential backend"

    private_dir = directory / 'private-config'
    private_dir.mkdir()
    config_file = private_dir / 'config.json'
    config_file.write_text(json.dumps({'openai_api_key': 'json-selftest-value', 'font_size': 16}),
                           encoding='utf-8')
    synthetic = {'OPENAI_API_KEY': 'dotenv-selftest-openai', 'GOOGLE_API_KEY': 'dotenv-selftest-google',
                 'ELEVENLABS_API_KEY': 'dotenv-selftest-eleven', 'ELEVENLABS_VOICE_ID': 'selftest-narrator'}
    (private_dir / '.env').write_text(''.join(f'{key}={value}\n' for key, value in synthetic.items()),
                                    encoding='utf-8')
    environment = {'BOOKTR_CONFIG_FILE': str(config_file)}
    # mock restores the original environment and app-folder function even when
    # an assertion fails. Only synthetic files are opened during this scope.
    with patch.dict(os.environ, environment, clear=True), patch.object(config, 'app_dir', return_value=private_dir):
        loaded = config.load_config()
        assert loaded.openai_api_key == synthetic['OPENAI_API_KEY'], 'Private dotenv did not load'
        assert loaded.google_api_key == synthetic['GOOGLE_API_KEY'], 'Google dotenv credential did not load'
        assert loaded.elevenlabs_api_key == synthetic['ELEVENLABS_API_KEY'], 'ElevenLabs dotenv credential did not load'
        assert loaded.elevenlabs_voice_id == synthetic['ELEVENLABS_VOICE_ID']
        assert loaded.font_size == 16, 'Private JSON reader settings changed'
        assert dict(os.environ) == environment, 'Configuration mutated the process environment'
        assert all(value not in repr(loaded) for key, value in synthetic.items() if key.endswith('_API_KEY'))
        with patch("booktr.credentials.native_vault") as factory:
            vault = factory.return_value
            vault.get_password.return_value = None
            keys = ReaderKeys()
            keys.put(OPENAI, "temporary-test-data", remember=False)
            vault.set_password.assert_not_called()
            assert keys.apply(loaded).openai_api_key == "temporary-test-data"
            keys.put(OPENAI, "desktop-test-data", remember=True)
            vault.set_password.assert_called_once()
            assert keys.apply(loaded).openai_api_key == "desktop-test-data"
            keys.forget(OPENAI)
            vault.delete_password.assert_called_once()
            assert keys.apply(loaded).openai_api_key == synthetic["OPENAI_API_KEY"]


def _translation_self_test(directory: Path) -> None:
    """Run PDF extraction through publication via the real SDK, entirely offline."""
    import httpx
    import typst
    from openai import OpenAI
    from .api import ApiClient

    source = directory / "The Station.pdf"
    source.write_bytes(typst.compile(
        b"The last train had already left when Nora reached the station."))
    job = Job.from_pdf(source, base_dir=directory / "translations")
    cfg = Config(openai_api_key="offline-test", output_dir=str(directory), reasoning_effort="low")
    calls = []

    def respond(request):
        payload = json.loads(request.content)
        tag = payload["messages"][0]["content"].split("]", 1)[0][1:]
        calls.append(tag)
        if tag == "LANG":
            answer = "en"
        elif tag == "TRANSLATE":
            assert payload["model"] == cfg.model_draft
            assert payload["reasoning_effort"] == "none"
            keys = payload["response_format"]["json_schema"]["schema"]["required"]
            assert set(keys) == {"book-title", "ch01-p001"}
            answer = json.dumps({"book-title": "Nádraží", "ch01-p001": "Když Nora dorazila, vlak byl pryč."})
        elif tag == "REVIEW":
            assert payload["model"] == cfg.model_review
            assert payload["reasoning_effort"] == "low"
            answer = json.dumps({"ch01-p001": "Když Nora dorazila na nádraží, poslední vlak už odjel."})
        else:
            raise AssertionError("Unexpected translation request")
        return httpx.Response(200, json={
            "id": "offline", "object": "chat.completion", "created": 1, "model": payload["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": answer}}],
        })

    client = ApiClient(cfg)
    with OpenAI(api_key=cfg.openai_api_key, base_url="https://offline.invalid/v1",
                http_client=httpx.Client(transport=httpx.MockTransport(respond))) as sdk:
        client._client = sdk
        engine = Engine(job, client, cfg)
        assert engine.run().stat().st_size > 1000
        assert "poslední vlak" in job.read_json("final.json")["ch01-p001"]
        assert sum(row["calls"] for row in job.read_json("usage.json")["by_stage"]) == 3
        assert engine.run().is_file()
        assert calls == ["LANG", "TRANSLATE", "REVIEW"]
        assert job.read_json("usage.json")["estimated_usd"] == 0


def _windows_self_test() -> None:
    """Load the packaged desktop on a Windows machine."""
    import tkinter
    import winsound
    assert callable(winsound.PlaySound)

    root = tkinter.Tk()
    root.withdraw()
    root.update_idletasks()
    root.destroy()


def _speech_self_test():
    """Replay actual provider samples through both wire formats without billing."""
    import base64
    import httpx
    from .audio.previews import preview_path, SAMPLES
    from .audio.providers import make_provider

    for mode in SAMPLES:
        cfg = Config(voice_mode=mode, google_api_key="test", elevenlabs_api_key="test")
        wav = preview_path(cfg, mode).read_bytes()
        expected = PcmAudio.from_wav(wav)
        assert (expected.channels, expected.sample_width, expected.sample_rate) == (1, 2, 24000)
        assert len(expected.frames) > 24000 * 2 * 10 and any(expected.frames)

        def respond(request):
            body = json.loads(request.content)
            if mode in ("normal", "charon"):
                assert body["voice"]["languageCode"] == "cs-CZ"
                assert body["voice"]["name"] == provider.voice
                return httpx.Response(200, json={"audioContent": base64.b64encode(wav).decode("ascii")})
            assert body["language_code"] == "cs" and body["model_id"] == provider.model
            return httpx.Response(200, content=expected.frames)

        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            provider = make_provider(cfg, client=client)
            assert provider.synthesize("Ukázka čtení.") == expected


def run() -> Path:
    import customtkinter  # Packaging must carry both theme and font resources.
    assert customtkinter.ThemeManager.theme
    if sys.platform == "win32":
        _windows_self_test()
    directory = Path(tempfile.mkdtemp(prefix='booktr-selftest-'))
    _configuration_self_test(directory)
    _translation_self_test(directory)
    _speech_self_test()
    job = Job(directory / 'job')
    job.set_progress(title='Kontrola BookTr')
    assets = job.dir / 'assets'
    assets.mkdir()
    Image.new('RGB', (200, 300), '#27664d').save(assets / 'cover.png')
    Image.new('RGB', (120, 80), '#bda66d').save(assets / 'figure.png')
    book = {'title':'Kontrola BookTr','source_lang':'cs','chapters':[
        {'id':'ch01','heading':'První kapitola','paragraphs':[
            {'id':'ch01-p001','text':'Česká kniha s poznámkou[[FN:fn-001]].'}]}],
        'footnotes':[{'id':'fn-001','label':'1','text':'Původní poznámka autora.','source_page':2}],
        'cover':{'id':'cover','path':'assets/cover.png','source_page':1},
        'images':[{'id':'figure','path':'assets/figure.png','source_page':2,'after_paragraph':'ch01-p001'}]}
    final = {'book-title':book['title'],'ch01-h000':'První kapitola',
             'ch01-p001':book['chapters'][0]['paragraphs'][0]['text'], 'fn-001':'Původní poznámka autora.'}
    job.write_json('book.json',book)
    job.write_json('final.json',final)
    cfg=Config(output_dir=str(directory))
    pdf=typeset(Engine(job, None, cfg))
    assert pdf.stat().st_size > 1000
    job.set_progress(output=str(pdf), status='done')
    original_text=(job.dir / 'final.json').read_bytes()
    class FixtureVoice:
        identity = {'provider':'encoding-self-test','sample_rate':24000}
        max_chars, max_bytes = 1800, None
        def validate(self):
            pass
        def synthesize(self,*args,**kwargs):
            return PcmAudio(b'\x00\x00' * 24000)
        def close(self):
            pass
    audio=run_saved(job,cfg,provider=FixtureVoice())
    assert audio.suffix == '.m4b', 'Bundled FFmpeg did not create M4B'
    assert audio.stat().st_size > 100
    from .audio.player import listening_page
    page = listening_page(audio, directory=directory)
    assert audio.resolve().as_uri() in page.read_text(encoding="utf-8")
    assert job.progress()['output'] == str(pdf)
    assert (job.dir / 'final.json').read_bytes() == original_text
    imported=Job.from_pdf(pdf, base_dir=directory / 'narration')
    imported.set_progress(audio_source_kind='czech_pdf')
    imported_audio=run_source(imported,cfg,provider=FixtureVoice())
    assert imported_audio.suffix == '.m4b' and imported_audio.stat().st_size > 100
    assert imported.read_json('book.json')['source_lang'] == 'cs'
    assert not cfg.openai_api_key  # Native PDF narration works without translation credentials.
    print(f'BookTr offline self-test passed: {directory}', flush=True)
    return directory
