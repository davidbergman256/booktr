# Czech narration tests, 13 December 2026

## Choosing a voice

ElevenLabs Flash v2.5 with George was the fastest model in this test. It
used about half as many credits as Eleven v4 with George. Google Chirp 3 HD
Gacrux remains the default for new installations. The four short recordings
in **Nastavení → Hlas audioknihy** let the listener judge cadence, dialogue
and pronunciation before generating a book. Selecting another model requires
an explicit choice. There is no operating-system speech fallback.

## Timed exports

These were live requests for the reviewed Czech text of a complete two-chapter
story, *Místo u stolu*, and the first chapter of *Pýcha a předsudek*. The
timer covered the narration job through the first M4B export, including
provider validation. The source was already translated. The first three runs
used the initial encoder. Charon was timed after adding the local pause
adjustments. Each chapter run was timed once. Network load and account
limits can change.

| API voice | Story time | Story usage | Chapter 1 time | Chapter 1 usage | Chapter 1 speech requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| Google Chirp 3 HD Gacrux | 4.39 s | 977 characters | 24.37 s | 4,263 characters | 2 |
| Eleven v4 George | 20.09 s | 977 credits | 62.31 s | 4,262 credits | 3 |
| Flash v2.5 George | 2.12 s | 489 credits | 6.54 s | 2,132 credits | 2 |
| Google Chirp 3 HD Charon | 4.44 s | 977 characters | 23.25 s | 4,263 characters | 2 |

The chapter took 9.5 times as long with v4 as with Flash in this run.
The request limits returned by the account were two concurrent generations
for v4 and four for Flash. All four story runs made two speech requests.
The four shorter comparison clips use a 245-character original passage with
quoted speech, a date, and a note. The listening page includes all twelve
recordings and works offline.

The successful speech tests used **8,228 ElevenLabs credits** according to
the response headers and **10,970 Google Chirp characters** counted from the
inputs. Fifteen [OpenAI transcriptions](https://developers.openai.com/api/docs/guides/speech-to-text)
using `gpt-transcribe` processed about 27 minutes of generated Czech audio for
test verification. These transcriptions are outside the app's narration path.
The account invoices were not checked. No full novel was sent to a speech API.

## Text and recording checks

- The chapter script contained 709 words. The Gacrux, v4 and Flash transcripts
  also contained 709 words. Charon's contained 706. After normalizing case,
  punctuation and “kapitola jedna” to “kapitola 1”, the four transcripts
  matched 704, 703, 704 and 696 source words respectively. All six words on
  each side of every request boundary matched for all four voices.
- Three short Charon excerpts were transcribed again. The phrases “řekla mu”
  and “drahý pane” matched on the second pass, but both passes missed “jí” in
  “Ale vy jí vždycky dáváte přednost” around 3:20. This could be a reading
  or recognition error. The recognizer also varies spellings and proper names.
  Listen to the samples before committing to a full book.
- The story contains five footnote links pointing to three different notes.
  Each body was present exactly once in the speech plan for each voice.
  Both chapter markers were present. Speech uses the translated caption text.
- The original Flash chapter had just 10 ms of quiet at one join. Playback
  now uses 3 ms tapers on abrupt edges. Export adds any missing trailing
  pause without cutting the recorded words. After re-encoding and decoding,
  the Flash join measured 230 ms of quiet. The four story chapter breaks
  measured 1.01 to 1.49 seconds. The raw PCM files retained their checksums.
- The eight final editions all decoded to within one AAC frame of the expected
  duration. Their final lengths in seconds were 78.220, 79.420, 70.483 and
  80.150 for the story and 285.740, 317.320, 287.590 and 279.320 for
  Chapter 1, in table order.
  Subsequent exports with verified recordings used zero new speech requests.

## Full-book estimates without synthesis

These are estimates for all 61 chapters of the reviewed novel with an empty
speech cache. They count only text actually sent for speech, so whitespace
removed at split boundaries differs slightly across models.

| Narrator | Requests | Characters | Estimated use |
| --- | ---: | ---: | ---: |
| Gacrux or Charon | 189 | 621,739 | $18.65 at list price before allowances |
| Eleven v4 George | 394 | 621,534 | 621,534 credits |
| Flash v2.5 George | 244 | 621,684 | 310,906 credits |

The Google calculation uses the [published Chirp 3 HD list rate](https://cloud.google.com/text-to-speech/pricing)
of $30 per million characters, before eligible monthly allowances. The
ElevenLabs estimate follows the per-request rounding measured for George
on this account. [ElevenLabs plans](https://elevenlabs.io/pricing/api) and
custom voice pricing vary. The library's **Odhad ceny** recalculates remaining
work without sending a request. An estimate excludes OCR and translation.

## PDF recovery and packaging

On a 364-page source with a missing image on page 91, the previous recovery
path parsed all pages in 3.41 seconds and changed one reviewed entry. The
new recovery parsed one page in 0.59 seconds and preserved all 2,134 entries.
The repaired 259-page PDF had the original reviewed file's SHA-256 digest.
The packaged Mac app reprinted both books without keys. The novel passed
checks for all 33 illustrations and seven captions. The short story passed
checks for two illustrations, two captions and five links to three notes.
Both Czech PDFs imported without OCR and produced the same ordered speech
requests as the saved manuscripts for all four voice selections. See the
[translation tests](2026-12-12-translation.md) for full-book timings and
limitations including lettering embedded in artwork.

Opening the 259-page PDF for narration took 8.189 seconds with fresh text
extraction. Checking it against its saved publication and loading the reviewed
manuscript took 0.071, 0.070 and 0.068 seconds in three local trials. These
times cover source preparation only. The resulting speech plans matched
for all four selections. A changed PDF, a changed manuscript or an existing
independent import bypasses this shortcut.

## Windows and long recordings

The portable Windows x64 build was extracted to a directory containing spaces
and Czech characters. The launcher self-test and Verify.cmd ran under Wine
11 on an Apple Silicon Mac. The Windows FFmpeg binary rebuilt all eight editions
from existing paid checkpoints without new speech calls. Every chapter marker
and duration agreed with the Mac exports. The two encoders produced different
compressed bytes. Chrome played all sixteen files without network access.
Tests included chapter navigation, speed changes and resuming after reload.
The Windows preview button test intercepted the final sound-device call.
A physical Windows computer and its audio driver remain untested.

To test cancellation without purchasing a full novel, a simulated service
returned repeated copies of the Flash sample for the novel's 244 distinct
requests. It responded instantly, so this deliberately exposed how far the
workers could run ahead of the displayed progress. With a stop requested at
segment 12, the original run saved 136 segments. Limiting the queue brought
this to 17. Resuming requested the remaining 227 exactly once. Both runs
produced byte-identical files.

The Windows encoder processed 2.11 GB of PCM and finished the resumed
export in 226.4 seconds. The 611 MB test file decoded in full to 12 hours,
12 minutes and 59.52 seconds. All 61 chapter starts were within 2 ms of the
saved positions. Reopening took 1.45 seconds with no speech requests or new
encoding. These are local storage and encoding tests with simulated responses.
The repeated audio is excluded from the listening examples.

With the raw speech segments removed and no credentials available, the
extracted Windows app recognized a renamed copy of the novel's PDF and
reopened the 61-chapter test file. The same check passed for the short
story's Gacrux, v4 and Flash editions. No new import or export was created.

The complete 358-test suite passed in both local Python environments.
Five consecutive settings and cost-estimate checks passed in the Windows
package, including reopening a saved Flash recording with Google selected.
