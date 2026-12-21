# Czech audiobook providers

## Choose a narrator

Open **Nastavení → Hlas audioknihy** and use **Poslechnout** to compare
four recordings of the same Czech passage, including dialogue, a year and a
footnote. The recordings are bundled with the app. Playing one costs nothing
and leaves your selection unchanged. Select the radio button for the narrator
you want and click **Uložit nastavení**.

| Mode | API narrator | Best starting point |
| --- | --- | --- |
| `normal` | Google Chirp 3 HD · Gacrux | Default for long books |
| `turbo` | ElevenLabs Eleven v4 Turbo · George | Half the v4 list price |
| `advanced` | ElevenLabs Eleven v4 · George | Expressive dialogue |
| `flash` | ElevenLabs Flash v2.5 · George | Fastest in our [chapter test](research/2026-12-13-narration.md) |

The selected model and narrator stay fixed throughout each job. If access
fails, BookTr saves finished segments, explains the issue and lets you choose
another voice. Selecting a new voice after an error waits for **Zkusit znovu**.
Different voices keep separate editions. Configured custom narrators replace
the applicable defaults. A mismatched demo is hidden.

## Private credentials

See the [Windows quick start in Czech](rychly-start.md). Click **Klíče API**,
select one service and use **Získat klíč**. Paste your key in the masked field.
**Ověřit** only checks the model or voice list. **Uložit klíč** saves it in
Windows Credential Manager. **Použít do zavření** keeps it in memory until quit.
**Zapomenout** removes the app's saved entry without revoking the provider key.
In the GUI a session key overrides a saved key, which overrides the private file
and environment settings. The CLI never reads the GUI vault.

Only the selected speech service needs a key for an existing Czech book.
If its key is missing, the app can prompt for it in a masked field and keep
it in memory until quit. Translation and scan OCR also require OpenAI access.
For persistent setup, the app and `scripts/cloud_setup.py` read a private `.env`
file from `%APPDATA%\BookTr\.env` on Windows,
`~/Library/Application Support/BookTr/.env` on macOS, or `~/.booktr/.env` on Linux.
Set `BOOKTR_ENV_FILE` to choose another private file. The app does not search the
checkout for credentials. Keep this file outside the repository. On macOS/Linux,
restrict it to its owner with `chmod 600`.

Supported entries are:

```dotenv
OPENAI_API_KEY=your-translation-key
GOOGLE_API_KEY=your-restricted-speech-key
GOOGLE_CLOUD_PROJECT=your-google-project
ELEVENLABS_API_KEY=your-restricted-elevenlabs-key
ELEVENLABS_VOICE_ID=your-czech-narrator-id
```

`GOOGLE_APPLICATION_CREDENTIALS` can point to a private service-account JSON file
instead of using a Google API key. Process environment values take priority over
`.env`, and `.env` takes priority over provider fields in the selected private
`config.json`. An explicit empty value clears a lower-priority value; an entry
without `=` is ignored. Values are literal: `${...}` is never expanded. Loading
this file does not change the process environment or write credentials into
reader preferences. Other configuration fields remain in `config.json`.

## Google Cloud

Use an existing project with billing enabled. Enable `texttospeech.googleapis.com`.
For local development, install the Google Cloud CLI and run:

```sh
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
python scripts/cloud_setup.py --config config.json --project YOUR_PROJECT_ID --provider google --enable-google-api
```

The provisioning script uses the administrator's existing OAuth credentials,
resolves the project number, enables the API, and waits for completion. It needs
`serviceusage.services.enable` and `resourcemanager.projects.get` permission.
Creating an API key additionally requires `apikeys.keys.create` and
`apikeys.keys.getKeyString`. The script does not change IAM or billing accounts.

For a Windows desktop installation, a key restricted to the Text-to-Speech API
avoids shipping an administrator's OAuth login. This command creates or reuses
the fixed `booktr-narrator` key, restricts it to Text-to-Speech, and saves the key
directly to the private configuration file without printing it:

```sh
python scripts/cloud_setup.py --config config.json --project YOUR_PROJECT_ID --provider google --create-google-key
```

Alternatively, set `google_credentials_file` to a dedicated service account's
JSON file, or use Application Default Credentials. Set `google_cloud_project`
to the billing/quota project. Keep private config and credentials outside Git.
BookTr reads `BOOKTR_CONFIG_FILE`, `GOOGLE_API_KEY`, `GOOGLE_CLOUD_PROJECT`, and
`GOOGLE_APPLICATION_CREDENTIALS` environment variables too. Reader preferences and
command output never contain API keys.

Verify availability without generating paid audio:

```sh
python scripts/cloud_setup.py --config config.json --provider google
```

## ElevenLabs

For George, configure `ELEVENLABS_API_KEY` with text-to-speech, voice-read and
model-read access. Enable **User → Read** for the desktop balance check.
Leave `ELEVENLABS_VOICE_ID` unset to use the default
multilingual voice George (`JBFqnCBsd6RMkjVDRZzb`). To use another voice, set
`elevenlabs_voice_id` in your private config or set `ELEVENLABS_VOICE_ID`.
Keep `elevenlabs_model` at `eleven_v4`. Turbo selects `eleven_v4_turbo` and Flash selects
`eleven_flash_v2_5`. All three use the same ElevenLabs API key. BookTr checks access to the selected model and
voice before sending any text.

Voice-library fees and account permissions vary. A successful voice lookup
alone cannot guarantee a paid generation. For insufficient credit or a
[quota error](https://elevenlabs.io/docs/help-center/technical/api-error-code-400-or-401),
BookTr offers a retry or a change of voice. It never purchases credits.

```sh
python scripts/cloud_setup.py --config config.json --provider elevenlabs
python scripts/cloud_setup.py --config config.json --provider both --sample-dir build/audio-samples
python scripts/cloud_setup.py --config config.json --provider both --sample-dir build/audio-samples --verify-encoding
```

The sample commands generate short Czech samples and therefore incur the
providers' normal character-based charges. Listen to these before a whole book.
`--verify-encoding` also checks the PCM format and encodes/decodes a chaptered
M4B locally without making additional provider requests.

With `audio_workers` set to `auto`, Google can run up to eight requests at a
time. ElevenLabs starts with one request and follows the concurrency limit
reported by the account for the selected model, up to eight. Set an integer
from 1 to 8 for a lower worker ceiling. BookTr limits how far the workers
can get ahead of the progress display. Stopping blocks new requests.
Requests already sent may still be billed. The app slows down on rate limits
and stops on a rejected key. A lost response after sending text stops the
job for manual retry because the service may already have charged for it.

## Read and listen to the same Czech book

The usual workflow is to translate an English or German book with **Přeložit
knihu**, read the resulting Czech PDF, then click **Vytvořit audioknihu** on the
finished-book screen. **Audiokniha** on the main screen also lists saved books.
BookTr narrates its reviewed Czech paragraphs directly, including
the translated chapter titles and footnotes. The saved translation and PDF stay
available while audio is generated. This path does not run language detection,
translation, review, OCR, or PDF layout and does not require an OpenAI key.

To narrate an already Czech PDF or TXT, select that file as the audio source.
BookTr treats these files as Czech and skips translation.
Native PDFs with selectable text need no OpenAI key. Scanned body pages can use transcription-only OCR with an OpenAI key. This
adds an OCR charge and never runs translation or review. Uncertain native footnote references
stop for correction. Plain text accepts UTF-8 (with or without a byte-order
mark), or UTF-16 with a byte-order mark.

The same choices are available without the desktop interface:

```sh
python -m booktr --estimate-audio "/path/to/saved-translation-job" --voice-mode flash
python -m booktr --audiobook-only "/path/to/saved-translation-job" --voice-mode flash
python -m booktr --audiobook-only "Kniha česky.txt" --voice-mode turbo
python -m booktr --audiobook-only "Kniha česky.pdf" --config config.json --voice-mode normal
python -m booktr --audiobook-only "Kniha česky.txt" --config config.json --voice-mode advanced
```

Saved translation jobs are directories under the app's `jobs` folder containing
`book.json` and the complete `final.json`. BookTr validates every paragraph,
chapter title, and footnote before requesting speech. If you select a PDF
printed by BookTr, even a renamed copy, BookTr checks the file and the reviewed
manuscript against the checksums saved at publication. An exact match reopens
the saved translation, including any speech segments you already paid for.
An existing independent import takes priority so you can resume a partial
recording. New or modified files have separate narration jobs. Changing the
narrator uses a separate audio cache.

`--headless original.pdf --audiobook` remains the combined translate-then-narrate
command. `--audiobook-only` selects narration alone and cannot be combined with
`--headless`, `--audiobook`, or the PDF-only `--font-size` option.

## Generation and exports

Chirp requests stay under 4,500 UTF-8 bytes and start at most 180 times
per minute. Eleven v4 and v4 Turbo use the dialogue endpoint with at most 1,800
characters per request. Flash uses the speech endpoint with at most 3,000
characters. Both pass neighboring context for continuity. The splitter
prefers complete sentences.

The narrator reads each footnote once, after the paragraph or heading with
its first reference. Internal markers are removed. The speech text includes
a pause after headings and captions and expands Roman chapter numbers.
The PDF and player keep the printed titles. Saved translations pass the same
checks for missing text and likely copied English prose as PDF output.

Each segment is saved as mono 16-bit PCM at 24 kHz. Voice, model and text
determine the checkpoint. ElevenLabs also uses the surrounding context.
Identical requests share a single checkpoint. BookTr rejects silent and
clearly incomplete long responses. This check cannot detect every omission.

FFmpeg encodes incoming audio in reading order as it arrives. When joining
clips, BookTr preserves all speech, smooths abrupt edges and adds only the
missing trailing quiet up to 220 ms at sentence breaks and one second at
chapter breaks. Chapter positions include these pauses. The app writes M4B
atomically and can rebuild from the cached segments after an encoding failure.
If AAC is unavailable, the fallback is a single WAV subject to the 4 GB
WAV limit. Streaming M4B bypasses that limit.

Keep the adjacent `.chapters.json` file. BookTr verifies the manifest against
a local receipt, then checks the audio checksum, book text, title and voice
before skipping a repeat export. The same library can recognize the finished
Czech PDF as the source of an existing, identical recording. Moving or damaging
the output still allows a local rebuild from intact checkpoints in the
original job.

## Listening

**Přehrát** in the library opens the last saved recording in your browser.
**Přehrát audioknihu** opens the same player immediately after export. Click
the play button or choose a chapter. The player reads the audio file directly
without a server, new speech requests or another copy of the audio. It saves
the position and speed in the current browser when local storage is available.
The small player page in BookTr's private `players` folder contains the audio
path and chapter names. Use **Otevřít v přehrávači** for the default media app.

To make a self-contained comparison of the four bundled voices, run
`python scripts/build_voice_comparison.py`. The resulting `dist/BookTr-Hlasy.html`
embeds the recordings. With the matching local M4B test editions available,
add `--examples dist/narrator/Audio` to include the longer readings too.

## Pricing

Use **Namluvit** or **Hlasy a ceny** in the library to see the cost in Kč
for each voice. Only distinct, uncached requests count toward the estimate.
The CLI option `--estimate-audio` returns the underlying list price in USD.
The [ElevenAPI list price](https://elevenlabs.io/pricing/api) uses input
characters, including spaces. OpenAI translation tokens are billed separately.
The desktop app checks the selected model and balance before paid narration.
For [Pay As You Go](https://elevenlabs.io/docs/overview/administration/pay-as-you-go),
compare the estimate in USD with the money available under **Subscription → ElevenAPI**.
The model multiplier alone cannot convert that balance to credits. BookTr shows
the reported credit balance separately and requires confirmation. It cannot
verify automatic top-ups or an individual key's spending limit. On other plans,
the desktop estimate for George rounds up each request using the returned model
rates when available. The command line runs without the desktop confirmation.
Custom narrators may carry additional fees. BookTr saves
the latest run in `audio-usage.json`, including actual credits when every
successful response supplied them. Your plan, retries and allowances
determine the invoice. Translation and OCR charges are separate.

## Service references

- [Google Chirp 3 HD and Czech voices](https://docs.cloud.google.com/text-to-speech/docs/chirp3-hd)
- [Google voice inventory](https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types)
- [Google quotas and 5,000-byte request limit](https://docs.cloud.google.com/text-to-speech/quotas)
- [Google speech pricing](https://cloud.google.com/text-to-speech/pricing)
- [Google authentication](https://docs.cloud.google.com/text-to-speech/docs/authentication)
- [Google API-key creation](https://docs.cloud.google.com/api-keys/docs/reference/rest/v2/projects.locations.keys/create)
- [Eleven v4, Czech language support, and concurrency](https://elevenlabs.io/docs/overview/models)
- [ElevenLabs dialogue API and reliability limit](https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert)
- [ElevenLabs speech API for Flash](https://elevenlabs.io/docs/api-reference/text-to-speech/convert)
- [ElevenLabs current API pricing](https://elevenlabs.io/pricing/api)
