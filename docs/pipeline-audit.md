# Windows pipeline audit

See [Document AI for Windows](document-ai.md) for the V5 reader, release checks and limits.

## OCR-first Windows trial

The separate OCR-first package changes the reading and publication steps described below. Build with `python scripts/build_windows_portable.py --ocr-first` on a host with uv. The build downloads and checks the Windows x64 Tesseract wheel, language files and license via `scripts/install_windows_ocr.py`. The shipped English data file enables the reader. This version uses `%APPDATA%/BookTr/jobs-ocr` for jobs and shares the normal API settings and export preferences. Extract it into its own folder.

OpenAI still receives page images for the initial orientation and layout survey. BookTr reads the intact upright sheet using embedded text or bundled Tesseract. For prose, vision assigns numbered lines to blocks and proposes corrections. For complex layouts the model can still produce a fresh transcription using the independent reading as a reference. A page-level failure can fall back to usable plain text with a warning. A publication failure can trigger a simplified PDF with numbered endnotes and a separate verification pass. Inspect the Czech `.kontrola.txt` alongside the PDF when present.

### Frozen trial results

The Windows engine ran 16 fresh jobs against the live API without manual recovery. Visual review of rendered pages and bilingual spot checks found 10 readable results on the previous ten scans (formerly seven) and five on six additional scans. Three readable PDFs had warnings. Of 107 source sheets, 66 used Tesseract and 41 used a PDF text layer. Only English and German inputs were exercised. The desktop launch was checked separately.

The partial result illustrates a remaining risk. On sheet 2 of *The Black Cat*, OCR found both halves of a spread. The structured reading retained anchored notes but dropped the left half, including the opening lines. Low overlap triggered a warning. Publication verified the resulting manuscript, which was already incomplete. A full-book test and exhaustive translation review remain outstanding.

### OCR coverage revision

The next OCR-first revision checks both numbered alignment and fresh layouts before saving the page. It counts normalized five-character fragments from the independent transcription against body text, note text, continuations and cover lettering. It checks short spans as well as overall coverage. A failed check restores the whole independent reading in its original order, keeps image assets and writes the rejected method, match ratio and first suspect offset in `reader_pages`. A Czech warning points to the source sheet. The extraction fingerprint changes to invalidate stale readings.

The check is approximate. It cannot certify every word. Very short or low-confidence OCR is excluded. On the original failed spread, replaying the saved layout against the same scanned image rejected the incomplete reading and retained the 846-word OCR. That was an extraction regression check only.

The frozen package `BookTr-Windows-OCRCoverage.zip` (SHA-256 `0902a306d0cd1b78783b1b5b9c387f2189fb68567662a89b93b936b0c7afe53d`) completed ten new live jobs. Of 56 scanned sheets, 40 used local OCR and 16 used PDF text. The sample review found two readable without warnings, seven readable with warnings and one partial. On 34 of 37 rejected layouts the first suspect window began within the first 35 normalized characters. Repeated headers often triggered the rejection. On the partial result the saved layout separated 12 notes, but the plain OCR fallback inserted editorial commentary between two parts of one poem. Future work should preserve verified layout and distinguish repeated margins from body text when accounting for omissions. No tuning or reruns were performed on these ten files.

## Standard package

This working branch follows the 0.4.0 portable application. It has no dependency on the July OCR build. The current pipeline has two different kinds of evidence. A model interprets what the source means. Code verifies that the output preserves structure, anchors, assets and the reviewed manuscript.

## Decisions from input to delivery

| Stage | Decision and recovery | Stop condition |
| --- | --- | --- |
| Select and open | Copy the PDF to a content-addressed job. Verify the source hash. Keep paid checkpoints separate from output files. | Unreadable PDF, missing storage or an unverifiable copy. |
| Read | Use the native text path for simple layouts. For complex pages, render and send the sheet to vision. On camera scans, survey orientation, page layout and printed art before transcription. Ask vision to resolve disputed art and image-only blank pages. | A document that yields no body cannot masquerade as a translation. |
| Check the scan | Proofread against enlarged print. A malformed second pass retains the first usable reading with a warning. If a page cannot be transcribed or still has omissions, try verified line recovery for prose. When that fails in a longer document, keep the page as a full scan with a Czech label. Unreadable spans stay marked. | A single-page source without usable text, invalid source graph or missing asset blocks publication. |
| Repeated pages | Compare candidate consecutive runs using OCR similarity. Only omit a run when every image pair receives positive visual confirmation. Keep both runs on uncertainty and retain all source checkpoints. A single repeated page stays in place. | No decision about repetition can by itself stop the job. |
| Structure and language | Respect explicit visual prose, caption, heading, title, diagram and table labels. Use position for placement. Before bypassing translation, require Czech votes on representative samples and on passages spanning the full manuscript, including notes. | Unresolved IDs, lost note anchors or a body consisting entirely of placeholders. |
| Style and translation | A failed style guide gets generic Czech instructions. Retain valid rows, retry malformed rows and split bounded groups. A localized invalid translation keeps the source with a visible Czech label. A failed review can retain the valid draft with a warning. | No translated body after failures, or no usable body review. Service authentication, exhausted credit, persistent transport failure and cancellation propagate. |
| Editorial check | Unchanged text, long copied phrases and severe shortening route entries to a bilingual editor. There are no publisher lists or English grammar rules deciding whether a citation is acceptable. A disputed correction gets one comparison of the two reviewed versions. If neither is usable, keep and flag the original. | Unverified copied prose cannot pass through an unrelated saved job. Approvals bind the exact ID, source and Czech text. |
| Merge and print | Validate every ID, opaque constant, gap count and note token. Check the compiled PDF against the reviewed manuscript, image content, note links and contents destinations. If extraction duplicates combining accents, recheck glyph positions and advances, then require full text equality again. | Missing text, art, broken links, corrupted output or a locked destination. Preserve the last published PDF. |
| Deliver and narrate | Show a Czech warning and a direct report button when needed. Write a matching .kontrola.txt beside the PDF with source pages. Keep the report inside the job too. Block speech from a saved translation containing original-only scans or passages. | An audio failure remains separate from the delivered PDF. |

## Recovering prose from a scan

A failed layout survey still allows normal transcription. A refusal, truncated answer or persistent layout error on a prose page can trigger a separate check. Use the existing PDF text first. If it is too short, a Windows installation can supply rough lines through its local OCR engine. This step is optional, runs on the upright image, and has a 20-second timeout per invocation. Missing OCR language support or a blocked PowerShell process can leave no useful local evidence.

Vision receives the image and the numbered lines together. It must confirm the text-only layout, supply corrections and place every line exactly once, including explicit omissions for margins and noise. The parser rejects overlaps, unknown corrections, gaps and large reductions. The usual PDF text coverage check still applies. These checks cover the supplied lines. They cannot detect every line that both readers missed. A survey reporting printed art disables this fallback. Service failures still propagate.

The extraction report records the source and trigger in `recovered_pages`. The Czech report calls attention to recovered pages even when validation succeeds. Recovery uses its own prompt-bound visual checkpoint. Published books retain their existing reader fingerprint.

## Boundaries worth keeping

- Byte, geometry and text comparisons are appropriate for structure and for selecting which entries need review. Similarity alone is insufficient evidence to delete content.
- A readable PDF can still contain mistakes. The publication audit compares against the extracted manuscript. It cannot prove the OCR saw every line or that the translation preserved all meaning. Vision can also miss or misclassify art.
- A retained source scan can contain hands, margins or neighboring text from the original. A report refers to the input PDF page, since Czech reflow changes all printed page numbers.
- A normal reprint keeps the same accepted work. Unfinished runs retain independent valid checkpoints. Changes to models or source material can cause new paid requests. Existing completed editions are not force-reprocessed by this upgrade.
- The editor and visual checks are bounded. A per-document exception based on a title, publisher, filename or one page number is a regression. Add a general invariant and a negative control instead.

## Evaluation

Use a fresh job directory for every live trial. Choose test inputs before examining results and record all failures. Count PDF delivery, marked original text, scan warnings and structural failures separately. Identify manual edits and offline replay as distinct experiments. Never combine runs into a successful first attempt.

The offline suite includes injected failures for malformed rows, content refusals, truncation, invalid editor decisions, unreadable scans, proofreader errors, bad guides, service failures, canceled requests, stale approvals and duplicate visual evidence. It opens the resulting PDFs and checks the reader report. It also checks that a real extra or missing base letter still fails when a combining accent is present.

### Live Windows comparison set

The ten inputs below were selected before looking at the results. They differ from the examples in the historical [PDF regression set](research/real-pdf-regression.md). They are public inputs acquired for this test. They are a small sample and some share a layout. The initial result was 9 of 10 delivered. Each trial used an empty job and live model requests. Successful results were reopened and audited. Warnings include uncertain transcription.

| Source | Input pages | Output pages | Warnings | SHA-256 of input |
| --- | ---: | ---: | ---: | --- |
| [en-0087_read.pdf](https://storybookscanada.ca/pdf/en/en-0087_read.pdf) | 10 | 5 | 0 | db1909915924dce2db06788d4cb8d622260ad99b803e034897500815f145f070 |
| [fr-0327_counting.pdf](https://storybookscanada.ca/pdf/fr/fr-0327_counting.pdf) | 10 | 5 | 0 | bb2d56563292a3e0ab00332b9e99004c65fe78a03b9b0957162dc1ecc97b7391 |
| [es-0156_hungry.pdf](https://storybookscanada.ca/pdf/es/es-0156_hungry.pdf) | 7 | 3 | 0 | bb9ae47857a88cfd371139ec615d858e6fd1a236a1caed2359ca2c646593623f |
| [de-0302_fire.pdf](https://storybookscanada.ca/pdf/de/de-0302_fire.pdf) | 10 | 6 | 0 | c6edcecb119e3f0cea3c40b40729b391f776719e83acd6a789f4f73612147e6d |
| [104-10165-10126.pdf](https://www.archives.gov/files/research/jfk/releases/2022/104-10165-10126.pdf) | 10 | 5 | 8 | 653e85a46743312e4ee89acd75fd187f3401f72e3a86c290de3ee0dfdb486a70 |
| [104-10165-10127.pdf](https://www.archives.gov/files/research/jfk/releases/2022/104-10165-10127.pdf) | 8 | 5 | 5 | 78ae0a8adc512b45445e6bdd7b9a1d6b7159e929933f1269ea7ab29faed6f25b |
| [P02-1041.pdf](https://aclanthology.org/P02-1041.pdf) | 8 | 13 | 0 | e84e8356f1da41cc6620f37887b187e7e2b1fc4b6204cdc1ae85628877b292f3 |
| [P79-1002.pdf](https://aclanthology.org/P79-1002.pdf) | 6 | 10 | 1 | ff4a145c6247d4401f7dfa4ed7f826747360ea160a468b63aeda01a532d5882f |
| [P02-1042.pdf](https://aclanthology.org/P02-1042.pdf) | 8 | Blocked at PDF audit | — | 9a17ba7397c817032c5625d1b942c4e83c2ccaf9f053cfb7b55bbb523f8f1d12 |
| [P79-1003.pdf](https://aclanthology.org/P79-1003.pdf) | 6 | 13 | 2 | 3f2cdaf2bb6589072ad22fcd6d052f0724704f270a20b824c59642a9658b7ff4 |

The failed research paper exposed a PDF extraction error. The visible base letter and its zero-width accent both mapped to a complete character cluster. After adding physical glyph verification, a new paid run of the same PDF delivered 13 pages with three images and eleven linked notes. An additional illustrated title was tested at the same time. Neither run changes the original score.

| Follow-up source | Input pages | Output pages | Warnings | SHA-256 of input |
| --- | ---: | ---: | ---: | --- |
| [en-0003_clothes.pdf](https://storybookscanada.ca/pdf/en/en-0003_clothes.pdf) | 10 | 5 | 0 | 6eb467a2d141ff6a3ce029815a145ceec0c6fcbe137e2b7195f021051924f381 |
| [P02-1042.pdf](https://aclanthology.org/P02-1042.pdf) | 8 | 13 | 0 | 9a17ba7397c817032c5625d1b942c4e83c2ccaf9f053cfb7b55bbb523f8f1d12 |

The last page of each six-page paper was visually checked and found blank. Spot checks included illustrations, repeated dialogue, numerical expressions and Czech prose. The audit does not establish a language quality score. No source PDFs or generated translations are checked into the repository.

### Long camera-scan runs on Windows

Both runs started with the same 376-page English book, zero native characters and zero saved checkpoints. The harness supplied a path via the desktop file chooser and watched completion. It did not modify any job, answer model questions or patch output during either run. The same source ends partway through the notes. Completion refers to the supplied PDF.

| Run | Elapsed | Estimated API cost | PDF pages | Result |
| --- | ---: | ---: | ---: | --- |
| First | 8 min 53 s | $5.08 | 281 | One marked English note on source page 375 despite an available Czech draft. The output was left untouched. |
| Second | 8 min 36 s | $5.10 | 277 | All 1,492 manuscript IDs accounted for, ten chapters, fifteen contents links, one illustration. No marked originals, unreviewed passages or full-scan fallbacks. |

The later run confirmed twelve repeated scans by comparing images. It marked seven illegible spans on source page 72 and flagged pages 125 and 131 for checking. It reflowed the cover art and lettering separately, while the first run preserved a full cover. This demonstrates variability even for the same input.

The last run retained the Czech text around the disputed citation on its first editorial check. Of the seven other entries sent for repair, the comparison chose six corrected versions and one earlier version. This is evidence that the fallback was exercised. The difference on page 375 alone cannot be attributed to the change because the model made a different initial decision.

The ZIP supplied for testing differs from the second long-run package only in engine/publication.py, which adds the independent check for overprinted combining marks. That package reopened and audited the long PDF successfully. The new research-paper and illustrated-book trials used this package directly. All 418 tests passed using the bundled Windows runtime and installed application, with repository source-path injection disabled. Verify.cmd, ZIP integrity checks and the native launch and shutdown check passed.

The working build remains unsigned and local. No older application was installed, replaced or merged.

### Windows scan recovery follow-up

The earlier ten-input comparison remains frozen. The follow-up used the two partial documents and two previously successful controls. No input identifiers or document-specific rules enter the reader. The dense newspaper was outside this follow-up.

An intermediate run exposed a missing review file on Windows. The temporary filename had repeated the entire title before adding a UUID. A short same-directory temporary name now leaves the final filename intact. A later run exposed a missing illustrated cover when one line of cover lettering was classified as prose. A separate visual check resolves that disagreement and requests an ordinary reading with figure crops if the page contains body text. The initial cover check received HTTP 400. Explicitly requesting JSON fixed it.

The final portable engine ran all four jobs in parallel from empty checkpoints with live requests. It took 79 seconds at an estimated $0.315. The harness verified input hashes, manuscript IDs, publication audits and agreement of exported review files with job records. Desktop launch and shutdown were tested separately.

| PDF | Source pages | Czech PDF pages | Observed outcome |
| --- | ---: | ---: | --- |
| Eisenhower Farewell Address | 4 | 5 | No warnings |
| Natchez Trace Parkway | 5 | 10 | Illustrated cover preserved, nine images including the cover |
| Little Rock Address | 4 | 4 | Primary reading declined pages 1 and 4. Both recovered with local lines and vision |
| Telephone vs. Teletype | 8 | 14 | Page 1 recovered using the PDF text and vision. One unreadable span on source page 3 |

The four documents had no skipped pages, whole-page replacements or passages marked untranslated. This is a targeted regression run with visual spot checks. Translation choices and figure crops varied across runs. The source lettering remains in the preserved cover. The final package passed all 444 tests, the bundled self-test and archive verification.

Separate diagnostics on the recovery reader before the filename and cover changes forced a first-page refusal and malformed note reference. Each document finished using live recovery and translation. A replay of the 376-page camera scan using previously paid responses reproduced its manuscript and final Czech text with zero new calls.
