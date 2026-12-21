"""Czech API key setup shared by first use and the desktop library."""
from __future__ import annotations

import queue
import threading
import webbrowser
from tkinter import messagebox

import customtkinter as ctk

from .credentials import (ELEVEN, GOOGLE, GOOGLE_ENABLE, KEY_PAGES, NAMES, OPENAI,
                          VaultError, check_connection, valid_key)
from .gui_settings import BG, GREEN, INK, PAPER, fit_window

GUIDE = {
    OPENAI: ("Překlad a čtení stránek", "V projektu OpenAI vytvořte klíč přes Create new secret key. "
             "Překlad využívá kredit API. Předplatné ChatGPT jej nezahrnuje."),
    GOOGLE: ("Hlas Gacrux", "V projektu s fakturací zapněte Cloud Text-to-Speech API. "
             "Vytvořte klíč a omezte ho na tuto službu."),
    ELEVEN: ("Hlasy Flash, Eleven v4 a v4 Turbo", "Vytvořte klíč s oprávněním Text to Speech a čtením Voices a Models. "
             "Pro kontrolu kreditu povolte User → Read (user_read)."),
}


def open_help(parent, url):
    try:
        if webbrowser.open(url):
            return
    except (OSError, webbrowser.Error):
        pass
    messagebox.showinfo("Klíče API", "Otevřete v prohlížeči tuto adresu\n" + url, parent=parent)


def masked_entry(parent, app):
    # A CTk placeholder temporarily turns off masking. Keep the label separate.
    return ctk.CTkEntry(parent, show="•", height=46, font=app.font_body, exportselection=False)


def save_key(parent, keys, field, entry, remember):
    key = entry.get().strip()
    if not valid_key(field, key):
        entry.configure(border_color="#a23832")
        entry.focus_set()
        messagebox.showerror("Klíče API", f"Vložte pouze klíč pro {NAMES[field]}, bez mezer či názvu proměnné.",
                             parent=parent)
        return False
    try:
        keys.put(field, key, remember=remember)
    except VaultError:
        messagebox.showerror("Klíče API", "Klíč se nepodařilo uložit. Můžete ho použít jen do zavření programu.",
                             parent=parent)
        return False
    entry.delete(0, "end")
    return True


def show_keys(app, field=OPENAI):
    if app.key_window is not None and app.key_window.winfo_exists():
        app.key_window.focus()
        return
    window = ctk.CTkToplevel(app, fg_color=BG)
    app.key_window = window
    window.title("BookTr · Klíče API")
    fit_window(window, (720, 700), (600, 420))
    window.transient(app)
    window.grid_columnconfigure(0, weight=1)
    window.grid_rowconfigure(0, weight=1)
    panel = ctk.CTkScrollableFrame(window, fg_color=BG, corner_radius=0)
    panel.grid(row=0, column=0, sticky="nsew", padx=18, pady=(18, 0))
    panel.grid_columnconfigure(0, weight=1)
    keys = app.keys
    check_id = None

    def line(parent, text, **kwargs):
        return app.label(parent, text, anchor="w", wraplength=520, justify="left", **kwargs)

    line(panel, "Klíče API", large=True).pack(fill="x", padx=12)
    line(panel, "Stačí služby, které používáte. Na poslech ukázek ani hotových knih klíč nepotřebujete.",
         muted=True).pack(fill="x", padx=12, pady=(6, 16))
    chooser = ctk.CTkSegmentedButton(panel, values=list(NAMES.values()), font=app.font_body,
                                      fg_color='#e0eae7', unselected_color='#e0eae7', unselected_hover_color='#c5ded6',
                          text_color=INK, selected_color='#93d7c6', selected_hover_color="#80cabb", height=46)
    chooser.pack(fill="x", padx=12, pady=(0, 12))
    form = ctk.CTkFrame(panel, fg_color=PAPER, corner_radius=14)
    form.pack(fill="x", padx=12)
    entry = None

    def reset():
        nonlocal check_id
        check_id = None
        if entry is not None and entry.winfo_exists():
            entry.delete(0, "end")

    def close():
        reset()
        app.key_window = None
        window.destroy()

    def select(name):
        nonlocal entry
        reset()
        for widget in form.winfo_children():
            widget.destroy()
        selected = next(k for k, v in NAMES.items() if v == name)
        title, description = GUIDE[selected]
        line(form, title, font=app.font_button).pack(fill="x", padx=16, pady=(16, 3))
        line(form, description, muted=True).pack(fill="x", padx=16)
        links = ctk.CTkFrame(form, fg_color=PAPER)
        links.pack(fill="x", padx=16, pady=(10, 12))
        if selected == GOOGLE:
            app.button(links, "Zapnout službu", lambda: open_help(window, GOOGLE_ENABLE),
                       height=42, secondary=True).pack(side="left", padx=(0, 10))
        app.button(links, "Získat klíč", lambda: open_help(window, KEY_PAGES[selected]),
                   height=42, secondary=True).pack(side="left")
        state = line(form, "", muted=True)
        state.pack(fill="x", padx=16, pady=(0, 5))
        entry = masked_entry(form, app)
        entry.pack(fill="x", padx=16)
        controls = ctk.CTkFrame(form, fg_color=PAPER)
        controls.pack(fill="x", padx=16, pady=(12, 8))
        notice = line(form, "", font=(app.font_family, 16))
        notice.pack(fill="x", padx=16, pady=(0, 12))

        def display(text, success=True):
            notice.configure(text=text, text_color=GREEN if success else "#a23832")

        def refresh():
            state.configure(text=keys.status(selected, app.config_obj))
            if selected in keys.saved or selected in keys.session:
                forget_button.pack(side="right")
            else:
                forget_button.pack_forget()

        def save(remember):
            nonlocal check_id
            check_id = None
            verify_button.configure(state="normal")
            if save_key(window, keys, selected, entry, remember):
                refresh()
                display("Uloženo v systémovém úložišti klíčů." if remember else "Klíč je aktivní do zavření BookTr.")

        def forget():
            nonlocal check_id
            if not messagebox.askyesno("Zapomenout klíč", f"Odstranit klíč {name} z BookTr na tomto počítači? "
                                        "U poskytovatele zůstane platný.", parent=window):
                return
            check_id = None
            verify_button.configure(state="normal")
            try:
                keys.forget(selected)
            except VaultError:
                display("Klíč se nepodařilo odstranit z úložiště.", False)
                return
            entry.delete(0, "end")
            refresh()
            display("Klíč byl odstraněn z BookTr.")

        def verify():
            nonlocal check_id
            typed = entry.get().strip()
            effective = keys.apply(app.config_obj)
            value = typed or getattr(effective, selected)
            if not valid_key(selected, value):
                display("Vložte klíč pro tuto službu.", False)
                return
            check_id = token = object()
            verify_button.configure(state="disabled")
            display("Ověřuji přístup…")
            result = queue.SimpleQueue()
            config = app.config_obj

            def request():
                result.put(check_connection(selected, value, config))

            def poll():
                if token is not check_id:
                    return
                try:
                    success, message = result.get_nowait()
                except queue.Empty:
                    window.after(80, poll)
                    return
                verify_button.configure(state="normal")
                if typed == entry.get().strip():
                    display(message + (" Klíč ještě není uložený." if typed and success else ""), success)
                else:
                    display("Klíč se změnil. Ověřte ho znovu.", False)

            threading.Thread(target=request, name="booktr-verify", daemon=True).start()
            window.after(80, poll)

        if keys.vault is not None:
            app.button(controls, "Uložit klíč", lambda: save(True), height=46).pack(side="left", padx=(0, 10))
        app.button(controls, "Použít do zavření", lambda: save(False), height=46,
                   secondary=keys.vault is not None).pack(side="left")
        verify_button = app.button(controls, "Ověřit", verify, height=46, width=100, secondary=True)
        verify_button.pack(side="left", padx=(10, 0))
        forget_button = app.button(links, "Zapomenout", forget, secondary=True, height=42)
        refresh()
        display("Ověření načte jen seznam modelů nebo hlasů. Neodesílá text knihy.")

    chooser.configure(command=select)
    chooser.set(NAMES[field])
    select(NAMES[field])
    footer = ctk.CTkFrame(window, fg_color=BG)
    footer.grid(row=1, column=0, sticky="ew", padx=32, pady=(10, 18))
    app.button(footer, "Hotovo", close, height=48).pack(side="right")
    helper = ("Klíče se ukládají do systémového úložiště pro váš účet." if keys.vault is not None else
              "Úložiště není dostupné. Klíč zůstane jen v paměti.")
    app.label(footer, helper, muted=True, font=(app.font_family, 15), wraplength=332,
              justify="left", anchor="w").pack(side="left", fill="x", expand=True)
    window.protocol("WM_DELETE_WINDOW", close)
    window.bind("<Escape>", lambda event: close())
    window.after(50, window.grab_set)
