"""Real desktop widget smoke checks; skip CI machines without a display."""
import json
import tkinter

import pytest

import booktr.gui as gui
from booktr import config as settings


@pytest.mark.parametrize("size,is_link", [(25_000_000, False), (25_000_001, True)])
def test_email_switches_by_actual_size(tmp_path, monkeypatch, size, is_link):
    from unittest.mock import Mock
    from booktr.audio import sharing

    path = tmp_path / "Audiokniha.m4b"
    with path.open("wb") as stream:
        stream.truncate(size)
    window = Mock()
    attachment = Mock()
    monkeypatch.setattr(sharing, "compose_audio", attachment)
    gui.App.email_audio(window, path)
    assert window.share_link.called == is_link
    assert attachment.called != is_link


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr('booktr.credentials.native_vault', lambda: None)
    monkeypatch.setattr(settings, 'app_dir', lambda: tmp_path)
    path = tmp_path / 'config.json'
    path.write_text(json.dumps({'openai_api_key': 'test'}))
    monkeypatch.setenv('BOOKTR_CONFIG_FILE', str(path))
    monkeypatch.setattr(gui, 'list_unfinished', lambda: [])
    monkeypatch.setattr(gui, 'list_ready_books', lambda: [], raising=False)
    try:
        window = gui.App()
    except tkinter.TclError:
        pytest.skip('No Tk display available')
    window.update()
    yield window
    window.destroy()
    import gc
    gc.collect()  # Release Tk objects on the test UI thread.


def widgets(root):
    for child in root.winfo_children():
        yield child
        yield from widgets(child)


def test_main_actions_are_readable_and_fit_small_window(app):
    app.geometry('780x580')
    app.update()
    buttons = [w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)]
    assert {w.cget('text') for w in buttons} == {'Klíče API', 'Nastavení', 'Přeložit knihu', 'Audiokniha'}
    for button in buttons:
        assert button.winfo_height() >= 44
        assert button.winfo_rooty() + button.winfo_height() <= app.winfo_rooty() + app.winfo_height()


def test_reader_can_save_settings_without_touching_provider_keys(app, tmp_path):
    gui.show_settings(app)
    app.update()
    window = app.settings_window
    controls = list(widgets(window))
    selector = next(w for w in controls if isinstance(w, gui.ctk.CTkSlider))
    assert (selector.cget('from_'), selector.cget('to'), selector.cget('number_of_steps')) == (10, 20, 100)
    selector.set(10.7)
    advanced = next(w for w in controls if isinstance(w, gui.ctk.CTkRadioButton) and w.cget('value') == 'advanced')
    advanced.invoke()
    save = next(w for w in controls if isinstance(w, gui.ctk.CTkButton) and w.cget('text') == 'Uložit nastavení')
    save.invoke()
    assert app.config_obj.font_size == 10.7
    assert app.config_obj.voice_mode == 'advanced'
    assert json.loads((tmp_path / 'preferences.json').read_text())['font_size'] == 10.7
    assert json.loads((tmp_path / 'config.json').read_text()) == {'openai_api_key': 'test'}


def _saved_translation(tmp_path):
    from booktr.state import Job
    job = Job(tmp_path / 'saved-book')
    job.set_progress(title='Příběh', status='done', output_mode='pdf',
                     output=str(tmp_path / 'Příběh.pdf'))
    job.write_json('book.json', {'title': 'Story', 'source_lang': 'en', 'chapters': [
        {'id': 'ch01', 'heading': 'Chapter 1', 'paragraphs': [
            {'id': 'ch01-p001', 'text': 'The story begins.'}]}]})
    job.write_json('final.json', {'book-title': 'Příběh', 'ch01-h000': 'Kapitola 1',
                                  'ch01-p001': 'Příběh začíná.'})
    return job


def _use_local_narrator(tmp_path, monkeypatch):
    from test_audio import FakeProvider
    provider = FakeProvider()
    provider.identity = {"provider": "google", "model": "chirp3-hd", "voice": "test", "rate": 24000}
    monkeypatch.setattr('booktr.audio.service.make_provider', lambda *a, **kw: provider)
    monkeypatch.setattr('booktr.audio.service.find_ffmpeg', lambda: None)
    (tmp_path / 'config.json').write_text(json.dumps({'openai_api_key': '', 'output_dir': str(tmp_path)}))

    def forbidden(*a, **kw):
        raise AssertionError('saved Czech narration must never create a translation engine')
    monkeypatch.setattr(gui, 'ApiClient', forbidden)
    monkeypatch.setattr(gui, 'Engine', forbidden)
    return provider


def _confirm_voice(app, mode="normal"):
    import time
    deadline = time.monotonic() + 5
    while app.pending_estimates and time.monotonic() < deadline:
        app.update()
        time.sleep(.01)
    assert not app.pending_estimates
    controls = list(widgets(app.frame))
    choices = [w for w in controls if isinstance(w, gui.ctk.CTkRadioButton)]
    assert len(choices) == 4
    next(w for w in choices if w.cget("value") == mode).invoke()
    button = next(w for w in controls if isinstance(w, gui.ctk.CTkButton)
                  and w.cget("text").startswith("Namluvit · "))
    assert "Kč" in button.cget("text")
    button.invoke()


def _finish_audio(app):
    app.worker.join(timeout=5)
    assert not app.worker.is_alive()
    app.poll_queue()
    app.update()
    assert not app.busy


def test_finished_pdf_can_be_narrated_without_openai_or_translation(app, tmp_path, monkeypatch):
    job = _saved_translation(tmp_path)
    final_before = (job.dir / 'final.json').read_bytes()
    provider = _use_local_narrator(tmp_path, monkeypatch)
    app.current_job = job
    app.mode = 'pdf'
    app.show_done(tmp_path / 'Příběh.pdf')
    button = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
                  and w.cget('text') == 'Vytvořit audioknihu')
    button.invoke()
    _confirm_voice(app)
    _finish_audio(app)
    assert app.output_path.suffix == '.wav' and app.output_path.is_file()
    assert app.pdf_path == tmp_path / 'Příběh.pdf'
    assert (job.dir / 'final.json').read_bytes() == final_before
    assert job.progress()['output_mode'] == 'audio_saved'
    assert 'Příběh začíná.' in ' '.join(provider.calls)
    assert 'The story begins.' not in ' '.join(provider.calls)


def test_main_audiobook_action_reopens_saved_czech_book(app, tmp_path, monkeypatch):
    job = _saved_translation(tmp_path)
    _use_local_narrator(tmp_path, monkeypatch)
    monkeypatch.setattr(gui, 'list_ready_books', lambda: [job])
    monkeypatch.setattr(gui.filedialog, 'askopenfilename', lambda **kw: '')
    app.geometry('780x580')
    audio = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
                 and w.cget('text') == 'Audiokniha')
    audio.invoke()
    app.update()
    buttons = [w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)]
    select = next(w for w in buttons if w.cget('text') == 'Namluvit')
    assert any(w.cget('text') == 'Vybrat české PDF nebo text' for w in buttons)
    for button in buttons:
        assert button.winfo_rooty() + button.winfo_height() <= app.winfo_rooty() + app.winfo_height()
    select.invoke()
    _confirm_voice(app)
    _finish_audio(app)
    assert app.current_job.dir == job.dir
    assert app.output_path.is_file()
    assert app.pdf_path == tmp_path / 'Příběh.pdf'


def test_imported_pdf_reopened_from_library_keeps_matching_reading_copy(app, tmp_path, monkeypatch):
    import typst
    from booktr.audio import prepare_source
    from booktr.config import Config
    from booktr.state import Job
    template = tmp_path / 'native.typ'
    template.write_text('#set text(font: "Arial")\n= Kapitola 1\nČeská řeka teče klidně.')
    original_pdf = tmp_path / 'Řeka.pdf'
    original_pdf.write_bytes(typst.compile(str(template)))
    job = Job.from_pdf(original_pdf, base_dir=tmp_path / 'narration')
    job.set_progress(audio_source_kind='czech_pdf', source_display_path=str(original_pdf))
    prepare_source(job, Config(output_dir=str(tmp_path)))
    original_pdf.unlink()  # The saved reading copy must still pair with the audio.
    _use_local_narrator(tmp_path, monkeypatch)
    app.start_job(job, 'audio_saved')
    _finish_audio(app)
    assert app.pdf_path == job.source_pdf and app.pdf_path.is_file()
    assert any(isinstance(w, gui.ctk.CTkButton) and w.cget('text') == 'Otevřít také PDF'
               for w in widgets(app.frame))


def test_finished_text_audiobook_does_not_offer_to_create_it_again(app, tmp_path):
    app.current_job = _saved_translation(tmp_path)
    app.mode = 'audio_only'
    app.pdf_path = None
    app.show_done(tmp_path / 'Příběh.wav')
    buttons = {w.cget('text') for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)}
    assert 'Přehrát audioknihu' in buttons
    assert 'Na USB do auta' in buttons
    assert 'Vytvořit audioknihu' not in buttons


def test_car_export_to_detected_drive(app, tmp_path, monkeypatch):
    import time
    import wave
    from booktr import gui_usb
    from booktr.audio.encoding import find_ffmpeg
    if not find_ffmpeg():
        pytest.skip("FFmpeg unavailable")
    drive = tmp_path / 'USB'
    drive.mkdir()
    monkeypatch.setattr(gui_usb, 'removable_drives', lambda: [drive])
    source = tmp_path / 'Příběh.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 24000, 0, 'NONE', ''))
        stream.writeframes(b'\x00\x10' * 24000)
    app.mode = 'audio_only'
    app.show_done(source)
    app.update()

    def button(root, prefix):
        return next(w for w in widgets(root) if isinstance(w, gui.ctk.CTkButton)
                    and w.cget('text').startswith(prefix))

    button(app.frame, 'Na USB do auta').invoke()
    app.update()
    dialog = app.grab_current()
    button(dialog, 'Uložit na disk').invoke()
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        app.update()
        if any(isinstance(w, gui.ctk.CTkLabel) and 'bezpečně vysuňte' in w.cget('text')
               for w in widgets(dialog)):
            break
        time.sleep(.025)
    else:
        pytest.fail('USB export did not show safe removal instructions')
    assert (drive / 'Příběh' / '001.mp3').stat().st_size > 100
    button(dialog, 'Zavřít').invoke()


def test_combined_job_retries_only_audio_after_pdf_is_finished(app, tmp_path, monkeypatch):
    from test_audio import FakeProvider
    from booktr.errors import BookTrError
    job = _saved_translation(tmp_path)
    pdf = tmp_path / 'Příběh.pdf'

    def completed_translation(engine):
        engine.job.set_progress(status='done', output=str(pdf))
        return pdf

    class FailedSpeech(FakeProvider):
        identity = {"provider": "google", "model": "chirp3-hd", "voice": "test", "rate": 24000}
        def synthesize(self, *args, **kwargs):
            raise BookTrError('auth', 'speech unavailable')

    monkeypatch.setattr(gui.Engine, 'run', completed_translation)
    monkeypatch.setattr('booktr.audio.providers.make_provider', lambda *a, **kw: FailedSpeech())
    monkeypatch.setattr('booktr.audio.service.make_provider', lambda *a, **kw: FailedSpeech())
    app.start_job(job, 'audio')
    _finish_audio(app)
    assert job.progress()['output_mode'] == 'audio_saved'
    assert app.mode == 'audio_saved'
    assert not job.exists('audio-usage.json')
    _confirm_voice(app)
    _finish_audio(app)
    _use_local_narrator(tmp_path, monkeypatch)
    app.retry()
    _finish_audio(app)
    assert app.output_path.is_file() and app.output_path.suffix == '.wav'
    assert app.pdf_path == pdf


def test_missing_key_can_start_translation_without_writing_secrets(app, tmp_path, monkeypatch):
    from booktr.state import Job
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("BOOKTR_ENV_FILE", str(tmp_path / "absent.env"))
    path = tmp_path / "config.json"
    path.write_text("{}")
    job = Job(tmp_path / "new-book")
    seen = []

    def translate(engine):
        seen.append(engine.config.openai_api_key)
        return tmp_path / "translated.pdf"

    monkeypatch.setattr(gui.Engine, "run", translate)
    app.start_job(job, "pdf")
    app.update()
    assert not app.busy
    entry = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkEntry))
    assert entry.cget("show")
    entry.insert(0, "session-secret")
    app.focus_set()
    app.update()
    assert entry.cget("show")
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Pokračovat v překladu").invoke()
    _finish_audio(app)
    assert seen == ["session-secret"]
    assert path.read_text() == "{}"
    assert "session-secret" not in (job.dir / "progress.json").read_text()


def test_pdf_summary_shows_the_cost_of_this_run_and_fits_the_small_window(app, tmp_path):
    app.geometry("780x580")
    job = _saved_translation(tmp_path)
    job.write_json("publication.json", {"pages": 260, "images": 33, "footnotes": 10})
    job.write_json("usage.json", {"elapsed_seconds": 30.4, "estimated_usd": .2577, "by_stage": [{"calls": 4}]})
    app.current_job = job
    app.mode = "pdf"
    app.show_done(tmp_path / "Příběh.pdf")
    app.update()
    labels = [w.cget("text") for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkLabel)]
    assert any("260 stran" in s and "33 obrázků" in s and "10 poznámek" in s and "5,90 Kč" in s for s in labels)
    for w in widgets(app.frame):
        if isinstance(w, gui.ctk.CTkButton):
            assert w.winfo_height() >= 44
            assert w.winfo_rooty() + w.winfo_height() <= app.winfo_rooty() + app.winfo_height()
    job.write_json("usage.json", {"estimated_usd": 0, "by_stage": []})
    assert "Bez nových volání API" in gui.completion_summary(job)


def test_api_voice_samples_are_stoppable_without_requests_or_a_setting_change(app, monkeypatch, tmp_path):
    from booktr.audio import previews
    from booktr.audio.providers import HttpProvider
    monkeypatch.setattr(HttpProvider, "_request", lambda *a, **kw: pytest.fail("billed for preview"))
    played = []

    def play(self, path):
        assert path.is_file()
        played.append(path.name)
        return 10000

    monkeypatch.setattr(previews.PreviewPlayer, "play", play)
    monkeypatch.setattr(previews.PreviewPlayer, "stop", lambda self: played.append("stopped"))
    gui.show_settings(app)
    app.update()
    controls = list(widgets(app.settings_window))
    choices = [w for w in controls if isinstance(w, gui.ctk.CTkRadioButton)]
    assert {w.cget("value") for w in choices} == {"normal", "turbo", "advanced", "flash"}
    buttons = [w for w in controls if isinstance(w, gui.ctk.CTkButton) and w.cget("text") == "Poslechnout"]
    assert len(buttons) == 4
    for idx, button in enumerate(buttons):
        button.invoke()
        assert button.cget("text") == "Zastavit"
        assert all(b.cget("text") == "Poslechnout" for b in buttons if b is not button)
        assert app.config_obj.voice_mode == "normal"
    buttons[-1].invoke()
    assert [item for item in played if item != "stopped"] == list(previews.SAMPLES.values())
    assert played[-1] == "stopped"
    next(w for w in choices if w.cget("value") == "flash").invoke()
    next(w for w in controls if isinstance(w, gui.ctk.CTkButton) and w.cget("text") == "Uložit nastavení").invoke()
    assert app.config_obj.voice_mode == "flash"
    app.show_voices(_saved_translation(tmp_path))
    app.update()
    assert app.book_voice.get() == "flash"


def test_audio_progress_stays_below_complete_during_final_encoding(app):
    import time
    app.mode = "audio_saved"
    app.started_at = time.monotonic()
    app.show_progress("Kniha")
    app.update_progress("audio", 10, 10)
    assert .50 < app.progress_bar.get() < 1
    app.update_progress("encode", 50, 100)
    assert "50 %" in app.stage_label.cget("text") and .70 < app.progress_bar.get() < 1
    app.update_progress("encode", 100, 100)
    assert app.progress_bar.get() == 1


def test_high_dpi_geometry_reserves_room_for_windows_taskbar():
    from types import SimpleNamespace
    calls = []
    window = SimpleNamespace(
        _get_window_scaling=lambda: 1.5, winfo_screenwidth=lambda: 1366, winfo_screenheight=lambda: 768,
        minsize=lambda *args: calls.append(args), geometry=lambda value: calls.append(value))
    width, height = gui.fit_window(window, (900, 660), (780, 580))
    assert width * 1.5 < 1366 and height * 1.5 <= 768 - 80
    assert calls[0][1] <= height and calls[1] == f"{width}x{height}+24+30"


def test_4k_desktop_at_250_percent_opens_full_size():
    from types import SimpleNamespace
    geometry = []
    window = SimpleNamespace(
        _get_window_scaling=lambda: 2.5, winfo_screenwidth=lambda: 3840, winfo_screenheight=lambda: 2160,
        minsize=lambda *args: None, geometry=geometry.append)
    assert gui.fit_window(window, (1060, 710), (780, 580)) == (1060, 710)
    assert geometry == ["1060x710+595+138"]


def test_paid_voice_failure_never_substitutes_a_voice_or_retries_unasked(app, tmp_path, monkeypatch):
    from booktr.errors import BookTrError
    app.current_job = _saved_translation(tmp_path)
    app.mode = "audio_saved"
    started = []
    monkeypatch.setattr(app, "start_job", lambda j, mode, voice_mode: started.append((j, mode, voice_mode)))
    app.show_error(BookTrError("audio_payment"))
    button = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
                  and w.cget("text") == "Vybrat jiný hlas")
    button.invoke()
    app.update()
    assert not started
    _confirm_voice(app, "flash")
    assert started == [(app.current_job, "audio_saved", "flash")]
    assert app.config_obj.voice_mode == "normal"


@pytest.mark.parametrize("mode, field", [("normal", "google_api_key"), ("flash", "elevenlabs_api_key")])
def test_voice_credentials_use_masked_session_field_without_touching_settings(app, tmp_path, monkeypatch, mode, field):
    from booktr.errors import BookTrError
    app.current_job = _saved_translation(tmp_path)
    app.mode = "audio_saved"
    app.config_obj.voice_mode = mode
    calls = []
    monkeypatch.setattr(app, "retry", lambda: calls.append(True))
    app.show_error(BookTrError("auth", "Speech service returned HTTP 401"))
    app.update()
    entry = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkEntry))
    assert entry.cget("show")
    entry.insert(0, "synthetic-secret")
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Pokračovat v namluvení").invoke()
    assert calls and app.keys.session == {field: "synthetic-secret"}
    assert "synthetic-secret" not in (tmp_path / "config.json").read_text()
    assert not (tmp_path / "preferences.json").exists()


def test_audio_library_shows_remaining_estimate_without_starting_narration(app, tmp_path, monkeypatch):
    import time
    from booktr.audio.providers import HttpProvider
    monkeypatch.setattr(HttpProvider, "_request", lambda *a, **k: pytest.fail("network access"))
    saved = _saved_translation(tmp_path)
    monkeypatch.setattr(gui, "list_ready_books", lambda: [saved])
    app.show_audio_sources()
    app.update()
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Namluvit").invoke()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        app.update()
        if any("Kč" in w.cget("text") for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkLabel)):
            break
        time.sleep(.01)
    else:
        pytest.fail("missing estimate")
    assert not app.busy and not saved.exists("audio-usage.json")


def test_missing_voice_key_allows_changing_voice_without_losing_book_or_billing(app, tmp_path, monkeypatch):
    app.current_job = job = _saved_translation(tmp_path)
    app.mode = 'audio_saved'
    requests = []
    monkeypatch.setattr(app, 'start_job', lambda *a, voice_mode: requests.append((*a, voice_mode)))
    app.show_key_entry(speech=True)
    def click(root, label):
        next(w for w in widgets(root) if isinstance(w, gui.ctk.CTkButton) and w.cget('text') == label).invoke()
        app.update()
    click(app.frame, 'Vybrat jiný hlas')
    assert not requests and app.current_job is job
    _confirm_voice(app, 'flash')
    assert requests == [(job, 'audio_saved', 'flash')]


@pytest.mark.parametrize('mode', ['audio_only', 'audio'])
def test_translation_or_scan_auth_in_audio_flow_requests_the_openai_key(app, tmp_path, mode):
    from booktr.errors import BookTrError
    app.current_job = _saved_translation(tmp_path)
    app.mode = mode
    app.show_error(BookTrError('auth', 'Translation authentication failed'))
    assert any('OpenAI' in w.cget('text') for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkLabel))
    assert any(w.cget('show') for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkEntry))


def test_playback_in_library_uses_recorded_voice_without_new_job(app, tmp_path, monkeypatch):
    from booktr.audio import player
    from booktr.audio.providers import HttpProvider
    from test_audio_player import _edition, _model
    job = _saved_translation(tmp_path)
    file, _ = _edition(job, tmp_path)
    app.config_obj.output_dir = str(tmp_path)
    app.config_obj.voice_mode = "normal"
    calls = []
    monkeypatch.setattr(gui, "list_ready_books", lambda: [job])
    monkeypatch.setattr(player, "app_dir", lambda: tmp_path / "private")
    monkeypatch.setattr(HttpProvider, "_request", lambda *a, **kw: pytest.fail("billed for playback"))
    monkeypatch.setattr(app, "start_job", lambda *a: pytest.fail("started a synthesis job"))
    monkeypatch.setattr(app, "open_path", calls.append)
    before = job.progress()
    app.show_audio_sources()
    app.update()
    assert any("ElevenLabs Flash" in w.cget("text") for w in widgets(app.frame)
               if isinstance(w, gui.ctk.CTkLabel))
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Přehrát").invoke()
    assert len(calls) == 1 and _model(calls[0])["src"] == file.resolve().as_uri()
    assert job.progress() == before and app.config_obj.voice_mode == "normal"


def test_repeated_settings_dialogs_reuse_tk_state_and_remove_widget_traces(app):
    size = app.settings_size
    voice = app.settings_voice
    for _ in range(3):
        gui.show_settings(app)
        app.update()
        assert app.settings_size is size and app.settings_voice is voice
        assert voice.get() == app.config_obj.voice_mode and int(size.get()) == app.config_obj.font_size
        voice.set("turbo")
        size.set(11.3)
        next(w for w in widgets(app.settings_window) if isinstance(w, gui.ctk.CTkButton)
             and w.cget("text") == "Zpět").invoke()
        app.update()
        assert not voice.trace_info() and not size.trace_info()
        assert app.config_obj.voice_mode == "normal" and app.config_obj.font_size == 14


def test_leaving_library_discards_late_estimate_without_touching_destroyed_widgets(app, tmp_path, monkeypatch):
    import threading
    import booktr.audio
    job = _saved_translation(tmp_path)
    started, finish = threading.Event(), threading.Event()
    def block(*args):
        started.set()
        assert finish.wait(5)
        return {"new_requests": 0}
    monkeypatch.setattr(booktr.audio, "estimate_saved", block)
    monkeypatch.setattr(gui, "list_ready_books", lambda: [job])
    app.show_audio_sources()
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Namluvit").invoke()
    try:
        assert started.wait(2) and len(app.pending_estimates) == 1
        app.show_start()
        assert not app.pending_estimates
    finally:
        finish.set()
    event = app.queue.get(timeout=2)
    assert event[0] == "estimate" and not hasattr(event[1], "winfo_exists")
    app.handle_event(event)


def test_selecting_a_renamed_published_pdf_keeps_the_original_translation_job(app, tmp_path, monkeypatch):
    from booktr.engine import Engine, typeset
    from booktr.state import Job
    from test_audio_sources import translated_source
    root = tmp_path / "jobs"
    job = Job(root / ("3" * 40))
    translated_source(job)
    app.config_obj.output_dir = str(tmp_path)
    pdf = typeset.run(Engine(job, None, app.config_obj))
    renamed = tmp_path / "Kopie pro čtenáře.pdf"
    renamed.write_bytes(pdf.read_bytes())
    called = []
    monkeypatch.setattr(gui, "jobs_base_dir", lambda: root)
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: str(renamed))
    monkeypatch.setattr(app, "show_voices", lambda selected: called.append(selected.dir))
    app.pick_czech_book()
    assert called == [job.dir] and app.pdf_path == renamed
    assert not (root / "narration").exists()


def test_manage_keys_mask_save_verify_remove_without_a_book(app, tmp_path, monkeypatch):
    import time
    from booktr import credentials, gui_keys
    from test_credentials import MemoryVault

    vault = MemoryVault()
    monkeypatch.setattr(credentials, 'native_vault', lambda: vault)
    app.keys = credentials.ReaderKeys()
    calls = []
    monkeypatch.setattr(gui_keys, 'check_connection',
                        lambda field, key, cfg: (calls.append((field, key)) is None, "Spojení funguje"))
    monkeypatch.setattr(gui_keys.messagebox, 'askyesno', lambda *a, **kw: True)
    links = []
    monkeypatch.setattr(gui_keys.webbrowser, "open", lambda url: links.append(url) is None)

    def click(root, label):
        b = next(w for w in widgets(root) if isinstance(w, gui.ctk.CTkButton) and w.cget('text') == label)
        b.invoke()
        app.update()

    click(app.frame, 'Klíče API')
    w = app.key_window
    for field, name in credentials.NAMES.items():
        click(w, name)
        click(w, 'Získat klíč')
        assert links[-1] == credentials.KEY_PAGES[field]
        entry = next(c for c in widgets(w) if isinstance(c, gui.ctk.CTkEntry))
        assert entry.cget("show") and not entry.get()
        entry.insert(0, 'private-value')
        click(w, 'Ověřit')
        deadline = time.monotonic() + 3
        while not any(isinstance(c, gui.ctk.CTkLabel) and c.cget("text").startswith("Spojení funguje") for c in widgets(w)):
            assert time.monotonic() < deadline
            app.update()
            time.sleep(.01)
        assert calls[-1] == (field, 'private-value') and not app.busy
        assert field not in app.keys.saved
        click(w, 'Uložit klíč')
        assert not entry.get() and credentials.ReaderKeys().saved[field] == 'private-value'
        click(w, 'Zapomenout')
        assert not credentials.ReaderKeys().saved
    click(w, "Hotovo")
    assert not app.busy and not app.worker
    assert all(b'private-value' not in p.read_bytes() for p in tmp_path.rglob('*') if p.is_file())


def test_remember_at_first_prompt_resumes_the_same_book(app, tmp_path, monkeypatch):
    from booktr import credentials
    from test_credentials import MemoryVault
    from booktr.state import Job

    vault = MemoryVault()
    monkeypatch.setattr(credentials, "native_vault", lambda: vault)
    app.keys = credentials.ReaderKeys()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("BOOKTR_ENV_FILE", str(tmp_path / "absent.env"))
    (tmp_path / "config.json").write_text("{}")
    job = Job(tmp_path / "fresh")
    seen = []
    def translate(engine):
        seen.append((engine.job.dir, engine.config.openai_api_key))
        return tmp_path / 'translated.pdf'
    monkeypatch.setattr(gui.Engine, "run", translate)
    app.start_job(job, "pdf")
    app.update()
    entry = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkEntry))
    check = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkCheckBox))
    assert not check.get()
    check.select()
    entry.insert(0, "temporary-value")
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Pokračovat v překladu").invoke()
    _finish_audio(app)
    assert seen == [(job.dir, "temporary-value")]
    assert credentials.ReaderKeys().saved[credentials.OPENAI] == "temporary-value"
    assert (tmp_path / "config.json").read_text() == "{}"
    assert "temporary-value" not in (job.dir / "progress.json").read_text()


def test_error_details_survive_restart_and_retry_without_credentials(app, tmp_path, monkeypatch, caplog):
    from booktr.errors import BookTrError
    from booktr.state import Job

    job = Job(tmp_path / 'recovery')
    job.write_json("book.json", {"source_lang": "unknown"})
    (tmp_path / 'config.json').write_text('{}')
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    calls = []

    def fail_once(engine):
        calls.append(engine.job.dir)
        if len(calls) == 1:
            job.set_progress(stage="translate", cur=19, tot=20)
            err = BookTrError("validation", "Untranslated or incomplete prose in ['ch03-p017'] secret-book-text")
            err.chunk = "ch03-2-" + "0" * 24
            raise err
        return tmp_path / 'done.pdf'

    def click(label):
        next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
             and w.cget("text") == label).invoke()
        app.update()

    monkeypatch.setattr(gui.Engine, "run", fail_once)
    app.start_job(job, "pdf")
    _finish_audio(app)
    report = job.progress()["last_error"]
    assert "ch03-p017" in report and "ch03-2" in report and "19/20" in report
    assert "secret-book-text" not in report + caplog.text
    click("Podrobnosti")
    box = next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkTextbox))
    assert report in box.get("1.0", "end")
    click("Zpět")
    app.show_resume(job)
    click("Podrobnosti")
    click("Zpět")
    click("Pokračovat")
    _finish_audio(app)
    assert calls == [job.dir, job.dir]
    assert not job.progress().get("last_error")


def test_diagnostics_show_page_and_status_without_provider_body():
    from booktr.errors import BookTrError, diagnostic
    error = BookTrError("network", "HTTP 503 Authorization: Bearer private-key")
    error.chunk = "p0012"
    report = diagnostic(error, {"stage": "ingest", "cur": 5, "tot": 23})
    assert "HTTP 503" in report and "Strana PDF: 13" in report
    assert "private-key" not in report

def test_completed_pdf_exposes_page_report_beside_open_button(app, tmp_path, monkeypatch):
    job = _saved_translation(tmp_path)
    job.write_json("warnings.json", ["Strana 7 – Zkontrolujte přepis podle originálu."])
    job.write_text("kontrola.txt", "Strana 7")
    job.write_json("extraction-report.json", {"original_scans": {"7": "bad_pdf"}})
    app.geometry("780x580")
    app.current_job = job
    app.mode = "pdf"
    opened = []
    monkeypatch.setattr(app, "open_path", opened.append)
    app.show_done(tmp_path / "Kniha.pdf")
    app.update()
    buttons = {w.cget("text"): w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)}
    assert "Vytvořit audioknihu" not in buttons
    report = buttons["Co zkontrolovat?"]
    assert report.winfo_rootx() >= buttons["Otevřít knihu"].winfo_rootx() + buttons["Otevřít knihu"].winfo_width()
    assert report.winfo_rootx() + report.winfo_width() <= app.winfo_rootx() + app.winfo_width()
    assert report.winfo_rooty() + report.winfo_height() <= app.winfo_rooty() + app.winfo_height()
    report.invoke()
    assert opened == [job.dir / "kontrola.txt"]


def test_book_size_applies_to_one_translation(app, tmp_path, monkeypatch):
    job = _saved_translation(tmp_path)
    sizes = []
    def translate(engine):
        sizes.append(engine.config.font_size)
        return tmp_path / "Velké písmo.pdf"
    monkeypatch.setattr(gui.Engine, "run", translate)
    app.show_book_options(job, "pdf")
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkSlider)).set(11.3)
    next(w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
         and w.cget("text") == "Spustit překlad").invoke()
    _finish_audio(app)
    assert sizes == [11.3] and app.config_obj.font_size == 14
    assert not (tmp_path / "preferences.json").exists()


def test_import_waits_for_voice_confirmation(app, tmp_path, monkeypatch):
    source = tmp_path / "Povídka.txt"
    source.write_text("Byl jednou jeden král.", encoding="utf-8")
    monkeypatch.setattr(gui, "jobs_base_dir", lambda: tmp_path / "jobs")
    monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **kw: str(source))
    provider = _use_local_narrator(tmp_path, monkeypatch)
    app.pick_czech_book()
    _finish_audio(app)
    assert not provider.calls
    assert len([w for w in widgets(app.frame) if isinstance(w, gui.ctk.CTkButton)
                and w.cget("text") == "Poslechnout"]) == 4
    _confirm_voice(app, "turbo")
    _finish_audio(app)
    assert app.current_job.progress()["book_voice"] == "turbo"
    assert provider.calls
