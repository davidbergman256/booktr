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
from tkinter import DoubleVar, StringVar, filedialog, messagebox

import customtkinter as ctk

from . import strings_cs as S
from .audio.balance import CreditDeclined
from .gui_art import artwork
from .api import ApiClient
from .config import Config, load_config
from .credentials import KEY_PAGES, NAMES, OPENAI, ReaderKeys, speech_field
from .engine import Engine
from .errors import BookTrError, action_label, categorize, diagnostic, friendly_message
from .gui_settings import BG, GREEN, INK, MUTED, PAPER, fit_window, show_settings, voice_label, font_picker, preview_controls
from .gui_keys import masked_entry, open_help, save_key, show_keys
from .state import Job, jobs_base_dir, list_ready_books, list_unfinished
from .usage import completion_summary

log = logging.getLogger('booktr.gui')
STAGE_WEIGHTS = {'ingest': 10, 'segment': 2, 'stylesheet': 10, 'translate': 70,
                 'merge': 2, 'typeset': 6}
AUDIO_MODES = {'audio', 'audio_saved', 'audio_only'}


class App(ctk.CTk):
    def __init__(self):
        # Tk caches the screen size on creation. Enable DPI awareness before that.
        if sys.platform == 'win32':
            ctk.ScalingTracker.activate_high_dpi_awareness()
        ctk.set_appearance_mode('light')
        ctk.set_default_color_theme('green')
        super().__init__(fg_color=BG)
        self.title(S.APP_TITLE)
        width, height = fit_window(self, (1060, 710), (780, 580))
        self.compact = height < 580 or width < 780
        self.font_family = 'Segoe UI' if sys.platform == 'win32' else 'Helvetica'
        self.font_head = ctk.CTkFont('Georgia', 32, weight='bold')
        self.font_body = ctk.CTkFont(self.font_family, 18)
        self.font_button = ctk.CTkFont(self.font_family, 18, weight='bold')
        self.queue = queue.Queue()
        self.worker = None
        self.busy = False
        self.pause_event = threading.Event()
        self.cancel_event = threading.Event()
        self.current_job = None
        self.output_path = None
        self.pdf_path = None
        self.mode = 'pdf'
        self.settings_window = None
        # Keep the two Tcl variables alive across dialog closes. Otherwise a
        # worker collecting an old widget cycle can run Variable.__del__ off Tk.
        self.settings_size = DoubleVar(master=self)
        self.settings_voice = StringVar(master=self)
        self.book_size = DoubleVar(master=self)
        self.book_voice = StringVar(master=self)
        self.stop_sample = None
        self.pending_estimates = {}
        self.stage_fractions = {}
        self.started_at = None
        self.config_obj = Config()
        self.keys = ReaderKeys()
        self.key_window = None
        frame_type = ctk.CTkScrollableFrame if self.compact else ctk.CTkFrame
        self.frame = frame_type(self, fg_color=BG, corner_radius=0)
        self.frame.pack(fill='both', expand=True, padx=14 if self.compact else 36, pady=12 if self.compact else 22)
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
        if self.stop_sample:
            self.stop_sample()
            self.stop_sample = None
        for token in self.pending_estimates:
            token.set()
        self.pending_estimates.clear()
        if self.compact:
            self.frame._parent_canvas.yview_moveto(0)
        for widget in self.frame.winfo_children():
            widget.destroy()

    def label(self, parent, text, *, large=False, muted=False, **kwargs):
        selected_font = kwargs.pop('font', self.font_head if large else self.font_body)
        return ctk.CTkLabel(parent, text=text, font=selected_font,
                           text_color=MUTED if muted else INK, **kwargs)

    def button(self, parent, text, command, *, secondary=False, **kwargs):
        height = kwargs.pop('height', 54)
        return ctk.CTkButton(parent, text=text, command=command, font=self.font_button,
                            fg_color='#dceee9' if secondary else GREEN,
                            hover_color='#c9e6de' if secondary else '#06544f',
                            text_color=INK if secondary else 'white', corner_radius=12,
                            height=height, **kwargs)

    def header(self, settings=True, *, after_save=None):
        bar = ctk.CTkFrame(self.frame, fg_color=BG)
        bar.pack(fill='x', pady=(0, 8))
        logo = ctk.CTkImage(artwork('logo'), size=(42, 42))
        ctk.CTkLabel(bar, image=logo, compound='left', padx=10, text=' BookTr',
                     text_color=INK, font=(self.font_family, 25, 'bold')).pack(side='left')
        if settings:
            def control(title, action):
                ctk.CTkButton(bar, text=title, command=action, fg_color=PAPER,
                              hover_color='#e4f0ed', text_color=INK, border_color='#d6e2de',
                              border_width=1, corner_radius=12, width=110, height=44,
                              font=(self.font_family, 16, 'bold')).pack(side='right', padx=(8, 0))
            control('Nastavení', lambda: show_settings(self, after_save=after_save))
            control('Klíče API', lambda: show_keys(
                self, speech_field(self.config_obj.voice_mode) if after_save else OPENAI))
        ctk.CTkFrame(self.frame, height=1, fg_color='#d7e2de').pack(fill='x', pady=(7, 14))

    def show_start(self):
        self.clear()
        self.header()
        body = ctk.CTkFrame(self.frame, fg_color='transparent')
        body.pack(fill='x', expand=True)
        self.label(body, 'Knihy v češtině', font=('Georgia', 40, 'bold')).pack()
        self.label(body, 'Chcete knihu číst, nebo poslouchat?', muted=True).pack(pady=(6, 24))
        choices = ctk.CTkFrame(body, fg_color='transparent')
        choices.pack(fill='x')
        choices.grid_columnconfigure((0, 1), weight=1, uniform='choice')
        for col, art, title, detail, action in (
            (0, 'read', 'Přeložit knihu', 'Vytvořte české PDF s obrázky a poznámkami.', lambda: self.pick_book('pdf')),
            (1, 'listen', 'Audiokniha', 'Poslechněte si českou knihu hlasem, který si vyberete.', self.show_audio_sources),
        ):
            pane = ctk.CTkFrame(choices, fg_color=PAPER, corner_radius=22,
                                border_color='#d9e3df', border_width=1)
            pane.grid(row=0, column=col, sticky='nsew', padx=(0, 10) if not col else (10, 0))
            art_image = ctk.CTkImage(artwork(art), size=(260, 111))
            illustration = ctk.CTkLabel(pane, text='', image=art_image, cursor='hand2')
            illustration.pack(pady=(21, 12))
            illustration.bind('<Button-1>', lambda event, fn=action: fn())
            self.button(pane, title, action, secondary=bool(col), height=56).pack(
                side='bottom', fill='x', padx=23, pady=(16, 23))
            description = self.label(pane, detail, wraplength=286, justify='center', height=54)
            description.pack(fill='x', expand=True, padx=20)
        footer = ctk.CTkFrame(self.frame, fg_color='transparent')
        footer.pack(fill='x', pady=(12, 0))
        self.label(footer, f'Písmo PDF   ·   {self.config_obj.font_size:g} bodů', muted=True,
                   font=(self.font_family, 16)).pack(side='left')
        self.label(footer, f'Hlas   ·   {voice_label(self.config_obj)}', muted=True,
                   font=(self.font_family, 16)).pack(side='right')

    def show_audio_sources(self):
        from .audio.player import recent_recording

        self.clear()
        self.header(after_save=self.show_audio_sources)
        self.label(self.frame, 'Audiokniha', large=True, anchor='w').pack(fill='x', pady=(0, 8))
        self.label(self.frame, 'Vyberte knihu a porovnejte hlasy, bezplatné ukázky a ceny.',
                   muted=True, wraplength=720, anchor='w', justify='left').pack(fill='x', pady=(0, 16))
        library_type = ctk.CTkFrame if self.compact else ctk.CTkScrollableFrame
        library = library_type(self.frame, fg_color=BG, corner_radius=12, height=140)
        library.pack(fill='both', expand=True, pady=(0, 18))
        books = list_ready_books()
        output_dir = self.config_obj.output_path
        if not books:
            self.label(library, 'Po překladu zde najdete své knihy.', muted=True,
                       wraplength=560, justify='left').pack(fill='x', padx=16, pady=20)
        for job in books:
            recording = recent_recording(job, output_dir)
            row = ctk.CTkFrame(library, fg_color=PAPER, corner_radius=16,
                               border_width=2, border_color='#cedfd9')
            row.pack(fill='x', padx=4, pady=8, ipady=8)
            row.grid_columnconfigure(0, weight=1)
            self.label(row, job.title, font=self.font_button, wraplength=370,
                       anchor='w', justify='left').grid(row=0, column=0, sticky='ew', padx=18, pady=(16, 8))
            self.button(row, 'Hlasy a ceny' if recording else 'Namluvit', lambda j=job: self.show_voices(j),
                        secondary=bool(recording), width=170, height=48).grid(
                            row=0, column=1, padx=16, pady=(16, 8))
            if recording:
                path, narrator = recording
                self.label(row, f'Uložená nahrávka · {narrator} · Přehrání zdarma', muted=True,
                           anchor='w').grid(row=1, column=0, columnspan=2, sticky='ew', padx=18)
                tools = ctk.CTkFrame(row, fg_color=PAPER)
                tools.grid(row=2, column=0, columnspan=2, sticky='w', padx=18, pady=10)
                self.button(tools, 'Přehrát', lambda p=path: self.open_player(p),
                            width=120, height=48).pack(side='left')
                self.audio_exports(tools, path)
        self.button(self.frame, 'Vybrat české PDF nebo text', self.pick_czech_book).pack(fill='x', pady=(0, 14))
        footer = ctk.CTkFrame(self.frame, fg_color=BG)
        footer.pack(fill='x')
        self.button(footer, 'Zpět', self.show_start, secondary=True, width=120).pack(side='left')
        self.button(footer, 'Poslat soubor e-mailem', self.pick_recording,
                    secondary=True, width=210).pack(side='left', padx=10)
        self.button(footer, 'Přeložit a namluvit', lambda: self.pick_book('audio'),
                    secondary=True, width=270).pack(side='right')

    def show_voices(self, job):
        from .audio.previews import SAMPLES, preview_path
        self.clear()
        self.header(settings=False)
        self.label(self.frame, job.title, large=True, wraplength=660, justify='left',
                   anchor='w').pack(fill='x')
        self.label(self.frame, 'Vyberte hlas · Ukázky jsou zdarma', anchor='w',
                   font=self.font_button).pack(fill='x', pady=(6, 8))
        footer = ctk.CTkFrame(self.frame, fg_color=BG)
        footer.pack(side='bottom', fill='x', pady=(10, 0))
        self.button(footer, 'Zpět ke knihám', self.show_audio_sources, secondary=True).pack(side='left')
        cfg = replace(self.config_obj)
        voice = self.book_voice
        voice.set(cfg.voice_mode)
        prices = {}

        def refresh():
            price = prices.get(voice.get())
            start.configure(state='normal' if price else 'disabled',
                            text='Namluvit' + (' · ' + price if price else ''))

        def confirm():
            if voice.get() in prices:
                self.start_job(job, 'audio_saved', voice_mode=voice.get())

        start = self.button(footer, 'Namluvit', confirm, state='disabled', width=250)
        start.pack(side='right')
        self.label(self.frame, 'Ceny platí jen pro zbývající namluvení této knihy. Skutečná částka závisí '
                   'na kurzu, tarifu, volných kreditech a případném příplatku za vlastní hlas.',
                   muted=True, wraplength=650, justify='left', anchor='w',
                   font=(self.font_family, 16)).pack(side='bottom', fill='x', pady=(6, 0))
        container = ctk.CTkFrame if self.compact else ctk.CTkScrollableFrame
        panel = container(self.frame, fg_color=BG, height=120)
        panel.pack(fill='both', expand=True)
        listen, self.stop_sample = preview_controls(panel)
        labels = {}
        for mode in SAMPLES:
            item = ctk.CTkFrame(panel, fg_color=PAPER, corner_radius=14)
            item.pack(fill='x', pady=4)
            item.grid_columnconfigure(0, weight=1)
            path = preview_path(cfg, mode)
            name = voice_label(cfg, mode)
            if path and mode in ('advanced', 'flash', 'turbo'):
                name = 'George · ' + name
            ctk.CTkRadioButton(item, text=name, variable=voice, value=mode, command=refresh,
                               font=self.font_button, text_color=INK, fg_color=GREEN, hover_color=GREEN,
                               height=32).grid(row=0, column=0, sticky='w', padx=14, pady=(7, 0))
            price = self.label(item, 'Počítám cenu…', anchor='w', justify='left', wraplength=405)
            price.grid(row=1, column=0, sticky='ew', padx=(42, 4), pady=(0, 7))
            labels[mode] = price
            if path:
                button = self.button(item, 'Poslechnout', None, width=150, height=46, secondary=True)
                button.configure(command=lambda b=button, p=path: listen(b, p))
            else:
                button = self.label(item, 'Bez ukázky', muted=True)
            button.grid(row=0, column=1, rowspan=2, padx=14)

        def display(mode, data):
            from .audio.usage import price_label, summary
            price = price_label(data)
            message = summary(data) if price else None
            labels[mode].configure(text=message or 'Cenu nelze určit. Zkuste knihu otevřít znovu.')
            if message:
                prices[mode] = price
            refresh()

        token = threading.Event()
        self.pending_estimates[token] = display
        events = self.queue
        modes = sorted(SAMPLES, key=lambda mode: mode != cfg.voice_mode)

        def calculate():
            from .audio import estimate_saved
            for index, mode in enumerate(modes):
                if token.is_set():
                    break
                try:
                    data = estimate_saved(job, replace(cfg, voice_mode=mode))
                except Exception:
                    data = {}
                events.put(('estimate', token, mode, data, index == len(modes) - 1))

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
                    self.show_voices(saved)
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
        if report := job.progress().get("last_error"):
            self.details_button(report, lambda: self.show_resume(job))

    def pick_book(self, mode='pdf'):
        path = filedialog.askopenfilename(title='Vybrat knihu', filetypes=[('Kniha v PDF', '*.pdf')])
        if not path:
            return
        try:
            job = Job.from_pdf(Path(path))
        except Exception as exc:
            self.show_error(categorize(exc))
            return
        self.show_book_options(job, mode)

    def show_book_options(self, job, mode):
        self.clear()
        self.header(settings=False)
        self.label(self.frame, job.title, large=True, wraplength=660,
                   justify='left', anchor='w').pack(fill='x', pady=(0, 18))
        panel = ctk.CTkFrame(self.frame, fg_color=BG)
        panel.pack(fill='x')
        panel.grid_columnconfigure(0, weight=1)
        self.book_size.set(self.config_obj.font_size)
        font_picker(self, panel, self.book_size)
        self.label(self.frame, 'Překlad se platí z účtu OpenAI. Jeho zůstatek BookTr nevidí. '
                   'Pokud kredit dojde, hotové části se uloží a po dobití můžete pokračovat.',
                   muted=True, wraplength=650, justify='left', anchor='w').pack(fill='x', pady=(10, 0))
        if mode == 'audio':
            self.label(self.frame, 'Po překladu vyberete hlas a potvrdíte cenu namluvení. '
                       'Překlad se účtuje zvlášť.', muted=True, wraplength=650,
                       justify='left', anchor='w').pack(fill='x', pady=(12, 0))
        footer = ctk.CTkFrame(self.frame, fg_color=BG)
        footer.pack(fill='x', pady=(20, 0))
        self.button(footer, 'Zpět', self.show_audio_sources if mode == 'audio' else self.show_start,
                    secondary=True).pack(side='left')
        self.button(footer, 'Spustit překlad', lambda: self.start_job(
            job, mode, font_size=round(self.book_size.get(), 1)), width=220).pack(side='right')

    def show_progress(self, title):
        self.clear()
        self.header(settings=False)
        card = ctk.CTkFrame(self.frame, fg_color=PAPER, corner_radius=22,
                            border_width=1, border_color='#d9e3df')
        card.pack(fill='x', expand=True)
        panel = ctk.CTkFrame(card, fg_color='transparent')
        panel.pack(fill='x', padx=32, pady=26)
        art = artwork('listen' if self.mode in AUDIO_MODES else 'read')
        ctk.CTkLabel(panel, text='', image=ctk.CTkImage(art, size=(186, 79))).pack()
        self.label(panel, 'Připravuji audioknihu.' if self.mode in AUDIO_MODES else 'Připravuji vaši knihu.',
                   large=True).pack(fill='x', pady=(8, 6))
        self.label(panel, title, muted=True, wraplength=610).pack(fill='x', pady=(0, 19))
        self.offline_banner = self.label(panel, S.OFFLINE_BANNER, wraplength=720,
                                        fg_color='#f3dfb8', corner_radius=10, height=70)
        self.stage_label = self.label(panel, 'Připravuji hlas…' if self.mode == 'audio_saved' else 'Čtu knihu…', anchor='w')
        self.stage_label.pack(fill='x', pady=(0, 18))
        self.progress_bar = ctk.CTkProgressBar(panel, progress_color=GREEN,
                                            fg_color='#d4e4e0', height=16, corner_radius=8)
        self.progress_bar.pack(fill='x')
        self.progress_bar.set(0)
        self.time_label = self.label(panel, '', muted=True, anchor='w')
        self.time_label.pack(fill='x', pady=(10, 14))
        self.pause_btn = self.button(panel, S.PAUSE, self.toggle_pause, secondary=True)
        self.pause_btn.pack()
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
        warnings = []
        contains_originals = False
        if not is_audio and self.current_job and self.current_job.exists('warnings.json'):
            try:
                warnings = self.current_job.read_json('warnings.json')
                for name, field in (('quality.json', 'originals'), ('extraction-report.json', 'original_scans')):
                    if self.current_job.exists(name) and self.current_job.read_json(name).get(field):
                        contains_originals = True
            except (OSError, ValueError, AttributeError):
                pass
        title = 'Kniha je hotová s upozorněním.' if warnings else 'Vaše kniha je hotová.'
        self.label(self.frame, 'Vaše audiokniha je hotová.' if is_audio else title,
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
                description = f'{self.current_job.title} · {voice_label(getattr(self, "run_config", self.config_obj))}\n{description}'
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
            exports = ctk.CTkFrame(self.frame, fg_color=BG)
            exports.pack(anchor='w', pady=(14, 0))
            self.audio_exports(exports, self.output_path, first=True)
        else:
            actions = ctk.CTkFrame(self.frame, fg_color=BG)
            actions.pack(anchor='w')
            self.button(actions, 'Otevřít knihu', lambda: self.open_path(self.output_path)).pack(side='left')
            if warnings:
                self.button(actions, 'Co zkontrolovat?',
                            lambda: self.open_path(self.current_job.dir / 'kontrola.txt'),
                            secondary=True).pack(side='left', padx=(14, 0))
        if is_audio and self.pdf_path:
            self.button(self.frame, 'Otevřít také PDF', lambda: self.open_path(self.pdf_path),
                        secondary=True).pack(anchor='w', pady=(14, 0))
        elif (not is_audio and not contains_originals and self.current_job
              and self.current_job.exists('book.json') and self.current_job.exists('final.json')):
            audio_row = ctk.CTkFrame(self.frame, fg_color=BG)
            audio_row.pack(anchor='w', pady=(14, 0))
            self.button(audio_row, 'Vytvořit audioknihu',
                        lambda: self.show_voices(self.current_job),
                        secondary=True).pack(side='left')
            self.label(audio_row, 'Vybrat hlas a zjistit cenu', muted=True).pack(side='left', padx=16)
        self.button(self.frame, 'Další kniha', self.show_start, secondary=True).pack(anchor='w', pady=14)

    def audio_exports(self, parent, path, *, first=False):
        from .audio.sharing import MAIL_LIMIT
        from .gui_usb import show_usb
        self.button(parent, 'Na USB do auta', lambda: show_usb(self, path),
                    width=165, height=48).pack(side='left', padx=(0 if first else 10, 0))
        self.button(parent, 'Stáhnout', lambda: self.save_audio(path), secondary=True,
                    width=112, height=48).pack(side='left', padx=(10, 0))
        try:
            size = path.stat().st_size
        except OSError:
            return
        caption = 'Poslat e-mailem' if size <= MAIL_LIMIT else 'Poslat odkaz e-mailem'
        self.button(parent, caption, lambda: self.email_audio(path),
                    secondary=True, height=48).pack(side='left', padx=(10, 0))

    def pick_recording(self):
        name = filedialog.askopenfilename(parent=self, title='Vyberte audioknihu',
                                          initialdir=str(self.config_obj.output_path),
                                          filetypes=[('Audiokniha', '*.m4b *.wav')])
        if name:
            self.email_audio(Path(name))

    def save_audio(self, path):
        from .audio.sharing import save_copy
        name = filedialog.asksaveasfilename(parent=self, title='Uložit audioknihu',
                                           initialfile=path.name, defaultextension=path.suffix,
                                           filetypes=[('Audiokniha', '*' + path.suffix)])
        if name:
            try:
                save_copy(path, Path(name))
            except OSError as exc:
                messagebox.showerror(S.APP_TITLE, f'Audioknihu nelze uložit.\n{exc}', parent=self)
            else:
                messagebox.showinfo(S.APP_TITLE, f'Audiokniha je uložená.\n{name}', parent=self)

    def email_audio(self, path):
        from .audio.sharing import MAIL_LIMIT, compose_audio
        try:
            if path.stat().st_size > MAIL_LIMIT:
                self.share_link(path)
                return
            compose_audio(path)
        except (OSError, ValueError):
            messagebox.showinfo(S.APP_TITLE, 'Poštovní zprávu nelze otevřít. Přiložte soubor '
                                f'ručně ve své poště.\n{path}', parent=self)
            self.open_path(path.parent)

    def share_link(self, path):
        from .audio.downloads import DownloadError, share_recording
        from .audio.sharing import compose_link

        if not messagebox.askokcancel('Poslat odkaz e-mailem',
                'Soubor je větší než 25 MB. Nahrát kopii do Google Cloud a otevřít e-mail?\n\n'
                'Každý s odkazem ji může stáhnout po dobu 7 dní bez přihlášení. '
                'Kopie v cloudu se pak automaticky smaže. Originál zůstane v počítači.',
                parent=self):
            return
        window = ctk.CTkToplevel(self, fg_color=BG)
        window.title('Poslat odkaz e-mailem')
        window.transient(self)
        fit_window(window, (630, 290), (540, 270))
        window.grab_set()
        status = self.label(window, 'Nahrávám audioknihu…', font=self.font_button,
                            wraplength=480)
        status.pack(pady=(32, 16))
        bar = ctk.CTkProgressBar(window, progress_color=GREEN)
        bar.set(0)
        bar.pack(fill='x', padx=36)
        note = self.label(window, 'Po ověření odkazu otevřu e-mail.', muted=True, wraplength=480)
        note.pack(pady=18)
        actions = ctk.CTkFrame(window, fg_color=BG)
        actions.pack()
        events = queue.Queue()
        cancelled = threading.Event()

        def close():
            cancelled.set()
            window.destroy()

        window.protocol('WM_DELETE_WINDOW', close)
        finish = self.button(actions, 'Zrušit', close, secondary=True)
        finish.pack(side='right', padx=5)

        def progress(done, total):
            if cancelled.is_set():
                raise InterruptedError()
            events.put(('progress', done / total))

        def upload():
            try:
                events.put(('done', share_recording(path, progress)))
            except DownloadError as exc:
                events.put(('error', str(exc)))
            except Exception:
                events.put(('error', 'Zkontrolujte soubor a internetové připojení.'))

        def draft(url):
            try:
                compose_link(path, url)
            except OSError:
                note.configure(text='Pošta se neotevřela. Zkopírujte odkaz a vložte ho do zprávy.')

        def copy(url):
            self.clipboard_clear()
            self.clipboard_append(url)
            note.configure(text='Odkaz je zkopírovaný. Vložte ho do zprávy.')

        def poll():
            if cancelled.is_set():
                return
            while not events.empty():
                kind, value = events.get_nowait()
                if kind == 'progress':
                    bar.set(value * .95)
                    if value >= 1:
                        status.configure(text='Dokončuji nahrávání a ověřuji odkaz…')
                    continue
                finish.configure(text='Zavřít')
                if kind == 'error':
                    status.configure(text='Odkaz se nepodařilo připravit.')
                    note.configure(text=value)
                    return
                bar.set(1)
                status.configure(text='Odkaz platí 7 dní.')
                note.configure(text='V poště doplňte adresu a odešlete zprávu.')
                self.button(actions, 'Otevřít e-mail', lambda: draft(value)).pack(side='left', padx=5)
                self.button(actions, 'Kopírovat odkaz', lambda: copy(value),
                            secondary=True).pack(side='left', padx=5)
                draft(value)
                return
            window.after(150, poll)

        threading.Thread(target=upload, daemon=True).start()
        window.after(150, poll)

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
        config = getattr(self, "run_config", self.config_obj)
        field = speech_field(config.voice_mode) if speech else OPENAI
        service = NAMES[field]
        self.label(self.frame, f'Připojení k {service}', large=True, anchor='w').pack(fill='x', pady=(8, 14))
        description = ('Klíč nefunguje. ' if rejected else '')
        if speech:
            description += (f'Vložte klíč API služby {service} pro hlas {voice_label(config)}. '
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
                        lambda: self.show_voices(self.current_job),
                        secondary=True).pack(anchor='w', pady=(12, 0))
        self.button(self.frame, 'Zpět', self.show_start, secondary=True).pack(anchor='w', pady=12)

    def details_button(self, report, back):
        self.button(self.frame, 'Podrobnosti', lambda: self.show_details(report, back),
                    secondary=True, height=42).pack(anchor='w', pady=(6, 0))

    def show_details(self, report, back):
        self.clear()
        self.header(settings=False)
        self.label(self.frame, 'Podrobnosti chyby', large=True).pack(anchor='w', pady=(0, 12))
        box = ctk.CTkTextbox(self.frame, height=190, font=self.font_body, wrap="word")
        box.insert("1.0", report)
        box.configure(state="disabled")
        box.pack(fill='both', expand=True, pady=(0, 14))

        def copy():
            self.clipboard_clear()
            self.clipboard_append(report)
            button.configure(text='Zkopírováno')

        button = self.button(self.frame, 'Kopírovat podrobnosti', copy)
        button.pack(anchor='w')
        self.button(self.frame, 'Zpět', back, secondary=True).pack(anchor='w', pady=(12, 0))

    def show_error(self, err, report=None):
        if report is None:
            report = diagnostic(err, {})
        log.error('%s', report.replace('\n', ' | '))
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
        self.label(self.frame, friendly_message(err, getattr(self, 'run_config', self.config_obj)), wraplength=730,
                   justify='left', anchor='w').pack(fill='x', pady=(10, 18))
        action = S.RETRY if err.code == "unknown" and self.current_job else action_label(err)
        command = self.destroy if action == S.QUIT else self.show_start if action == S.PICK_OTHER else self.retry
        if (self.current_job and self.mode == "audio_saved"
                and err.code in ('audio_config', 'audio_payment', 'config', 'quota', 'auth')):
            self.button(self.frame, 'Vybrat jiný hlas',
                        lambda: self.show_voices(self.current_job)).pack(anchor='w', pady=(0, 14))
        self.button(self.frame, action, command).pack(anchor='w')
        if action != S.PICK_OTHER:
            self.button(self.frame, 'Zpět na začátek', self.show_start, secondary=True).pack(anchor='w', pady=10)
        self.details_button(report, lambda: self.show_error(err, report))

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

    def start_job(self, job, mode=None, *, font_size=None, voice_mode=None):
        if self.busy:
            return
        self.current_job = job
        self.mode = mode or job.progress().get('output_mode', 'pdf')
        translates = self.mode in ('pdf', 'audio')
        try:
            cfg = load_config(validate=False)
        except BookTrError as err:
            self.show_error(err)
            return
        progress = job.progress()
        if progress.get('status') == 'running':
            font_size = font_size or progress.get('book_size')
            voice_mode = voice_mode or progress.get('book_voice')
        if type(font_size) in (int, float) and 10 <= font_size <= 24:
            cfg = replace(cfg, font_size=font_size)
        if voice_mode in ('normal', 'charon', 'advanced', 'flash', 'turbo'):
            cfg = replace(cfg, voice_mode=voice_mode)
        self.run_config = cfg
        cfg = self.keys.apply(cfg)
        try:
            job.set_progress(book_size=cfg.font_size, book_voice=cfg.voice_mode,
                             status='running', output_mode=self.mode, last_error=None)
        except OSError as exc:
            error = categorize(exc)
            self.show_error(error, diagnostic(error, {}, exc))
            return
        # A segmented job can finish from local checkpoints alone. ApiClient
        # still requests credentials before the first uncached provider call.
        if translates and not job.exists("book.json"):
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
        self.show_progress(job.title)
        report = lambda st, c, t: self.queue.put(('progress', st, c, t))
        def work():
            try:
                if self.mode == 'audio_only':
                    from .audio import prepare_source
                    prepare_source(job, cfg, progress_cb=report, pause_event=self.pause_event,
                                   cancel_event=self.cancel_event)
                    output = None
                elif self.mode == 'audio_saved':
                    from .audio import run_saved
                    def review_credit(title, details, allowed):
                        self.check_credits(title, f'{job.title} · {voice_label(cfg)}\n\n{details}', allowed)

                    output = run_saved(job, cfg, progress_cb=report, credit_check=review_credit,
                                       pause_event=self.pause_event, cancel_event=self.cancel_event)
                else:
                    api = ApiClient(cfg, on_offline=lambda: self.queue.put(('offline', True)),
                                    on_online=lambda: self.queue.put(('offline', False)), cancel_event=self.cancel_event)
                    engine = Engine(job, api, cfg, progress_cb=report,
                                    pause_event=self.pause_event, cancel_event=self.cancel_event)
                    self.pdf_path = engine.run()
                    output = self.pdf_path
                if self.mode in ('audio', 'audio_only'):
                    job.set_progress(output_mode='audio_saved', status='done')
                    self.queue.put(('choose_voice', job))
                    return
                self.queue.put(('done', output))
            except CreditDeclined as exc:
                self.queue.put(('credit_stop', *exc.args))
            except Exception as exc:
                error = categorize(exc)
                details = diagnostic(error, job.progress(), exc)
                try:
                    job.set_progress(last_error=details)
                except OSError:
                    log.warning('Could not save error details')
                self.queue.put(('error', error, details))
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
            actions = ctk.CTkFrame(self.frame, fg_color=BG)
            actions.pack(side='bottom', fill='x', pady=8)
            self.button(actions, 'Znovu ověřit kredit', self.retry, width=220).pack(side='left')
            self.button(actions, 'Vybrat jiný hlas', lambda: self.show_voices(self.current_job),
                        secondary=True, width=180).pack(side='left', padx=8)
            self.button(actions, 'Zpět na začátek', self.show_start,
                        secondary=True, width=180).pack(side='right')
            info = ctk.CTkScrollableFrame(self.frame, fg_color=PAPER, height=290)
            info.pack(fill='both', expand=True, pady=10)
            self.label(info, event[2].replace('\n\n', '\n'), wraplength=610,
                       anchor='w', justify='left').pack(fill='x', padx=12, pady=10)
            self.label(info, 'Žádné nové části se nenamluvily. Hotové části zůstávají uložené.',
                       muted=True, wraplength=610, anchor='w').pack(fill='x', padx=12, pady=(0, 10))
            return
        if kind == 'estimate':
            if display := self.pending_estimates.get(event[1]):
                display(event[2], event[3])
                if event[4]:
                    self.pending_estimates.pop(event[1])
            return
        if kind == 'choose_voice':
            self.busy = False
            self.mode = 'audio_saved'
            self.show_voices(event[1])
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
            self.show_done(event[1]) if kind == 'done' else self.show_error(*event[1:])

    def update_progress(self, stage, cur, total):
        if not hasattr(self, 'stage_label') or not self.stage_label.winfo_exists():
            return
        self.stage_fractions[stage] = max(self.stage_fractions.get(stage, 0), cur / max(total, 1))
        if self.mode == 'audio_saved':
            weights = {'audio': 67, 'encode': 33}
        elif self.mode == 'audio_only':
            weights = {'ingest': 8, 'segment': 2}
        else:
            weights = STAGE_WEIGHTS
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
    from .usage import refresh_czk_rate
    threading.Thread(target=refresh_czk_rate, name='booktr-cnb', daemon=True).start()
    App().mainloop()
