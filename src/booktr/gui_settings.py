"""Reader settings for book typography and Czech narration."""
from __future__ import annotations

from dataclasses import replace
from tkinter import messagebox
import wave

import customtkinter as ctk

from .config import save_preferences
from .audio.previews import PreviewPlayer, preview_path, voice_label

BG = '#f6f7f3'
PAPER = '#ffffff'
INK = '#12383b'
MUTED = '#51686b'
GREEN = '#096b63'


def fit_window(window, preferred, minimum):
    """CustomTkinter dimensions are logical pixels. Tk reports physical pixels on Windows."""
    scale = window._get_window_scaling()
    width = min(preferred[0], max(1, int(window.winfo_screenwidth() / scale) - 32))
    height = min(preferred[1], max(1, int(window.winfo_screenheight() / scale) - 84))
    window.minsize(min(width, minimum[0]), min(height, minimum[1]))
    x = max(0, round((window.winfo_screenwidth() - width * scale) / 2))
    y = max(0, round((window.winfo_screenheight() - (height + 44) * scale) / 2))
    window.geometry(f'{width}x{height}+{x}+{y}')
    return width, height


def font_picker(app, panel, size):
    ctk.CTkLabel(panel, text='Velikost písma v PDF', font=app.font_button,
                 text_color=INK, anchor='w').grid(row=1, column=0, sticky='ew')
    controls = ctk.CTkFrame(panel, fg_color='transparent')
    controls.grid(row=2, column=0, sticky='ew', pady=(8, 10))
    controls.grid_columnconfigure(0, weight=1)
    value_label = ctk.CTkLabel(controls, width=80, font=app.font_button, text_color=INK)
    value_label.grid(row=0, column=1, padx=(10, 0))
    preview = ctk.CTkLabel(panel, text='Příběh začíná na další stránce…',
                          text_color=INK, fg_color=PAPER, corner_radius=12,
                          height=58, wraplength=500)

    def update_preview(value):
        value_label.configure(text=f'{value:.1f} pt')
        preview.configure(font=(app.font_family, round(value)))

    slider = ctk.CTkSlider(controls, from_=10, to=20, number_of_steps=100, variable=size,
                           command=update_preview, progress_color=GREEN, button_color=GREEN,
                           button_hover_color='#07544e', fg_color='#c5ded6', height=30)
    slider.grid(row=0, column=0, sticky='ew')
    slider.set(size.get())
    update_preview(slider.get())
    preview.grid(row=3, column=0, sticky='ew')


def preview_controls(window):
    player = PreviewPlayer()
    active = None
    reset = None

    def stop():
        nonlocal active, reset
        if reset is not None:
            window.after_cancel(reset)
            reset = None
        player.stop()
        if active is not None and active.winfo_exists():
            active.configure(text='Poslechnout')
        active = None

    def listen(button, path):
        nonlocal active, reset
        was_playing = active is button
        stop()
        if was_playing:
            return
        try:
            duration = player.play(path)
        except (OSError, RuntimeError, EOFError, wave.Error):
            messagebox.showerror('Ukázka hlasu', 'Ukázku se nepodařilo přehrát.', parent=window)
            return
        active = button
        button.configure(text='Zastavit')
        reset = window.after(duration + 100, stop)

    window.bind('<Destroy>', lambda event: player.stop() if event.widget is window else None, add='+')
    return listen, stop


def show_settings(app, *, after_save=None):
    if app.settings_window is not None and app.settings_window.winfo_exists():
        app.settings_window.focus()
        return
    window = ctk.CTkToplevel(app, fg_color=BG)
    app.settings_window = window
    window.title('Nastavení')
    fit_window(window, (690, 760), (580, 420))
    window.transient(app)
    window.grid_columnconfigure(0, weight=1)
    window.grid_rowconfigure(0, weight=1)
    panel = ctk.CTkScrollableFrame(window, fg_color=BG, corner_radius=0)
    panel.grid(row=0, column=0, sticky='nsew', padx=24, pady=(20, 8))
    panel.grid_columnconfigure(0, weight=1)
    ctk.CTkLabel(panel, text='Nastavení', font=app.font_head, text_color=INK,
                 anchor='w').grid(row=0, column=0, sticky='ew', pady=(0, 12))
    size = app.settings_size
    size.set(app.config_obj.font_size)
    font_picker(app, panel, size)
    ctk.CTkLabel(panel, text='Hlas audioknihy', font=app.font_button, text_color=INK,
                 anchor='w').grid(row=4, column=0, sticky='ew', pady=(15, 4))
    voice = app.settings_voice
    voice.set(app.config_obj.voice_mode)
    listen, stop = preview_controls(window)

    def close():
        stop()
        window.destroy()

    window.protocol('WM_DELETE_WINDOW', close)
    ctk.CTkLabel(panel, text='Ukázky jsou už nahrané. Poslech nic nestojí.',
                 font=(app.font_family, 16), text_color=MUTED, anchor='w').grid(
                     row=5, column=0, sticky='ew', pady=(0, 8))
    for row, mode, description in (
        (6, 'normal', 'Výchozí hlas pro delší knihy.'),
        (7, 'turbo', 'Výrazné čtení za polovinu ceny Eleven v4.'),
        (8, 'advanced', 'Výrazné podání dialogů a emocí.'),
        (9, 'flash', 'Rychlejší čtení s nižší spotřebou kreditů.'),
    ):
        item = ctk.CTkFrame(panel, fg_color=BG)
        item.grid(row=row, column=0, sticky='ew', pady=(0, 6))
        item.grid_columnconfigure(0, weight=1)
        ctk.CTkRadioButton(item, text=voice_label(app.config_obj, mode), variable=voice, value=mode,
                           font=app.font_body, text_color=INK, fg_color=GREEN, hover_color=GREEN,
                           radiobutton_width=26, radiobutton_height=26, height=32).grid(
                               row=0, column=0, sticky='w')
        path = preview_path(app.config_obj, mode)
        if path:
            button = app.button(item, 'Poslechnout', None, width=150, height=44, secondary=True)
            button.configure(command=lambda b=button, p=path: listen(b, p))
            button.grid(row=0, column=1, rowspan=2, sticky='e', padx=(8, 0))
        if mode in ('advanced', 'flash', 'turbo') and path:
            description = 'George. ' + description
        ctk.CTkLabel(item, text=description, font=(app.font_family, 15), text_color=MUTED,
                     wraplength=330, anchor='w', justify='left').grid(
                         row=1, column=0, sticky='ew', padx=(36, 0))
    ctk.CTkLabel(panel, text='Namluvení knihy se účtuje podle délky textu a tarifu služby. Překlad se účtuje zvlášť.',
                 font=(app.font_family, 15), text_color=MUTED, wraplength=520,
                 anchor='w', justify='left').grid(row=11, column=0, sticky='ew', pady=(4, 8))
    error = ctk.CTkLabel(panel, text='', text_color='#a23832', font=(app.font_family, 15), wraplength=520)
    def save():
        try:
            updated = replace(app.config_obj, font_size=round(size.get(), 1), voice_mode=voice.get())
            save_preferences(updated)
        except (OSError, ValueError):
            error.grid(row=12, column=0, sticky='ew')
            error.configure(text='Nastavení se nepodařilo uložit. Zkuste to prosím znovu.')
            return
        app.config_obj = updated
        close()
        if not app.busy:
            (after_save or app.show_start)()
    footer = ctk.CTkFrame(window, fg_color=BG)
    footer.grid(row=1, column=0, sticky='ew', padx=34, pady=(8, 26))
    app.button(footer, 'Uložit nastavení', save, width=196).pack(side='right')
    app.button(footer, 'Zpět', close, secondary=True).pack(side='left')
    window.after(50, window.grab_set)
