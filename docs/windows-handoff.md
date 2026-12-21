# BookTr 0.4.0 · Windows engineering handoff

### Installed 5.1.2 edition · audiobook sharing

The configured Windows account uploads only after confirmation, using its existing Google Cloud login. The private EU bucket uses uniform access, enforced public access prevention and an eight-day deletion rule. Soft delete is disabled. Seven-day GET links grant access to anyone holding the URL. Keep them out of logs. Delete a specific object to revoke a link early.

The dedicated download service account has conditional object viewer access under `audio/` only. Its signing key lives in two local Windows Credential Manager entries under `BookTr / Audio downloads 1` and `BookTr / Audio downloads 2` because of the UTF-16 size limit. A new computer needs separate provisioning. Never bundle the key or export it to the repository. When rotating, retain the previous key in Google Cloud until all outstanding seven-day links expire unless compromise requires immediate revocation. Cloud usage is billed to the existing project.

For the newer working branch, see the [pipeline audit and Windows results](pipeline-audit.md). The published 0.4.0 baseline and its original handoff follow.

Start on `main`. The shipped baseline is [v0.4.0](https://github.com/davidbergman256/booktr/releases/tag/v0.4.0) at [f02622b](https://github.com/davidbergman256/booktr/commit/f02622b65bf51018c5c62a273bee63ac4cb89112). The temporary Windows branch used a manual test workflow. Main includes the tested application, automatic builds and tagged releases. The release is already public.

**First unfinished task:** finish a clean, unattended run on long camera-scanned books after confirming the intended provider account and budget. The last fresh attempts stopped when the API reported exhausted credit. Windows packaging was verified independently. The Mac job directories do not come with a clone.

## What matters to the reader

- The primary target is a Czech-speaking reader on Windows x64. Keep the path from choosing a PDF to reading a comfortable Czech book short. Favor a small, reliable pipeline over per-document rules. Roughly 95% usefulness was a design aspiration, never a measured accuracy figure.
- Preserve paragraphs, page-bottom notes with links, headings, printed illustrations and captions. Make type size easy to change without another translation bill. The reader cares about the text more than reproducing the physical layout.
- Camera scans are normal input. Expect sideways spreads, page curl, dark gutters, glare, hands, clips, neighboring pages and clipped lines. Drop the photographer's hand. Keep a hand printed in a camera manual. Handwriting transcription is outside the priority scope.
- Omit blank and fully black pages silently. For damaged text keep the readable fragments, show one … per continuous gap and put details in the report. Never fill gaps from context. A black frame can hide a missing printed page, so check pagination even when the frame is correctly omitted.
- Speech is optional. Current choices are Google Cloud Chirp 3 HD and ElevenLabs. Gemini narration is outside scope. Keep saved Czech text reusable and provider changes explicit. See [narration measurements](research/2026-12-13-narration.md).
- Prefer actual difficult PDFs and visual comparisons. A mocked service test can verify wiring. It cannot establish OCR or translation quality. Do not invent a clean run by combining failed attempts, manual edits and offline reprints.

## Windows startup and offline verification

For the reader, download [the portable ZIP](https://github.com/davidbergman256/booktr/releases/latest/download/BookTr-Windows-x64.zip), extract everything, and open BookTr.exe beside runtime. Verify.cmd checks the extracted installation. The separate single-file EXE unpacks on launch. See the [Czech guide](rychly-start.md).

For development use PowerShell in a clone with Python 3.12 x64 including Tcl/Tk. These commands do not call paid providers. Package installation requires internet access.

```powershell
git switch main
git pull --ff-only
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -e ".[dev]"
& $py scripts/check_public_files.py
& $py -m pytest -q -ra
& $py -m booktr --self-test
& $py -m booktr
```

Check the Czech home screen, 20 pt setting persistence, key masking and cancellation. The optional Windows-only command `& $py scripts/verify_windows_store.py` creates, replaces and removes a unique disposable Credential Manager entry. Use a clean test profile. The self-test uses local responses through the SDK, a small generated document, recorded speech samples and offline encoding. It checks PDF and M4B creation without a real key. Opening a new book for actual translation requires a funded provider.

### Evidence from Windows

- [Native Windows run](https://github.com/davidbergman256/booktr/actions/runs/50555034487) on Windows Server 2025 passed all 375 tests. Both executables passed self-tests. The ZIP extracted under `Knihy pro čtenáře`. The launcher opened a responsive 916 × 699 Czech window with no configured keys and closed normally. This was a hosted runner. A real Windows 10/11 laptop, high DPI and SmartScreen still merit a check.
- One GUI check skipped during a separate desktop subset. [Three isolated checks](https://github.com/davidbergman256/booktr/actions/runs/50555616403) passed against that exact packaged runtime, covering narration from saved text, the missing-key prompt and settings persistence.
- [Main build](https://github.com/davidbergman256/booktr/actions/runs/50625491835) passed. Its verified Windows binaries were published. The [tag workflow](https://github.com/davidbergman256/booktr/actions/runs/50628392401) also succeeded. Check [published sums](https://github.com/davidbergman256/booktr/releases/download/v0.4.0/SHA256SUMS.txt) with `Get-FileHash .\BookTr-Windows-x64.zip -Algorithm SHA256`. Different builds of the same source can have different hashes.
- [Build workflow](../.github/workflows/build-windows.yml) runs Linux checks, then tests, Credential Manager, PyInstaller, portable build, launch and credential scans on Windows. The portable builder requires uv and uses pinned Windows wheels. Main pushes produce workflow artifacts. A public release requires pushing a stable version tag matching pyproject.toml. Never replace an already published version to ship changed binaries. Verify Latest, both downloads and SHA256SUMS after publication.

## Pipeline and debugging map

Read [the architecture overview](../README.md#architecture) and [the original vision trial](research/2026-12-19-vision-trial.md). Historical prototype commands refer to earlier commits. Use scripts/benchmark_book.py today. The implementation is under src/booktr.

| Area | Inspect first | Invariant |
| --- | --- | --- |
| App, keys, settings | gui.py, gui_keys.py, credentials.py, config.py | No provider secrets bundled. Windows Credential Manager and temporary session keys are distinct. |
| Resume and spend | state.py, engine/__init__.py, engine/checkpoints.py, api.py, usage.py | Content-based jobs, atomic writes, per-call checkpoints, bounded concurrency. Keep PDFium access outside parallel API workers. |
| Reading | engine/ingest.py, scans.py, document.py | Simple text locally. Render scans and complex pages, survey orientation, split true spreads, crop original pixels, link notes, proofread. |
| Structure | engine/segment.py, contents.py | Preserve reading order, stable IDs and source pages. Match contents entries to actual headings. Recompute folios for each size. |
| Czech manuscript | engine/stylesheet.py, pipeline.py, translate.py, review.py, validation.py, merge.py | Shared style and local context. Review against original. Protect note tokens, identifiers, notation and gap counts. Keep drafts when review fails. |
| Output | engine/typeset.py, publication.py, assets/book.typ | Compile with Typst. Audit text, images, caption placement, note targets and contents before replacing a PDF. |
| Audio | audio/sources.py, service.py, providers.py | Reuse reviewed text. Test provider access separately from encoding and playback. |

Jobs live in `%APPDATA%\BookTr\jobs` on Windows. The benchmark uses its own output directory. Inspect source.pdf → pages.json and extraction-report.json → book.json → draft.json and patches.json → final.json → book.typ, book.pdf and publication.json. Check progress.json, chunks, assets, usage files and benchmark-report.json. A previous successful PDF can survive a failed attempt. Match the latest status and hashes. Preserve checkpoint fingerprints and avoid deleting evidence or forcing a whole book to run again for a layout change.

The OCR proofreader can make the same mistake twice. Native text overlap ignores order and some punctuation and digits. Hidden OCR itself can be wrong. Scans without selectable text have no independent native word score. Earlier local Apple Vision comparisons were diagnostic only. Inspect original page images against pages.json before blaming the translator. Then compare Czech text and rendered output. Look at names, equations, notes across page turns, caption order, text boxes, cropped line endings and image boundaries. Printed lettering inside preserved artwork can stay in the original language.

## Real-document evidence

The [20 public PDFs](research/real-pdf-regression.md) have source URLs, SHA-256 values and per-document observations. These were deliberately difficult sets. Counts below describe particular historical runs.

| Milestone | What happened |
| --- | --- |
| 5109615 | The vision prototype recovered structure missed by the old reader. Terra preserved details better than the cheaper trial on selected pages. |
| 7c7586e | Simplified extraction, review and reprint. The first mixed set exported 7/10 initially and 8/10 after one resume. A wrong surname survived a successful PDF audit. |
| e5ea1d4 | Same 93 pages exported 10/10 first try. Six looked usable in spot checks. Einstein, the Fort Vancouver poster, the Japanese gazette and archival correspondence needed review. 311 responses, estimated $0.8246. |
| Harder scans on e5ea1d4 | Only 2/10 exported across 117 pages. One ordinary resume recovered none of the eight failures. 236 responses including resumes, estimated $1.44. |
| Scan fixes around 0ad3964 | A revised selection exported 10/10. It included an Italian camera scan and a digital BLEU paper in place of two handwritten lecture sets. Two inputs were rerun fresh after fixes. 717 responses, estimated $1.46 for the reported runs. Do not compare this as the identical ten. |
| 6eefeb7 | Preserved gaps through both model passes, skipped black pages and linked contents to reflowed headings. |
| fdc89fc and f02622b | Independent blank verification, identical adjacent raster detection, contact-aware prose checks, improved heading recovery, emphasis rendering and structured quota errors. Windows build merged into main. |

The Italian camera page originally remained Italian and included the scanner's hand. The corrected export was Czech with two linked notes and zero figures. Writing Analytically retained six illustrations across twenty scans. Kodak Junior was a separate printed-hand control. The engineering exam's earlier three graphic regions became two images in a later run. Compare the actual panels before counting that as an improvement.

### Long books and interventions

- A heavily damaged 20th-century study of Jesus exposed a gap-loss bug. Of 32 unreadable spans, 13 initially lost their markers. The revised checks preserved all 32 on PDF scans 48, 80, 171 and 172. Scan 87 was nearly black and the printed page was missing. Review 169 for hand obstruction as well. The final checked layouts were 152 and 293 pages with 13 contents folios checked at each size.
- Nixey, English, 312 scans. The initial run stopped on 69. Manual blank classification affected 69, 77 and 175. Scans 15 and 16 were an exact repeated illustration list. The scan ended at the opening of the bibliography. The rest of the bibliography, notes and index were absent. There were 416 flagged gaps on 35 scans, 31 linked footnotes and 40 image crops. No scanner hands were found in that crop review. Glare and clipping remained, especially around 95–100. Raw exports were 171 and 312 pages. Hand-adjusted copies were 169 and 309 after removing the repeat and fixing the title and contents. All 19 chapter links needed matching.
- Mori, Italian, 258 scans. An unchanged publisher contact block stopped validation. A one-off retry expanded the telephone label in Czech. The new validator subsequently accepted the original address unchanged using saved responses. There were 23 gaps on scans 38, 54 and 89, 150 linked notes and one author portrait. The 159- and 309-page reading copies restored headings from scans 103, 118, 153 and 158 and corrected visible emphasis marks.
- Neither first long-book export was fully unattended. Reading-copy edits were local. The new blank check passed three blank and four content controls. The fresh partial run skipped the repeated scan and got past 69. An independent heading check recovered Mori 103. The original cached manuscripts passed 14 and 20 pt export checks offline. Those older cached pages still lacked four Mori headings. Full fresh validation of all fixes remains open.

## Paid runs, credentials and evidence

The historical benchmark used the Python OpenAI SDK with gpt-6.1-terra for vision and gpt-6-luna for drafting and review. Check current config and recorded model names before comparing. The benchmark loads config directly. Process environment overrides the private .env, which overrides JSON. An explicitly empty environment variable can clear a file value. BOOKTR_ENV_FILE and BOOKTR_CONFIG_FILE select private files. GUI saved keys override the file profile and session keys override saved keys. A working GUI key does not imply the CLI uses that key.

The original Nixey and Mori attempts and resumes logged 2,497 distinct request IDs, about $7.04 estimated from returned usage. Later partial runs and controls logged about $3.70. These are separate from the offline Windows tests. The provider returned HTTP 429 with type `insufficient_quota` and code `credit_balance_exhausted`. The account dashboard appeared inconsistent with this. Attribution was never reconciled. A different project, credential source or endpoint is possible. No conclusion was reached about the balance of a particular account.

Before another paid run, verify the intended key source, SDK base URL, organization, project, date filters and budget privately. Never print keys or headers. Distinguish an exhausted balance from temporary throttling. Use a small authorized real PDF first and reconcile a request ID privately. Do not ask for a refill based solely on a local error. Never publish scans, manuscripts, contact details, account identifiers, raw receipts, private configuration or job directories.

### Suggested next run on Windows

1. Reproduce the offline tests and verify the installed ZIP on an ordinary Windows account. Check display scaling, Czech paths and resizing a saved book without credentials.
2. With paid testing authorized, choose a real input outside the checkout. Use a new directory for a fresh test. The next command sends document data to the configured provider and can incur charges.

```powershell
$source = Read-Host "Full path to an approved PDF"
$out = Join-Path $env:LOCALAPPDATA ("BookTr-trials\" + [guid]::NewGuid().ToString())
& $py scripts/benchmark_book.py $source --output-dir $out
```

3. Record input hash, commit, settings, initial cache count, first failure, per-stage usage, output hash and visual findings. Save a copy of the report before resuming with the same source and directory. Separate new requests from reprints. Check the same manuscript at 14 and 20 pt with zero new calls.
4. Prioritize blank sheets with hands, printed hands, exact repeats, contact blocks, note continuations and missing top-of-page headings. The recovery path requires consistent printed-to-PDF offsets and independent visible heading text. Do not force a match from contents alone. Preserve borderline examples as review cases.
5. If the private originals are unavailable, use the public set. Report the changed sample explicitly. Keep the implementation small and fix shared causes. Never hard-code book titles, page numbers or expected translations.

### Local evidence index

The original development machine kept ignored folders under outputs. Useful names are difficult-10, verified-10, scan-10, scan-fixes, booktr-1-test, jesus-magician, jesus-revised/final, nixey-mori and ready-040. The latter contains partial jobs, verification logs and offline replays. The Windows ZIP does not carry any of them. A private transfer of approved files would be required to resume those exact jobs on another machine.
