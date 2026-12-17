# BookTr PDF hardening loop: tools branch

This branch is not app code. It holds the offline test harness, the PDF corpus
and the workflow script for the continuous find → fix loop. The loop hardens the
**Windows** BookTr app against niche PDFs (see issue #2). Fixes land on
`claude/pdf-hardening`, which branches from `a8f4595` (v0.3.0).

## Layout

- `harness/run_pdf.py`, `run.sh`: run one PDF through the real Engine offline, with a mock OpenAI API. Writes `report.json`.
- `harness/snap.sh`: extract the committed tip of `claude/pdf-hardening` to `snaps/NAME`.
- `harness/regress.py`: the corpus gate (`--gate`, `--all`, `--only ID,..`).
- `corpus/<ID>/`: the PDF, `case.json`, `check.py` (the oracle), generator scripts, and markers (`FIXED`, `BASELINE_PASS`).
- `reports/ledger.md`: one entry per merged fix.
- `workflow/loop.js`: the Workflow script. Hunters craft niche PDFs, fixers work in worktrees, and a batching integrator cherry-picks fixes onto `claude/pdf-hardening` behind pytest, the smoke test and the corpus gate.

## Setup (Linux cloud box)

```sh
git fetch origin claude/pdf-hardening claude/pdf-hardening-tools 'refs/heads/loop/*:refs/heads/loop/*'
git branch claude/pdf-hardening origin/claude/pdf-hardening   # if missing locally
H=$HOME/hardening                                            # any writable dir = S
git worktree add $H claude/pdf-hardening-tools
git worktree add $H/integ claude/pdf-hardening
python3.12 -m venv $H/appvenv && $H/appvenv/bin/pip install -e "$PWD[dev]"   # BookTr deps (VPY)
python3.12 -m venv $H/toolsvenv && $H/toolsvenv/bin/pip install reportlab pikepdf pymupdf fpdf2 pypdf pillow pdfplumber fonttools  # TPY
export HARDEN_DIR=$H BOOKTR_REPO=$PWD BOOKTR_PY=$H/appvenv/bin/python TOOLS_PY=$H/toolsvenv/bin/python
python3 $H/harness/regress.py $H/integ --all --tag check    # sanity: see status table below
```

Run the workflow with `scriptPath` = `$H/workflow/loop.js` and these args:

```json
{"S": "<H>", "REPO": "<repo checkout>", "VPY": "<H>/appvenv/bin/python", "TPY": "<H>/toolsvenv/bin/python",
 "skip": ["01-tiled-raster-scan","02-tiled-scan-per-line","03-ccitt-jbig2-scan","04-scan-good-hidden-ocr",
          "05-scan-garbage-hidden-ocr","06-rotated-pages","07-two-up-spreads","08-two-column-academic",
          "09-no-tounicode-font","10-type3-fonts","11-ligatures-hyphenation","12-rtl-embedded"],
 "refix": [{"id": "03-ccitt-jbig2-scan", "reason": "..."}, "... one per failing case below"]}
```

The script passes harness instructions to agents that hard-code `${S}/harness/...`.
They need the env vars above, which the agent prompt tells them to export.

## Status at handoff (tip 79daf0a, 5 fixes merged)

| Case | Status |
| --- | --- |
| 01 tiled-raster-scan (issue #2) | fixed |
| 02 tiled-scan-per-line | fixed |
| 04 scan-good-hidden-ocr | fixed |
| 06 rotated-pages | fixed (needs `--mock pseudo`) |
| 03 ccitt-jbig2-scan | failing: sparse pages with small JBIG2/CCITT masks skip OCR. Unmerged attempt on `loop/03-ccitt-jbig2-scan-i1` |
| 05 scan-garbage-hidden-ocr | failing: garbage hidden OCR layer used instead of OCR. Unmerged attempt on `loop/05-…-i1` |
| 07 two-up-spreads | failing: `bad_pdf` "Cannot confidently locate source footnotes" (JSON decode). Unmerged attempt on `loop/07-…-i1` |
| 08 two-column-academic | failing: footnotes swallow neighbouring-column prose. Unmerged attempt on `loop/08-…-i1` |
| 09 no-tounicode-font | failing: undecodable glyph-code text layer is translated instead of OCRed |
| 10 type3-fonts | failing: undecodable Type3 text (cid:N) not OCRed, blocks split per line |
| 11 ligatures-hyphenation | failing: paragraphs broken at hyphenation/ligatures |
| 12 rtl-embedded | failing: Hebrew/Arabic runs in visual, not logical, order |
| 13–60 | not hunted yet |

Mock note: `--mock normal` returns `CZ: <English>`. BookTr correctly rejects that
as copied English for digital PDFs. Use `--mock pseudo` for text-layer English
PDFs. Scans are unaffected because OCR text comes from the mock.
