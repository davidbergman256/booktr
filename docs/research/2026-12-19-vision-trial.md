# Reading complete pages with vision

This is an experimental English-to-Czech command, separate from the desktop app.
It reads 1–10 selected pages, renders each at 160 dpi and sends the page image and
any selectable text to OpenAI. Terra locates paragraphs, notes and illustrations.
BookTr crops the original rendering and uses its existing translation, editorial
review and Typst export. The new article layout puts the title above the text.
Ordinary book exports retain their title page.

## Reproduce

Run from the repository root with the usual private BookTr configuration.
The first command spends API credits. Remove `--publish` to test extraction alone.
The second command reprints from the cache and refuses any network request.
Use an empty `--out` folder for a fresh measurement.

```sh
.venv/bin/python scripts/vision_trial.py pdf_examples/Moza-Qalunya-1-2.pdf \
  --title 'An Interdisciplinary Study of Qālūnyā' --out outputs/vision/verification --live --publish

.venv/bin/python scripts/vision_trial.py pdf_examples/Moza-Qalunya-1-2.pdf \
  --title 'An Interdisciplinary Study of Qālūnyā' --out outputs/vision/verification --publish --font-size 20
```

The printed job path contains private page images, OCR checkpoints, the manuscript,
the PDF and a timestamped summary per run. Each actual HTTP response adds a JSONL
entry with its provider request ID, stage, model, timing and usage. A fully cached
run has no receipt file. The report's `published` status means the PDF matched
the extracted manuscript. Human review still matters for omissions, reading order,
crop boundaries and Czech quality. Earlier successful exports can remain in the
folder after a later failure. Check the latest report and PDF hash.

## Live trial on 19 December 2026

| Input | Pages read | Observation |
| --- | --- | --- |
| Local Qālūnyā article | 1–2 | The release found 60 strips and zero blocks. Terra recovered the prose, Arabic text, one bridge illustration and caption. The two superscripts appear without note bodies in this excerpt. |
| [NAACL paper](https://raw.githubusercontent.com/pdfminer/pdfminer.six/master/samples/nonfree/naacl06-shinyama.pdf) | 1–8 | Released extraction mistook a section for a footnote on page 6. The final Czech export has six illustrations, six captions and three linked notes. |
| [Federal Register](https://raw.githubusercontent.com/jsvine/pdfplumber/stable/tests/pdfs/federal-register-2020-17221.pdf) | 6 | Local release hit an annotation recursion error. Luna read three columns and retained the amendment as body text. |
| [US Constitution](https://www.govinfo.gov/content/pkg/GPO-CONAN-1992/pdf/GPO-CONAN-1992-6.pdf) | 3–4 | Local release hit the same annotation error. Luna read the preamble and the beginning of Article I. |

For the last two samples use `--model gpt-6-luna` and `--pages 6` or `--pages 3 4`.
The supplied titles were Federal Register and Constitution of the United States.
The full paper used Terra and the title Preemptive Information Extraction using
Unrestricted Relation Discovery. Its pages 5–6 were also tested independently.

The clean article run took 21.634 seconds with two Terra OCR calls, one Luna
translation and two Luna reviews. Estimated cost was $0.013002. Reformatting
at 20 pt took 0.268 seconds offline. Across development and verification,
85 HTTP responses with distinct request IDs accounted for 208,329 input and
49,372 output tokens, estimated at $0.1899122 using
[standard short-context rates](https://developers.openai.com/api/docs/pricing/).
These figures include retries and unsuccessful runs. They are estimates from
returned usage, independent of the billing dashboard.

Luna was cheaper but clipped diagram labels and lost a macron. Its first run
also generated an unresolved note. Terra initially transcribed a framed algorithm
as prose. A missing-figure check and second request recovered that crop. A first
pass over the paper also flagged diagram labels and discretionary hyphens as
missing text. The revised check excludes text inside preserved figures and joins
split words. It measures overlap of words of at least three letters, ignoring
order, punctuation and numbers. It stops below 85% overlap when at least 30 words
are available. A scan without a text layer has no independent word score.

This is a small trial. Blank pages and continued notes can stop extraction.
Tables and equations can become plain text. An illustration's internal labels
stay in the original language. These measurements do not establish reliability
on an entire book or general translation accuracy.
