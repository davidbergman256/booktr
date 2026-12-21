"""Modern Czech desktop shell; background work communicates through one queue."""
from __future__ import annotations

import logging
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from tkinter import StringVar, filedialog, messagebox

import customtkinter as ctk

from . import strings_cs as S
from .audio.balance import CreditDeclined
from .api import ApiClient
from .config import Config, load_config
from .credentials import KEY_PAGES, NAMES, OPENAI, ReaderKeys, speech_field
from .engine import Engine
from .errors import BookTrError, action_label, categorize, friendly_message
from .gui_settings import BG, GREEN, INK, MUTED, PAPER, fit_window, show_settings, voice_label
from .gui_keys import masked_entry, open_help, save_key, show_keys
from .state import Job, jobs_base_dir, list_ready_books, list_unfinished
from .usage import completion_summary

log = logging.getLogger('booktr.gui')
STAGE_WEIGHTS = {'ingest': 10, 'segment': 2, 'stylesheet': 10, 'translate': 70,
                 'merge': 2, 'typeset': 6}
AUDIO_MODES = {'audio', 'audio_saved', 'audio_only'}


class App(ctk.CTk):
    def __init__(self):
        ctk.set_appearance_mode('light')
        ctk.set_default_color_theme('green')
        super().__init__(fg_color=BG)
        self.title(S.APP_TITLE)
        width, height = fit_window(self, (900, 660), (780, 580))
        self.compact = height < 580 or width < 780
        self.font_family = 'Segoe UI' if sys.platform == 'win32' else 'Helvetica'
        self.font_head = ctk.CTkFont(self.font_family, 32, weight='bold')
        self.font_body = ctk.CTkFont(self.font_family, 18)
        self.font_button = ctk.CTkFont(self.font_family, 20, weight='bold')
        self.queue = queue.Queue()
        self.worker = None
        self.busy = False
        self.pause_event = threading.Event()
        self.cancel_event = threading.Event()
        self.current_job = None
        self.output_path = None
        self.pdf_path = None
        self.mode = 'pdf'
        self.combined_audio = False
        self.settings_window = None
        # Keep the two Tcl variables alive across dialog closes. Otherwise a
        # worker collecting an old widget cycle can run Variable.__del__ off Tk.
        self.settings_size = StringVar(master=self)
        self.settings_voice = StringVar(master=self)
        self.pending_estimates = {}
        self.stage_fractions = {}
        self.started_at = None
        self.config_obj = Config()
        self.keys = ReaderKeys()
        self.key_window = None
        frame_type = ctk.CTkScrollableFrame if self.compact else ctk.CTkFrame
        self.frame = frame_type(self, fg_color=BG, corner_radius=0)
        self.frame.pack(fill='both', expand=True, padx=14 if self.compact else 40, pady=12 if self.compact else 30)
        self.protocol('WM_DELETE_WINDOW', self.on_close)
        try:
            self.config_obj = load_config(validate=False)
        except BookTrError as err:
            self.show_error(err)
        else:
            unfinished = list_unfinished()
            self.show_resume(unfinished[0]) if unfinished else self.show_start()
        self.after(100, self.poll_queue)

    def clear(self):
        self.pending_estimates.clear()
        for widget in self.frame.winfo_children():
            widget.destroy()

    def label(self, parent, text, *, large=False, muted=False, **kwargs):
        selected_font = kwargs.pop('font', self.font_head if large else self.font_body)
        return ctk.CTkLabel(parent, text=text, font=selected_font,
                           text_color=MUTED if muted else INK, **kwargs)

    def button(self, parent, text, command, *, secondary=False, **kwargs):
        height = kwargs.pop('height', 54)
        return ctk.CTkButton(parent, text=text, command=command, font=self.font_button,
                            fg_color='#e5e9e1' if secondary else GREEN,
                            hover_color='#d7ddd2' if secondary else '#1d503b',
                            text_color=INK if secondary else 'white', corner_radius=12,
                            height=height, **kwargs)

    def header(self, settings=True, *, after_save=None):
        bar = ctk.CTkFrame(self.frame, fg_color=BG)
        bar.pack(fill='x', pady=(0, 12 if self.compact else 34))
        ctk.CTkLabel(bar, text='BookTr', text_color=GREEN,
                     font=(self.font_family, 27, 'bold')).pack(side='left')
        if settings:
            self.button(bar, 'Nastavení', lambda: show_settings(self, after_save=after_save), secondary=True,
                        width=140).pack(side='right')
            self.button(bar, 'Klíče API', lambda: show_keys(
                self, speech_field(self.config_obj.voice_mode) if after_save else OPENAI),
                secondary=True, width=130).pack(side='right', padx=(0, 10))

    def show_start(self):
        self.clear()
        self.header()
        self.label(self.frame, 'Knihy v češtině.', large=True, anchor='w').pack(fill='x', pady=(24, 8))
        self.label(self.frame, 'Vyberte, co chcete s knihou udělat.', muted=True,
                   anchor='w').pack(fill='x', pady=(0, 38))
        choices = ctk.CTkFrame(self.frame, fg_color=BG)
        choices.pack(fill='x')
        choices.grid_columnconfigure((0, 1), weight=1, uniform='choice')
        for column, mode, title, detail in (
            (0, 'pdf', 'Přeložit knihu', 'PDF s obrázky a poznámkami.'),
            (1, 'audio', 'Audiokniha', 'Z hotové české knihy, bez dalšího překladu.'),
        ):
            pane = ctk.CTkFrame(choices, fg_color=PAPER, corner_radius=16)
            pane.grid(row=0, column=column, sticky='nsew', padx=(0, 10) if column == 0 else (10, 0))
            command = self.show_audio_sources if mode == 'audio' else lambda: self.pick_book('pdf')
            self.button(pane, title, command,
                        secondary=column == 1, height=100).pack(fill='x', padx=18, pady=(18, 14))
            self.label(pane, detail, muted=True, wraplength=300).pack(padx=12, pady=(0, 22))
        self.label(self.frame, 'Přeložte knihu jednou. Stejný český text pak můžete číst i poslouchat.',
                   muted=True, wraplength=740, anchor='w', justify='left').pack(fill='x', pady=(30, 0))
        footer = ctk.CTkFrame(self.frame, fg_color=BG)
        footer.pack(side='bottom', fill='x', pady=(24, 0))
        voice = voice_label(self.config_obj)
        self.label(footer, f'Písmo PDF: {self.config_obj.font_size} bodů   ·   Hlas: {voice}',
                   muted=True, anchor='w').pack(fill='x')

    def show_audio_sources(self):
        from .audio.player import recent_recording

        self.clear()
        self.header(after_save=self.show_audio_sources)
        self.label(self.frame, 'Audiokniha.', large=True, anchor='w').pack(fill='x', pady=(0, 8))
        voice = voice_label(self.config_obj)
        self.label(self.frame, f'Vyberte hotovou českou knihu. Hlas: {voice}.',
                   muted=True, wraplength=720, anchor='w', justify='left').pack(fill='x', pady=(0, 16))
        library_type = ctk.CTkFrame if self.compact else ctk.CTkScrollableFrame
        library = library_type(self.frame, fg_color=PAPER, corner_radius=12, height=140)
        library.pack(fill='both', expand=True, pady=(0, 18))
        books = list_ready_books()
        output_dir = self.config_obj.output_path
        if not books:
            self.label(library, 'Po překladu zde najdete své knihy.', muted=True,
                       wraplength=560, justify='left').pack(fill='x', padx=16, pady=20)
        for job in books:
            recording = recent_recording(job, output_dir)
            row = ctk.CTkFrame(library, fg_color=PAPER)
            row.pack(fill='x', padx=8, pady=6)
            row.grid_columnconfigure(0, weight=1)
            self.label(row, job.title, wraplength=310, anchor='w', justify='left').grid(
                row=0, column=0, sticky='ew', padx=(8, 12))
            price = self.label(row, '', muted=True, wraplength=580, anchor='w', justify='left')
            self.button(row, 'Odhad ceny', lambda j=job, label=price: self.estimate_audio(j, label),
                        secondary=True, width=144, height=48).grid(row=0, column=1, padx=4)
            self.button(row, 'Namluvit', lambda j=job: self.start_job(j, 'audio_saved'),
                        secondary=bool(recording), width=130, height=48).grid(row=0, column=2, padx=8)
            if recording:
                path, narrator = recording
                self.label(row, f'Uložená nahrávka · {narrator}', muted=True, wraplength=400,
                           anchor='w', justify='left').grid(row=1, column=0, columnspan=2,
                                                          sticky='ew', padx=8, pady=(6, 0))
                self.button(row, 'Přehrát', lambda p=path: self.open_player(p),
                            width=130, height=48).grid(row=1, column=2, padx=8, pady=(6, 0))
        self.button(self.frame, 'Vybrat české PDF nebo text', self.pick_czech_book).pack(fill='x', pady=(0, 14))
        footer = ctk.CTkFrame(self.frame, fg_color=BG)
        footer.pack(fill='x')
        self.button(footer, 'Zpět', self.show_start, secondary=True, width=120).pack(side='left')
        self.button(footer, 'Přeložit a namluvit', lambda: self.pick_book('audio'),
                    secondary=True, width=270).pack(side='right')

    def estimate_audio(self, job, label):
        """Hashing a long existing recording must not block the Tk event loop."""
        if label.cget('text'):
            return
        label.configure(text='Počítám zbývající text…')
        label.grid(row=2, column=0, columnspan=3, sticky='ew', padx=8, pady=(8, 0))
        cfg = replace(self.config_obj)
        token = object()
        self.pending_estimates[token] = label
        events = self.queue

        def calculate():
            from .audio import estimate_saved
            from .audio.usage import summary
            try:
                message = summary(estimate_saved(job, cfg))
            except Exception:
                message = 'Odhad není k dispozici. Za namluvení se nic neúčtovalo.'
            events.put(('estimate', token, message))

        threading.Thread(target=calculate, name='booktr-cost', daemon=True).start()

    def pick_czech_book(self):
        path = filedialog.askopenfilename(title='Vybrat hotovou českou knihu', filetypes=[
            ('Česká kniha', '*.pdf *.txt'), ('Kniha v PDF', '*.pdf'), ('Český text', '*.txt')])
        if not path:
            return
        try:
            source = Path(path)
            base = jobs_base_dir() / 'narration'
            if source.suffix.lower() == '.pdf':
                from .audio.sources import published_translation
                if saved := published_translation(source, base.parent):
                    self.start_job(saved, 'audio_saved')
                    self.pdf_path = source
                    return
                job = Job.from_pdf(source, base_dir=base)
                kind = 'czech_pdf'
            elif source.suffix.lower() == '.txt':
                job = Job.from_text(source, base_dir=base)
                kind = 'czech_text'
            else:
                raise BookTrError('bad_pdf', 'Choose a Czech PDF or text file')
            job.set_progress(audio_source_kind=kind, source_display_path=str(source))
        except Exception as exc:
            self.show_error(categorize(exc))
            return
        self.start_job(job, 'audio_only')

    def show_resume(self, job):
        self.clear()
        self.header()
        self.label(self.frame, 'Navážeme tam, kde jsme skončili.', large=True,
                   wraplength=740, justify='left', anchor='w').pack(fill='x', pady=(36, 18))
        self.label(self.frame, f'Rozpracovaná kniha: {job.title}', wraplength=740,
                   anchor='w').pack(fill='x', pady=(0, 34))
        self.button(self.frame, 'Pokračovat', lambda: self.start_job(job)).pack(anchor='w')
        self.button(self.frame, 'Vybrat jinou knihu', self.show_start, secondary=True).pack(anchor='w', pady=16)

    def pick_book(self, mode='pdf'):
        path = filedialog.askopenfilename(title='Vybrat knihu', filetypes=[('Kniha v PDF', '*.pdf')])
        if not path:
            return
        try:
            job = Job.from_pdf(Path(path))
        except Exception as exc:
            self.show_error(categorize(exc))
            return
        if messagebox.askyesno(
                'Překlad · OpenAI',
                'Překlad se platí z účtu OpenAI. Jeho zůstatek BookTr nevidí. '
                'Pokud kredit dojde, hotové části se uloží a po dobití můžete pokračovat.\n\n'
                'Spustit překlad?', parent=self, default='no'):
            self.start_job(job, mode)

    def show_progress(self, title):
        self.clear()
        self.header(settings=False)
        self.label(self.frame, 'Připravuji audioknihu.' if self.mode in AUDIO_MODES else 'Připravuji vaši knihu.',
                   large=True, anchor='w').pack(fill='x', pady=(24, 10))
        self.label(self.frame, title, muted=True, wraplength=740, anchor='w').pack(fill='x', pady=(0, 30))
        self.offline_banner = self.label(self.frame, S.OFFLINE_BANNER, wraplength=720,
                                        fg_color='#f3dfb8', corner_radius=10, height=70)
        self.stage_label = self.label(self.frame, 'Připravuji hlas…' if self.mode == 'audio_saved' else 'Čtu knihu…', anchor='w')
        self.stage_label.pack(fill='x', pady=(0, 18))
        self.progress_bar = ctk.CTkProgressBar(self.frame, progress_color=GREEN,
                                            fg_color='#dde3d8', height=16, corner_radius=8)
        self.progress_bar.pack(fill='x')
        self.progress_bar.set(0)
        self.time_label = self.label(self.frame, '', muted=True, anchor='w')
        self.time_label.pack(fill='x', pady=(16, 30))
        self.pause_btn = self.button(self.frame, S.PAUSE, self.toggle_pause, secondary=True)
        self.pause_btn.pack(anchor='w')
        self.label(self.frame, 'Hotové části průběžně ukládám. Po zavření lze pokračovat.',
                   muted=True, wraplength=730, anchor='w').pack(side='bottom', fill='x', pady=(20, 0))

    def toggle_pause(self):
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.pause_btn.configure(text=S.UNPAUSE)
        else:
            self.pause_event.set()
            self.pause_btn.configure(text=S.PAUSE)

    def show_done(self, output):
        self.clear()
        self.output_path = Path(output)
        self.header()
        is_audio = self.mode in AUDIO_MODES
        self.label(self.frame, 'Vaše audiokniha je hotová.' if is_audio else 'Vaše kniha je hotová.',
                   large=True, wraplength=740, anchor='w').pack(fill='x', pady=(36, 14))
        if not is_audio and (summary := completion_summary(self.current_job)):
            self.label(self.frame, summary, wraplength=700, anchor='w',
                       justify='left').pack(fill='x', pady=(0, 6))
        if is_audio and self.current_job and self.current_job.exists('audio-usage.json'):
            from .audio.usage import summary as audio_summary
            try:
                description = audio_summary(self.current_job.read_json('audio-usage.json'), finished=True)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                description = ''
            if description:
                self.label(self.frame, description, wraplength=700, anchor='w',
                           justify='left').pack(fill='x', pady=(0, 6))
        self.label(self.frame, f'Uloženo do: {self.output_path.parent}', muted=True,
                   wraplength=730, anchor='w', justify='left').pack(fill='x', pady=(0, 28))
        if is_audio:
            actions = ctk.CTkFrame(self.frame, fg_color=BG)
            actions.pack(anchor='w')
            self.button(actions, 'Přehrát audioknihu',
                        lambda: self.open_player(self.output_path)).pack(side='left')
            self.button(actions, 'Otevřít v přehrávači', lambda: self.open_path(self.output_path),
                        secondary=True).pack(side='left', padx=(14, 0))
        else:
            self.button(self.frame, 'Otevřít knihu', lambda: self.open_path(self.output_path)).pack(anchor='w')
        if is_audio and self.pdf_path:
            self.button(self.frame, 'Otevřít také PDF', lambda: self.open_path(self.pdf_path),
                        secondary=True).pack(anchor='w', pady=(14, 0))
        elif not is_audio and self.current_job and self.current_job.exists('book.json') and self.current_job.exists('final.json'):
            audio_row = ctk.CTkFrame(self.frame, fg_color=BG)
            audio_row.pack(anchor='w', pady=(14, 0))
            self.button(audio_row, 'Vytvořit audioknihu',
                        lambda: self.start_job(self.current_job, 'audio_saved'),
                        secondary=True).pack(side='left')
            self.label(audio_row, voice_label(self.config_obj), muted=True).pack(side='left', padx=16)
        self.button(self.frame, 'Další kniha', self.show_start, secondary=True).pack(anchor='w', pady=14)
        if self.current_job and self.current_job.exists('warnings.json'):
            warnings = self.current_job.read_json('warnings.json')
            if warnings:
                self.label(self.frame, 'Některá místa vyžadují kontrolu. Podrobnosti jsou u uložené knihy.',
                           muted=True, wraplength=730, anchor='w').pack(fill='x', pady=12)

    def open_player(self, path):
        """Play exactly this file, independently of credentials and the current voice."""
        from .audio.player import listening_page
        try:
            page = listening_page(path)
        except (ValueError, OSError, RuntimeError):
            self.open_path(path)
        else:
            self.open_path(page)

    @staticmethod
    def open_path(path):
        if not path:
            return
        try:
            if sys.platform == 'win32':
                os.startfile(path)
            else:
                subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(path)])
        except OSError:
            log.exception('cannot open output')
            if sys.platform == 'win32' and Path(path).is_file():
                try:
                    os.startfile(Path(path).parent)
                except OSError:
                    pass
            messagebox.showinfo(S.APP_TITLE, f'Soubor je uložený, ale nejde ho otevřít. '
                                f'Zkuste prosím jinou aplikaci.\n\n{path}')

    def show_key_entry(self, *, rejected=False, speech=False):
        self.clear()
        self.header(settings=False)
        field = speech_field(self.config_obj.voice_mode) if speech else OPENAI
        service = NAMES[field]
        self.label(self.frame, f'Připojení k {service}', large=True, anchor='w').pack(fill='x', pady=(8, 14))
        description = ('Klíč nefunguje. ' if rejected else '')
        if speech:
            description += (f'Vložte klíč API služby {service} pro hlas {voice_label(self.config_obj)}. '
                            'Text knihy odešleme této službě. Namluvení se účtuje podle vašeho tarifu. ')
        else:
            description += ('Vložte klíč OpenAI API pro překlad knihy nebo čtení skenů. '
                            'Text a obrázky skenovaných nebo složitých stránek odešleme do OpenAI. Cena závisí na využití API. ')
        self.label(self.frame, description, muted=True, wraplength=680, justify='left',
                   anchor='w').pack(fill='x', pady=(0, 12))
        row = ctk.CTkFrame(self.frame, fg_color=BG)
        row.pack(fill='x', pady=(0, 10))
        self.button(row, 'Získat klíč', lambda: open_help(self, KEY_PAGES[field]),
                    height=46, secondary=True).pack(side='right', padx=(12, 0))
        entry = masked_entry(row, self)
        entry.pack(side='left', fill='x', expand=True)
        entry.focus_set()
        remember = None
        if self.keys.vault is not None:
            remember = ctk.CTkCheckBox(self.frame, text='Uložit klíč do systémového úložiště na tomto počítači',
                                       text_color=INK, font=self.font_body, fg_color=GREEN)
            remember.pack(anchor='w', pady=(0, 16))
        else:
            self.label(self.frame, 'Klíč zůstane v paměti do zavření programu.',
                       muted=True).pack(anchor='w', pady=(0, 16))

        def proceed(event=None):
            if save_key(self, self.keys, field, entry, bool(remember and remember.get())):
                self.retry()

        entry.bind('<Return>', proceed)
        self.button(self.frame, 'Pokračovat v namluvení' if speech else 'Pokračovat v překladu',
                    proceed).pack(anchor='w')
        if speech:
            self.button(self.frame, 'Vybrat jiný hlas',
                        lambda: show_settings(self, after_save=self.show_voice_retry),
                        secondary=True).pack(anchor='w', pady=(12, 0))
        self.button(self.frame, 'Zpět', self.show_start, secondary=True).pack(anchor='w', pady=12)

    def show_voice_retry(self):
        """Keep the selected book after a voice change. Wait for an explicit retry."""
        self.clear()
        self.header(settings=False)
        self.label(self.frame, self.current_job.title, large=True, wraplength=690, anchor='w',
                   justify='left').pack(fill='x', pady=(24, 12))
        self.label(self.frame, f'Zvolený hlas: {voice_label(self.config_obj)}. '
                   'Namluvení se účtuje podle tarifu vybrané služby.',
                   muted=True, wraplength=680, anchor='w', justify='left').pack(fill='x', pady=(0, 20))
        self.button(self.frame, S.RETRY, self.retry).pack(anchor='w')
        self.button(self.frame, 'Zpět na začátek', self.show_start, secondary=True).pack(anchor='w', pady=12)

    def show_error(self, err):
        log.error('error category=%s', err.code)
        if self.mode in AUDIO_MODES and self.current_job and (
                err.code == 'audio_config' and err.detail.endswith('credentials unavailable')
                or err.code == 'auth' and err.detail.startswith('Speech service returned HTTP')):
            self.show_key_entry(rejected=err.code == 'auth', speech=True)
            return
        if err.code == 'config' and err.detail == 'openai_api_key missing' and self.current_job:
            self.show_key_entry()
            return
        if err.code == 'auth' and self.mode in ('pdf', 'audio', 'audio_only') and self.current_job:
            self.keys.session.pop(OPENAI, None)
            self.show_key_entry(rejected=True)
            return
        self.clear()
        self.header()
        self.label(self.frame, friendly_message(err, self.config_obj), wraplength=730,
                   justify='left', anchor='w').pack(fill='x', pady=(42, 28))
        action = action_label(err)
        command = self.destroy if action == S.QUIT else self.show_start if action == S.PICK_OTHER else self.retry
        if (self.current_job and self.mode in AUDIO_MODES
                and err.code in ('audio_config', 'audio_payment', 'config', 'quota', 'auth')):
            self.button(self.frame, 'Vybrat jiný hlas',
                        lambda: show_settings(self, after_save=self.show_voice_retry)).pack(anchor='w', pady=(0, 14))
        self.button(self.frame, action, command).pack(anchor='w')
        if action != S.PICK_OTHER:
            self.button(self.frame, 'Zpět na začátek', self.show_start, secondary=True).pack(anchor='w', pady=16)

    def retry(self):
        if self.current_job:
            self.start_job(self.current_job, self.mode)
        else:
            self.show_start()

    @staticmethod
    def paired_pdf(job):
        progress = job.progress()
        if output := progress.get('output'):
            return Path(output)
        kind = progress.get('audio_source_kind')
        if job.exists('audio-source.json'):
            try:
                kind = job.read_json('audio-source.json').get('kind', kind)
            except (OSError, ValueError, AttributeError):
                pass
        # An imported PDF is copied before preparation. Pair with that immutable
        # reading copy even when the originally selected file moves or changes.
        return job.source_pdf if kind == 'czech_pdf' and job.source_pdf.is_file() else None

    def start_job(self, job, mode=None):
        if self.busy:
            return
        self.current_job = job
        self.mode = mode or job.progress().get('output_mode', 'pdf')
        self.combined_audio = self.mode == 'audio'
        translates = self.mode in ('pdf', 'audio')
        try:
            cfg = load_config(validate=False)
        except BookTrError as err:
            self.show_error(err)
            return
        self.config_obj = cfg
        cfg = self.keys.apply(cfg)
        if translates and not (job.exists("book.json") and job.exists("final.json")):
            try:
                cfg.require_translation()
            except BookTrError:
                self.show_key_entry()
                return
        # A running book keeps its own snapshot, including session credentials.
        self.pause_event.set()
        self.cancel_event.clear()
        self.stage_fractions = {}
        self.pdf_path = self.paired_pdf(job)
        self.started_at = time.monotonic()
        self.busy = True
        job.set_progress(output_mode=self.mode, status='running')
        self.show_progress(job.title)
        report = lambda st, c, t: self.queue.put(('progress', st, c, t))
        def work():
            try:
                if self.mode == 'audio':
                    from .audio.providers import make_provider
                    provider = make_provider(cfg, cancel_event=self.cancel_event)
                    try:
                        provider.validate()
                    finally:
                        provider.close()
                if self.mode in ('audio_saved', 'audio_only'):
                    from .audio import run_saved, run_source
                    make_audio = run_saved if self.mode == 'audio_saved' else run_source
                    output = make_audio(job, cfg, progress_cb=report, credit_check=self.check_credits,
                                        pause_event=self.pause_event, cancel_event=self.cancel_event)
                else:
                    api = ApiClient(cfg, on_offline=lambda: self.queue.put(('offline', True)),
                                    on_online=lambda: self.queue.put(('offline', False)), cancel_event=self.cancel_event)
                    engine = Engine(job, api, cfg, progress_cb=report,
                                    pause_event=self.pause_event, cancel_event=self.cancel_event)
                    self.pdf_path = engine.run()
                    output = self.pdf_path
                    if self.mode == 'audio':
                        from .audio import run_saved
                        # Once Czech text/PDF exist, speech retries must never
                        # re-enter translation or require its credentials.
                        self.mode = 'audio_saved'
                        job.set_progress(output_mode='audio_saved', status='running')
                        output = run_saved(job, cfg, progress_cb=report, credit_check=self.check_credits,
                                           pause_event=self.pause_event, cancel_event=self.cancel_event)
                self.queue.put(('done', output))
            except CreditDeclined as exc:
                self.queue.put(('credit_stop', *exc.args))
            except Exception as exc:
                log.error('book processing interrupted (%s)', type(exc).__name__)
                self.queue.put(('error', categorize(exc)))
        self.worker = threading.Thread(target=work, name='booktr-job', daemon=True)
        self.worker.start()

    def poll_queue(self):
        try:
            while True:
                self.handle_event(self.queue.get_nowait())
        except queue.Empty:
            pass
        self.after(100, self.poll_queue)

    def check_credits(self, title, details, allowed):
        if allowed:
            answer = queue.SimpleQueue()
            self.queue.put(('credit_question', title, details, answer))
            while not self.cancel_event.is_set():
                try:
                    if answer.get(timeout=.2):
                        return
                    break
                except queue.Empty:
                    continue
        raise CreditDeclined(title, details)

    def handle_event(self, event):
        kind = event[0]
        if kind == 'credit_question':
            _, title, details, answer = event
            approved = False
            try:
                if not self.cancel_event.is_set():
                    approved = messagebox.askyesno(
                        title, details + '\n\nSpustit placené namluvení?',
                        parent=self, default='no', icon='warning')
            finally:
                answer.put(approved)
            return
        if kind == 'credit_stop':
            self.busy = False
            self.clear()
            self.header(settings=False)
            self.label(self.frame, event[1], font=self.font_button, anchor='w').pack(fill='x')
            self.label(self.frame, event[2].replace('\n\n', '\n'), wraplength=630,
                       anchor='w', justify='left').pack(fill='x', pady=14)
            self.label(self.frame, 'Žádné nové části se nenamluvily. Hotové části zůstávají uložené.',
                       muted=True, wraplength=630, anchor='w').pack(fill='x', pady=(0, 12))
            self.button(self.frame, 'Znovu ověřit kredit', self.retry).pack(anchor='w')
            self.button(self.frame, 'Vybrat jiný hlas', lambda: show_settings(self, after_save=self.show_voice_retry),
                        secondary=True).pack(anchor='w', pady=8)
            self.button(self.frame, 'Zpět na začátek', self.show_start, secondary=True).pack(anchor='w')
            return
        if kind == 'estimate':
            label = self.pending_estimates.pop(event[1], None)
            if label is not None and label.winfo_exists():
                label.configure(text=event[2])
            return
        if kind == 'progress':
            self.update_progress(*event[1:])
        elif kind == 'offline' and hasattr(self, 'offline_banner') and self.offline_banner.winfo_exists():
            if event[1]:
                self.offline_banner.pack(fill='x', pady=(0, 14), before=self.stage_label)
            else:
                self.offline_banner.pack_forget()
        elif kind in ('done', 'error'):
            self.busy = False
            self.show_done(event[1]) if kind == 'done' else self.show_error(event[1])

    def update_progress(self, stage, cur, total):
        if not hasattr(self, 'stage_label') or not self.stage_label.winfo_exists():
            return
        self.stage_fractions[stage] = max(self.stage_fractions.get(stage, 0), cur / max(total, 1))
        if self.combined_audio:
            weights = {**STAGE_WEIGHTS, 'audio': 120, 'encode': 60}
        elif self.mode == 'audio_saved':
            weights = {'audio': 67, 'encode': 33}
        elif self.mode == 'audio_only':
            weights = {'ingest': 8, 'segment': 2, 'audio': 60, 'encode': 30}
        else:
            weights = STAGE_WEIGHTS if self.mode == 'pdf' else {**STAGE_WEIGHTS, 'audio': 120, 'encode': 60}
        if stage == 'encode':
            self.pause_btn.configure(state='disabled')
        fraction = sum(weights.get(st, 0) * min(fr, 1) for st, fr in self.stage_fractions.items()) / sum(weights.values())
        self.progress_bar.set(min(1, fraction))
        template = S.STAGE_LABELS.get(stage, 'Připravuji knihu…')
        self.stage_label.configure(text=template.format(cur=cur, tot=max(total, 1)))
        seconds = int(time.monotonic() - self.started_at)
        self.time_label.configure(text=f'Hotovo {round(100 * fraction)} %   ·   Uplynulo {seconds // 60}:{seconds % 60:02d}')

    def on_close(self):
        if self.busy:
            self.cancel_event.set()
            self.pause_event.set()
            messagebox.showinfo(S.APP_TITLE, S.CLOSE_SAFE)
        self.destroy()


def run_gui():
    App().mainloop()
