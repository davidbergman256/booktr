# BookTr

**[Stáhnout BookTr pro Windows](https://github.com/davidbergman256/booktr/releases/latest/download/BookTr-Windows-x64.zip)** · [Český návod](docs/rychly-start.md)

Klikněte na ZIP pravým tlačítkem, vyberte **Extrahovat vše** a v rozbalené
složce otevřete **BookTr.exe**. V **Klíče API** si nastavte jen služby, které
potřebujete. Ukázky všech čtyř hlasů najdete zdarma v **Nastavení**.

## Translating and listening

BookTr translates PDF books into Czech and creates chaptered audiobooks.
**Klíče API** lets you open each provider's key page, check access, save a
key in Windows Credential Manager or use it until quit. No keys are bundled.

BookTr translates each passage, then makes a separate editorial pass against
the original. Novels share a guide built from parallel readings of the entire
source. Each passage gets local context, including nearby paragraphs. A short
work that fits one request goes straight to drafting and review. The default
limits are 1,200 words, 100 entries and 12,000 characters for that shortcut.
Drafts and reviews have separate checkpoints. Reselect the PDF to resume or
to reprint a finished translation at a different font size.

The app separates a genuine cover from the opening text. The page reader
distinguishes chapter openings from sections, lists and form labels. It links
captions to pictures in reading order, even when a caption sits above its
picture. The main caption prints with the picture. BookTr preserves the artwork itself, so lettering
inside a drawing or a decorative cover can remain in the original language.
Detected tables reflow as grids of translated cells. Standalone equations
keep their transcribed notation. Check the grouping of fractions and any
labels that span several cells against the original.
Footnotes are translated once, linked at each reference, renumbered in reading
order and typeset at the foot of the new pages. Unresolved note references
stop the export. Before replacing a finished PDF, BookTr checks its printed
text, note links, image order, aspect ratios, visual matches and captions.
These checks catch many layout errors. Unusual page layouts and poor scans
still need human review.

BookTr narrates Czech books through Google Cloud or ElevenLabs. In
**Nastavení → Hlas audioknihy**, choose **Poslechnout** to compare recordings
of the same Czech passage. Playback is free. New installations select
**Google Chirp 3 HD · Gacrux**. **Eleven v4 Turbo**, **Eleven v4**,
and **Flash v2.5** share one ElevenLabs API key and use George or your configured ElevenLabs narrator. BookTr
uses only the selected service and stops if that voice is unavailable.

In **Audiokniha**, **Namluvit** or **Hlasy a ceny** opens a comparison of the four
voices, free samples and estimated remaining costs in Kč. Confirm the selected
voice using the button showing its price. See the
[measured speed and credit use](docs/research/2026-12-13-narration.md).

Translate a book once, then click **Vytvořit audioknihu** on the finished-book
screen. **Audiokniha** on the main screen also lists saved Czech books and offers
**Vybrat české PDF nebo text**. Narration reads the same reviewed paragraphs used in the PDF, so the
reader can switch between the printed book and audio. Narration does not rerun
language detection, translation, editorial review, or PDF layout. An existing
Czech PDF or text file can also be narrated directly.
The finished audiobook offers **Otevřít také PDF**. If narration is interrupted,
it resumes speech generation without translating the book again.

**Přehrát** opens the last saved recording in a local browser player with
chapters, speed controls and a bookmark. It works without API access, even
if another voice is now selected. **Otevřít v přehrávači** opens the M4B
in the default media app. Playback position depends on the browser allowing
local storage for the page.

### Listening in a car

Connect the USB stick and select **Na USB do auta** on the finished audiobook
or next to a saved recording in **Audiokniha**. Choose **Uložit na disk** with
the stick's drive letter, or **Vybrat disk nebo složku** to browse. Wait for
**MP3 jsou připravené** before safely ejecting the drive.

BookTr converts the existing recording locally, without another speech request.
It creates a separate album folder and numbers both the MP3 files and their track
tags. Each track lasts about 15 minutes. BookTr prefers known sentence and chapter
boundaries and uses quiet pauses when timing information is missing. A section
without a suitable break can run longer. In the car, open the book's folder,
turn off shuffle and single-track repeat, and play **001.mp3**.

## Run locally

On a Mac with a prepared checkout, double-click **BookTr.command**. It locates
the source relative to the launcher, including after a folder move. If the local
environment is missing, it uses uv or Python 3 with pip to install dependencies.

Choose **Přeložit knihu** and select a PDF. If no key is configured, the app
offers a masked field for an OpenAI API key. The key stays in memory until quit unless you choose to save it.
Translation sends text to OpenAI. For scans, illustrations and complex pages
it also sends a rendered page image and the page's text layer. These requests
incur API charges. Select the same PDF again to resume a saved job.

For a manual installation use Python 3.11 or newer with Tk support.

```sh
python -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m booktr
```

On Windows, use `.venv\Scripts\python.exe`. For unattended translation set
`OPENAI_API_KEY` in the private BookTr `.env` or fill in the private JSON file.
To generate audio, set a Google Cloud or ElevenLabs key for the selected voice.
The desktop app can also request a missing key for the current session.

## Speed and cost

BookTr reads straightforward single-column text locally. Other pages use
`model_vision` (default `gpt-6.1-terra`) to find reading order, notes and
illustrations. BookTr crops the art from the page locally. With enough
selectable text, it checks for missing words or Japanese and Chinese characters.
During translation, scans with little selectable text can incur a second
vision request. The model reviews the printed area using repeated lines in
the document as spelling clues. The completion screen lists source pages
flagged for review. The job's `pages.json` records corrections and uncertain
blocks under `scan_check`. Both readings can miss the same error.

Drafting and source-based review default to `gpt-6-luna` with reasoning
set to `none`. The reviewer returns only changes. A malformed edit or a likely
copied English passage triggers a focused retry. BookTr uses
[explicit prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)
for one-off GPT-6 passages to avoid paying to write unused cache entries.

`"translation_workers": "auto"` starts with eight available slots and uses
the account's reported limits to scale up or down, to a maximum of 160
simultaneous requests. OCR has a separate ceiling of 16. Rate-limit responses
slow all workers together. Set a numeric limit from 1 to 160 to constrain
parallelism. The app keeps completed work if interrupted.
A new layout uses the existing manuscript. When saved artwork is lost or
replaced, BookTr can regenerate it from the source. For scans it reuses OCR
only when the image, request and model settings still match.

BookTr recognizes the old default Luna/Sol and Luna/Terra configurations and
upgrades them in memory for new books, including the old default of 12 workers.
Set `"pin_models": true` to keep those model choices. Other
custom model pairs stay configured. Existing compatible jobs can reuse their
saved reviewer. The finished screen reports pages, pictures, notes, elapsed
time and an estimated API cost for this run. The local job's `usage.json`
records token counts by stage and OpenAI response and request IDs. BookTr
keeps a timestamped `usage-*.json` copy for runs with calls, so later offline
reprints cannot erase their records. These files contain no prompt or credential.
The estimate uses
[standard short-context prices](https://developers.openai.com/api/docs/pricing)
for known models. Missing usage or unknown prices leave the estimate blank.
Reprinting a matching completed job requires no new API key or model calls.
When artwork is missing, BookTr validates the saved pages individually, rebuilds
the damaged ones and checks the reconstructed book against the saved translation
before reusing editorial corrections.

## Private settings and command line

The installed app reads `%APPDATA%\BookTr\config.json` on Windows or
`~/Library/Application Support/BookTr/config.json` on macOS. `--config` and
`BOOKTR_CONFIG_FILE` select another private file. The app and cloud setup script
also read `.env` from that platform's BookTr application folder.
`BOOKTR_ENV_FILE` selects another private credentials file. Process environment
values override `.env`, which overrides credential fields in `config.json`.
The desktop app applies keys from the system vault and then any session-only overrides. The CLI uses the private file and environment settings. Keep credentials outside the checkout. Reader preferences are stored separately
and never contain keys.

```sh
python -m booktr --headless book.pdf --config config.json --font-size 18
python -m booktr --headless book.pdf --config config.json --audiobook --voice-mode normal
python -m booktr --estimate-audio "/path/to/saved-translation-job" --voice-mode flash
python -m booktr --audiobook-only "/path/to/saved-translation-job" --voice-mode flash
python -m booktr --audiobook-only "Kniha česky.pdf" --voice-mode turbo
python -m booktr --audiobook-only "Kniha česky.txt" --config config.json --voice-mode advanced
python -m booktr --self-test
```

`--audiobook-only` explicitly treats its input as Czech. Saved translation jobs
live in the app's `jobs` folder and contain `book.json` and `final.json`. Reusing
that job preserves chapter boundaries and footnotes without extracting the PDF
again. Selecting an unchanged PDF printed by BookTr also reopens its reviewed
text and recordings when both the PDF and manuscript match the saved checksums.
An existing independent import takes priority so an unfinished recording can resume.
Native PDFs with selectable text and TXT files need no OpenAI key.
Scanned PDF body pages may need transcription-only OCR, which requires an
OpenAI key. TXT files can use UTF-8 or UTF-16 with a byte-order mark.
Narration and AAC encoding overlap on long books. The exported M4B contains
chapter markers. Resuming reuses intact speech segments, and reopening a verified
audiobook skips both speech generation and encoding. Keep the matching
`.chapters.json` alongside the audio file for that fast path.

[Audiobook account setup and private provisioning](docs/audio-setup.md) describes
Google Cloud activation, authentication, ElevenLabs voice selection, live checks,
and short samples. Previously generated audio can be reopened without any keys.

## Verification and performance

Run the offline checks with the first three commands. The last command sends
your chosen PDF through the app engine with real provider billing. Use an
empty output folder to measure a fresh translation.

```sh
python -m pytest -q
python -m booktr --self-test
python tests/smoke_e2e.py
python scripts/benchmark_book.py book.pdf --output-dir outputs/benchmark
```

Check `benchmark-report.json` for the source hash, initial cache count, models,
timings, request IDs and estimated cost. In the job folder, `pages.json` shows
the extracted text and crops. `publication.json` records the exported PDF hash,
figure, caption and note checks. Review the PDF alongside the source to judge
the translation and see what the reader may have missed.

[Two live runs and their limitations](docs/research/2026-12-19-vision-trial.md)
cover a scanned article and a two-column paper. Earlier book benchmarks used
a different reader.

## Local macOS build

Run these commands from the checkout after installing the project.

```sh
.venv/bin/python -m pip install pyinstaller
.venv/bin/python -m PyInstaller --distpath dist/narrator --workpath outputs/local-build build/booktr.spec
dist/narrator/BookTr.app/Contents/MacOS/BookTr --self-test
open dist/narrator/BookTr.app
```

The local app uses ad hoc signing. The offline self-test exercises an actual
PDF through the OpenAI SDK with a mock transport, resume, typesetting and audio.

## Windows distribution

For the portable build, extract the whole **BookTr-Windows-x64.zip** once.
Open **BookTr.exe** next to the **runtime** folder. Windows needs no separate
Python or FFmpeg installation. Run **Verify.cmd** for an offline check of Tk,
the translation pipeline with simulated responses, illustrated PDF export,
M4B encoding, all four API recordings and both speech response formats. The
app respects
the [Windows Desktop location](https://learn.microsoft.com/en-us/windows/win32/api/shlobj_core/nf-shlobj_core-shgetknownfolderpath)
for redirected folders. New speech caches stay under
`%LOCALAPPDATA%\BookTr\audio` on Windows. Existing audio checkpoints remain usable.

Build locally from macOS or Windows with Python 3.12 and uv installed.

```sh
python scripts/build_windows_portable.py
```

This produces the unsigned x64 ZIP and its SHA-256 checksum in `dist`. The
builder uses the pinned Windows Python runtime, hash-locked wheels from
`build/windows-x64.lock` and a Unicode launcher compiled by Zig. It checks
native binaries, resources and archive integrity on every platform and runs
the packaged self-test when built on Windows. Use `--refresh-lock` when
intentionally updating dependencies. The release workflow includes the verified ZIP.

Use the ZIP for fast startup. The separate single-file build unpacks on launch.

GitHub Actions tests and builds `BookTr.exe`, including native Typst, CustomTkinter
assets and FFmpeg, then runs an offline PDF/M4B smoke test against the executable.
Private keys are configured after installation and never shipped in the artifact.

Pushes to `main` and pull requests produce Actions artifacts. A stable version tag
such as `v0.3.0` also publishes a GitHub Release after those checks pass, including
`BookTr-Windows-x64.zip`, `BookTr.exe` and `SHA256SUMS.txt`. The tag must match `project.version` in
`pyproject.toml`. To publish the next version, update that version on `main`,
optionally add `docs/releases/vX.Y.Z.md`, then create and push the matching tag.
The release stays a draft until all files are uploaded. Rerunning publication
preserves an already published release.

## Architecture

For Windows setup, release evidence, real PDF findings and open work, see the [engineering handoff](docs/windows-handoff.md).

- `engine/document.py`, `ingest.py`, `segment.py`: positioned source book and assets.
- `engine/stylesheet.py` builds shared book guidance.
- `engine/pipeline.py`: bounded draft → source-based editorial review workers.
- `engine/validation.py`, `checkpoints.py`, `state.py`: fidelity and durable resume.
- `engine/typeset.py` and `publication.py` produce and validate native PDFs.
- `audio/`: narration providers, Unicode-safe chunks, checkpoints and chapter exports.
- `gui.py`, `gui_settings.py`: accessible Czech desktop shell and reader preferences.

[Research and architecture rationale](docs/research/2026-10-01-translation-architecture.md)
links the primary literature and provider documentation used for this rebuild.
Scanned books use vision OCR, so transcription accuracy still depends on scan
quality. Uncertain note references stop publication for review.
