"""USB car export dialog. All Tk operations stay on the main thread."""
import errno
from pathlib import Path
import queue
import threading
from tkinter import filedialog

import customtkinter as ctk

from .audio.usb import ExportError, export_mp3, removable_drives
from .gui_settings import BG, GREEN, fit_window


def show_usb(app, path):
    window = ctk.CTkToplevel(app, fg_color=BG)
    window.title("BookTr · MP3 do auta")
    window.transient(app)
    fit_window(window, (640, 410), (525, 385))
    window.grab_set()
    heading = app.label(window, "Audiokniha do auta", large=True)
    heading.pack(pady=(24, 10))
    text = app.label(window, "", wraplength=480, justify="center")
    text.pack(padx=18, pady=(0, 14))
    body = ctk.CTkFrame(window, fg_color=BG)
    body.pack(fill="both", expand=True, padx=32)
    footer = ctk.CTkFrame(window, fg_color=BG)
    footer.pack(side="bottom", pady=16)
    events = queue.Queue()
    cancel = threading.Event()
    running = False
    polling = None

    def close():
        if running:
            cancel.set()
            heading.configure(text="Zastavuji ukládání…")
            back.configure(state="disabled")
        else:
            window.destroy()

    window.protocol("WM_DELETE_WINDOW", close)
    back = app.button(footer, "Zpět", close, secondary=True, height=46)
    back.pack(side="right", padx=6)

    def choose():
        folder = filedialog.askdirectory(parent=window, mustexist=True,
                                         title="Vyberte USB disk nebo složku pro MP3")
        if folder:
            start(Path(folder))

    def drives(previous=None):
        nonlocal polling
        if running:
            return
        roots = removable_drives()
        if roots != previous:
            for widget in body.winfo_children():
                widget.destroy()
            if roots:
                for root in roots[:2]:
                    app.button(body, f"Uložit na disk {root.drive}", lambda r=root: start(r),
                               height=48).pack(fill="x", pady=3)
            else:
                app.label(body, "Připojte USB disk k počítači.", font=app.font_button).pack(pady=14)
            app.button(body, "Vybrat jiný disk nebo složku" if roots else "Vybrat disk nebo složku",
                       choose, secondary=bool(roots), height=46).pack(fill="x", pady=5)
        polling = window.after(1200, lambda: drives(roots))

    def start(folder):
        nonlocal running
        window.after_cancel(polling)
        removable = any(folder.is_relative_to(root) for root in removable_drives())
        running = True
        for widget in body.winfo_children():
            widget.destroy()
        heading.configure(text="Připravuji MP3")
        text.configure(text="Hledám přirozené pauzy ve vyprávění…")
        bar = ctk.CTkProgressBar(body, progress_color=GREEN, mode="indeterminate")
        bar.pack(fill="x", pady=16)
        bar.start()
        location = folder.drive or folder.name
        note = app.label(body, f"Ukládám na disk {location}" + ("\nDisk zatím neodpojujte." if removable else ""),
                         muted=True, wraplength=460)
        note.pack(pady=10)
        back.configure(text="Zrušit")

        def worker():
            try:
                result = export_mp3(path, folder, cancel=cancel,
                                    progress=lambda i, n: events.put(("progress", (i, n))))
            except InterruptedError:
                events.put(("cancelled", None))
            except ExportError as exc:
                events.put(("error", str(exc)))
            except OSError as exc:
                events.put(("error", "Na disku není dost místa." if exc.errno == errno.ENOSPC
                            else "Zkontrolujte připojení disku a zda na něj lze zapisovat."))
            except Exception:
                events.put(("error", "Zkontrolujte nahrávku a zkuste uložení znovu."))
            else:
                events.put(("done", result))

        def poll():
            nonlocal running
            while not events.empty():
                kind, value = events.get_nowait()
                if kind == "progress":
                    i, count = value
                    if count > 1:
                        bar.stop()
                        bar.configure(mode="determinate")
                        bar.set((i - 1) / count)
                    text.configure(text=f"Ukládám MP3 · část {i} z {count}")
                    continue
                bar.stop()
                bar.configure(mode="determinate")
                running = False
                if kind == "cancelled":
                    window.destroy()
                    return
                back.configure(text="Zavřít", state="normal")
                if kind == "error":
                    bar.pack_forget()
                    heading.configure(text="Uložení se nezdařilo")
                    text.configure(text=value)
                    note.configure(text="Původní audiokniha zůstala v počítači.")
                    app.button(footer, "Zkusit znovu", lambda: (close(), show_usb(app, path)),
                               height=46).pack(side="left", padx=6)
                    return
                target, count = value
                bar.set(1)
                heading.configure(text="MP3 jsou připravené")
                label = str(target)
                if len(label) > 82:
                    label = label[:10] + "…" + label[-70:]
                text.configure(text=f"Počet souborů MP3: {count}\n{label}")
                tip = "USB disk bezpečně vysuňte. " if removable else ""
                note.configure(text=tip + "V autě otevřete složku knihy a spusťte 001.mp3. "
                               "Vypněte náhodné přehrávání a opakování skladby.")
                app.button(footer, "Otevřít složku", lambda: app.open_path(target),
                           height=46).pack(side="left", padx=6)
                return
            window.after(100, poll)

        threading.Thread(target=worker, name="booktr-usb").start()
        window.after(100, poll)

    text.configure(text="Knihu uložím do jedné složky jako očíslované MP3 po přibližně "
                   "15 minutách. Převod je zdarma.")
    drives()
