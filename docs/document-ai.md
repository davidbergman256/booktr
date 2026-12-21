# BookTr V5 for Windows

The current `--document-ai` build produces [V5.1](document-ai-5.1.md). This page records the frozen V5.0.1 setup and baseline.

## Installation and credentials

Extract `BookTr-Windows-V5.0.1.zip` in its own folder and run `BookTr.exe`. The app uses the existing BookTr OpenAI login and preferences. Job checkpoints live in `%APPDATA%\BookTr\jobs-v5`. The export folder is shared. V5.0.1 numbers same-title exports, preserves existing warning files and can reuse an unchanged PDF from the same job.

Google Document AI receives the upright scans at the EU processor. OpenAI also receives images for the survey and layout, plus source text for translation and review. Job files contain scans, OCR responses, and translations. Treat the job directory as private. Neither the cloud CLI nor a Google login is embedded in the ZIP.

On a new Windows account install the Google Cloud CLI, make `gcloud.cmd` available on PATH and run `Connect Google.cmd`. Sign in with an account that can access project `booktr-ocr-benchmark` and its EU OCR processor of the same name. The helper uses a temporary CLI profile, requests the cloud-platform scope and saves a renewable user login in Windows Credential Manager under `BookTr / Document AI`. This is a personal setup tied to that project. Removing the vault entry disconnects this Windows user after restart. A missing login or failed request permits local fallback.

## Reader

Build from source using `python scripts/build_windows_portable.py --document-ai` with the normal Windows packaging dependencies. The edition marker is `runtime/Lib/site-packages/tessdata/document-ai`. A regular build keeps its existing reader.

1. Survey and rotate the intact sheet. Google Enterprise Document OCR uses `pretrained-ocr-v2.1-2024-08-07`. Cache the full document, including tokens, geometry and confidence, in `chunks/evidence-ocr-<sha256>.json`. Low confidence can trigger a second Tesseract reading. The model receives line boxes, text, confidence and any secondary text. Raw word metadata remains available locally.
2. Terra assigns reading order, block types, note anchors and illustrations by numbered line range. Python resolves overlaps, restores unassigned lines and retains unanchored notes in the text. A separate Terra request checks disputed low-confidence edits against the scan. Normalized small edits can pass directly. Short marginal headers and folios, noise and lettering inside art may be excluded. Inspect `chunks/layout-p*.json` for the plan, retained spans, explicit exclusions and restored IDs.
3. Existing segmentation, Luna translation and review, Typst publication and PDF checks run on the reconstructed manuscript. Look for an adjacent Czech `.kontrola.txt` when the app reports a recovery. A simpler layout can keep notes as numbered endnotes if the rich layout fails validation.

Line accounting detects missing or duplicate assignments. It cannot catch text missed by the OCR provider, mistaken exclusions, incorrect reading order or mistranslation. Systemic errors such as an unavailable translation account can still stop the job.

## Windows verification

The frozen V5 package (SHA-256 `ae43feb89c39a13ff8685df35a0a7bd78bf1896a906b2b79724d15b9cad7bae4`) passed 467 tests. The portable Windows launcher and dependencies were reused from the verified OCRFirst runtime with updated application source and a separate V5 job directory. This was an incremental Windows package build.

One fresh live job per PDF ran through the packaged engine, up to four at once. The harness verified package and input hashes before and after the batch. No external retries or changes. The 17 short real scans comprised 93 sheets in English and German. All 17 produced audited Czech PDFs in 198 seconds. Visual checks and bilingual samples rated 7 of 7 regression documents and 9 of 10 unseen documents readable. Eleven PDFs had warnings. This tests the engine with a separate launcher self-test. A long book and sustained GUI run remain untested.

Google provided 93 inventories. Tesseract added secondary readings on five sheets. Every one of 5,130 OCR line IDs was assigned exactly once or explicitly excluded (247). Terra handled vision, including disputed lines. Luna translated and reviewed. All 44 linked notes survived publication. Four unanchored notes stayed inline. Some verse numbers, running heads and other marginal material remain in the output.

The partial result was the German Darwin excerpt F4013, sheet 4. A narrow caption shares seven OCR lines with body text. The guard retained the prose, leaving a mixed caption in Czech. The raw word boxes survive in the job. A future reader should support assigning separate ranges of word IDs within a single OCR line and checking that the resulting ranges conserve the original words.

The two Yosemite issues had the same generated export name. V5.0.1 (SHA-256 `c79ad927cc002c6c96c64d6e3642abdeaab21b771b45b54d025ccd352b80e2b8`) changes only the packaged typeset module. All 470 tests and the launcher self-test passed. Re-exporting the two saved manuscripts to one folder and repeating both exports retained two distinct PDFs with the expected audits and one matching warning file. The live batch was not repeated for this export change.
