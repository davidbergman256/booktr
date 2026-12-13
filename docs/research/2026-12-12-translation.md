# BookTr translation tests, 12 December 2026

## Results

All five timed runs used empty local job directories. The clock started just
before the engine ran and stopped after PDF publication. The runs used the
configured OpenAI account and default automatic concurrency. The times exclude
application launch, the initial file copy, and audiobook production.

| Workload | Source pages | Body words | Elapsed | API attempts | Peak in flight | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Same input as the previous full run | 349 | 121,733 | 34.011 s | 440 | 160 | 0.26077 |
| Illustrated novel | 364 | 121,607 | 30.375 s | 436 | 160 | 0.25774 |
| First three chapters, text only | 12 | 3,360 | 10.829 s | 29 | 13 | 0.00850 |
| English story with translated notes | 2 | 163 | 4.973 s | 2 | 1 | 0.00048 |
| Czech scan with notes | 3 | 174 | 6.897 s | 4 | 3 | 0.00152 |

The [machine-readable results](2026-12-12-translation.json) include the source
and code hashes for the timed runs, measured tokens by stage, request counts
and checks on the finished PDFs. The scan tests OCR, language detection and
reflow. The source was already Czech, so it needed no translation or review.

The [earlier full benchmark](2026-10-01-live-benchmark.md) took 566.364 seconds
on the identical 349-page file, a **16.65× speedup**. The input SHA-256 is
`b6fe24b6a00d800861e60a44cad1d7071def8c539b7191c47189007c42878ac1`.
Changes to line joining, discretionary hyphens and segmentation changed the
extracted word and paragraph counts. All 2,261 entries in the new extraction
received final values. The previous run used a maximum of 12 concurrent
requests and a Sol reviewer. This comparison captures the combined effect of
model, concurrency, extraction and workflow changes. It does not isolate one
of these effects or measure literary equivalence.

| Stage on the same 349-page file | Earlier run | December run |
| --- | ---: | ---: |
| Extract text and images | 13.035 s | 0.662 s |
| Identify language and segment | 2.645 s | 0.038 s |
| Prepare book guidance | 156.963 s | 6.294 s |
| Draft and review | 393.316 s | 26.346 s |
| Merge | 0.021 s | 0.019 s |
| Typeset | 0.367 s | 0.632 s |

The earlier three-chapter Luna/Terra run on the same 12-page PDF took 53.432 s
and used 21,003 input and 8,205 output tokens on Luna plus 21,804 input and
4,331 output on Terra. At standard uncached rates this comes to $0.04966.
The new run kept all 81 entries and cost about **83% less** at those rates.

## What changed

- Simple native text pages use PDFium line positions. Complex layouts use the
  glyph-level parser. Eligible native pages avoid OCR. English detection can
  skip the language request, while bypassing translation for Czech requires
  language evidence and a further check for copied English passages.
- Each passage gets a separate draft and a bilingual review against the source
  on GPT-6 Luna with no additional reasoning. For a novel, parallel readings
  of the source feed a concise shared guide. Each prompt includes the relevant
  local summaries and nearby text. The scheduler starts the longest passages
  first and overlaps reviews with unfinished drafts.
- The reviewer can return exact text replacements. Ambiguous changes receive
  a focused review of the affected paragraphs. Invalid drafts, missing note
  markers and suspected copied passages also trigger retries. Previously
  accepted work is checkpointed locally.
- The engine estimates per-run cost using returned usage and
  [OpenAI Standard short-context pricing](https://developers.openai.com/api/docs/pricing).
  On these Luna calls the rates were $0.10 per million input tokens and $0.50
  per million output tokens. BookTr uses
  [explicit caching](https://developers.openai.com/api/docs/guides/prompt-caching)
  on GPT-6 one-off requests. The cold novel tests reported zero cache reads
  and writes. Estimates exclude any unreported usage, negotiated pricing,
  taxes and speech charges.

## PDF checks

The illustrated source used all 61 chapters of Jane Austen's
[*Pride and Prejudice* from Project Gutenberg](https://www.gutenberg.org/ebooks/1342).
The prepared test PDF includes a selection of 33 Hugh Thomson illustrations
and seven text captions. In the test input, six plates use rectangular clips
to keep handwritten captions outside the visible image. Selectable captions
are translated. Lettering within arbitrary images and genuine cover artwork
can remain in its original language.

The finished 259-page book has 61 chapter openings and 2,134 reviewed entries.
A separate check compared every picture against all 33 extracted originals.
All 33 matched their own source best, in sequence, within 0.7% of the original
aspect ratio. Each caption stayed with its illustration. The opening is
selectable Czech text. During a spot check I corrected one verb in chapter 33 where a review edit
changed the speaker's gender. New edits that introduce conflicting first-person
forms within a single speech now trigger a focused second review.

The original error came from saving a picture of an
English opening chapter as a cover.

The novel has no author footnotes. A separate English story exercised two
adjacent notes, repeated references, and numbering restarted on a new page.
Its Czech PDF had five links to three distinct notes with each body printed once.
A scanned Czech fixture retained its cover, one illustration and four links to
three notes. The body and note text were checked against the supplied test text.
Additional tests cover notes spanning pages, swapped note bodies, changed dates,
clipped figures, damaged checkpoints and invalid output.

The timed snapshots preceded the final checks for image identity, caption
placement and reading order through continued notes. The rebuilt macOS app
then reprinted the illustrated novel and short story without a key or any new
API calls. A separate live, clean run of the packaged story took **5.718 s**
with an estimated cost of **$0.00053** and passed all five link checks.

A second packaging test translated the illustrated opening from a new 15-page
source into 12 Czech pages, retaining all 93 entries and all seven pictures
and captions. Wall times including startup were 15.915 s for the translation
($0.00871 estimated), 0.090 s for a byte-identical offline reprint and 0.427 s
to reformat it as 40 pages of 24-point A5. The last two runs had no API key.
These times precede the final short-caption and speaker checks.

A layout stress test used 48 footnotes for each A4 and A5 size from 12 to 24
points. Across 488 output pages and 1,248 references, no definition started
before its first reference. In 11 cases the second of two adjacent notes
flowed onto the following page. The test checks that the first one starts on
the reference page. BookTr relaxes Typst's
[widow and orphan settings](https://typst.app/docs/reference/text/text/#parameters-costs)
only for text containing a footnote marker.

## Reproduction and limits

To build the two illustrated inputs, use the local HTML zip for
[Project Gutenberg book 1342](https://www.gutenberg.org/ebooks/1342).
The generator uses Beautiful Soup as an optional development dependency.
It writes a new directory with source files and figures, without calling a
model. PDF file hashes can differ when the compiler writes creation metadata.

```sh
python -m pip install beautifulsoup4
python scripts/make_illustrated_fixture.py pg1342-h.zip --output-dir outputs/fixtures
python -m pytest -q tests/test_print_sizes.py tests/test_publication_fidelity.py
```

With a private key configured, run the following on a local source and use a
new directory each time for a cold run. Each fresh translation spends API
credits.

```sh
python scripts/benchmark_book.py book.pdf --output-dir outputs/cold-test
```

The same directory can be used again to measure resume. Use
`python tests/benchmark_pipeline.py` for offline scheduling comparisons with a
fixed 75-chunk workload and `python -m booktr --self-test` for an offline
translation, reprint and audiobook check.

Times are individual measurements on one Mac and account. Different limits,
source layout, paragraph length, network conditions and provider load will
change the result. The checks compare normalized letters and numbers, note
links and visual structure. They do not establish translation accuracy,
perfect OCR, punctuation equivalence or the absence of every foreign word.
The novel has not been manually proofread end to end.
