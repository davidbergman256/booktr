# BookTr 5.1 on Windows

Run `BookTr.exe` from its own extracted folder. The Windows vault, setup and data handling described in [Document AI for Windows](document-ai.md) still apply. The 5.1 marker in `tessdata/document-ai` selects `%APPDATA%\BookTr\jobs-v51`. Old job and delivery directories are independent except for the user's shared export preference. The normal packaging command is `python scripts/build_windows_portable.py --document-ai`. This trial reused the 5.0.1 portable runtime and launcher, copied in the updated application and checked all source files and the resulting archive.

## What changed

- Google line offsets connect words to token boxes and confidence evidence. The unit of reassignment is a whitespace-delimited word in the upright sheet. Unboxed tokens can still be counted. Tesseract fallback has coarser line geometry in this verification pass.
- The independent Terra review receives the original image, current blocks, selected word positions, neighboring context, printed contents and document-wide margin frequencies. It runs on flagged pages. It may restore a mistaken header exclusion, identify a note continuation, or partition mixed blocks into caption and prose. Range edits must account for every input word once. Narrow outer fragments can be explicitly excluded. Failed local checks keep the initial reading and issue warnings.
- The page audit checks ID coverage before and after structural changes. It cannot certify the OCR text, accepted substitutions, exclusion semantics or translation. The reviewer uses another request to the same vision model, so correlated errors remain possible.
- A whole-book outline relates printed contents to heading candidates in the source language. Only existing forward targets can become links. Typst resolves their new folios and the PDF audit checks rendered text and destinations. Unresolved rows can remain plain text. The back-of-book index still uses printed references.
- Page evidence and actions are available in the job's `chunks`, `pages.json`, `extraction-report.json`, `outline.json` and `publication.json`. These files contain book material. Keep them private.

## Frozen comparison

The runner processed all 258 sheets of Mori and all 246 of Koci through both packaged engines. One fresh job per book and build, paired concurrently, using live APIs. No external recovery or edits. The launcher self-test succeeded and 481 tests passed against the packaged 5.1 code. Both packages and the source PDFs matched their hashes before and after the batch. All four outputs passed publication checks. The review included rendered pages, all skipped sheets and bilingual samples.

| Metric | Mori 5.0.1 | Mori 5.1 | Koci 5.0.1 | Koci 5.1 |
|---|---:|---:|---:|---:|
| Seconds to export | 323.52 | 351.51 | 331.05 | 348.89 |
| Main chapter openings promoted | 0 | 6 | 0 | 9 |
| Linked contents rows | 0 | 54 | 0 | 14 |
| Linked notes | 145 | 150 | 356 | 350 |
| Unlinked blocks classified as notes | 18 | 2 | 62 | 38 |
| Cross-sheet note continuations joined | 0 | 14 | 0 | 1 |
| Sheets using Tesseract after Google HTTP 429 | 19 | 20 | 30 | 31 |
| Fallback translation entries | 0 | 0 | 4 | 3 |

Baseline headings were present in the text as sections. Detached blocks count detected fragments, not all original notes. On 194 Italian and 180 English sheets with identical raster, provider, OCR line text, boxes and rounded confidence, unlinked blocks declined from 12 to 2 and from 29 to 24 respectively. The English improvement is less conclusive. Koci has four grouped contents folios and one unlinked part title. Three fallback entries remain on PDF pages 29, 46 and 82. The provided scan ends during the index. Neither the delivery check nor sampled review is an exhaustive proofread.

The paired report is local under `outputs/paired51/Report.html`. The two archive SHA-256 values are `c79ad927cc002c6c96c64d6e3642abdeaab21b771b45b54d025ccd352b80e2b8` (5.0.1) and `442c2944e32ea2ac5a763c662eed29c2f50a49da2b0bade57c31ea7af0f6cccd` (5.1).
