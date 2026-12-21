# PyInstaller spec — jeden soubor BookTr.exe s přibalenou typst binárkou.
# Build: pyinstaller build/booktr.spec   (na Windows; viz .github/workflows)
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

spec_dir = SPECPATH  # noqa: F821 — PyInstaller jej injektuje
repo = os.path.dirname(spec_dir)

assets = os.path.join(repo, "src", "booktr", "assets")
datas = [(os.path.join(assets, name), "booktr/assets") for name in ("book.typ", "player.html")]
datas += [(os.path.join(assets, "voices", name), "booktr/assets/voices")
          for name in ("chirp-Gacrux.wav", "eleven-v4-turbo.wav", "eleven-v4.wav", "eleven-flash.wav")]
datas += collect_data_files("customtkinter")
datas += collect_data_files("imageio_ffmpeg")
binaries = collect_dynamic_libs("typst")
typst_exe = os.path.join(repo, "typst", "typst.exe")
if os.path.isfile(typst_exe):
    binaries.append((typst_exe, "typst"))

a = Analysis(  # noqa: F821
    # launcher, ne __main__.py — ten jako top-level skript nemá balíček
    # a jeho relativní importy okamžitě spadnou
    [os.path.join(spec_dir, "launch.py")],
    pathex=[os.path.join(repo, "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=["booktr.gui", "booktr.gui_settings", "booktr.gui_keys",
                   "google.auth", "google.auth.transport.requests", "typst", "imageio_ffmpeg",
                   "imageio_ffmpeg.binaries"],
)
pyz = PYZ(a.pure)  # noqa: F821
mac = sys.platform == "darwin"
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    *([] if mac else [a.binaries, a.datas]),
    exclude_binaries=mac,
    name="BookTr",
    console=False,
    upx=False,
)

if mac:
    collection = COLLECT(exe, a.binaries, a.datas, name="BookTr", upx=False)
    app = BUNDLE(collection, name="BookTr.app", bundle_identifier="com.davidbergman.booktr")
