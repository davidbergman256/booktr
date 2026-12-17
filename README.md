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

## Status (cloud run finished, tip a8c385e)

- Corpus: 92 cases (01–59 seeds, FA01–FA16 and FB01–FB17 hunter follow-ups). All 92 pass `regress.py --all` on the tip:
  90 marked FIXED, 2 BASELINE_PASS (51-mock-empty-translation, FA07-encrypted-owner-only-restrictions).
- `claude/pdf-hardening`: 98 commits over a8f4595 (v0.3.0). pytest 685 passed / 24 skipped, smoke_e2e OK.
  EXTRACTION_VERSION consolidated to 11 (one bump over v0.3.0); the old all-scan migration was removed by the resume-state review fix.
- Final phase (`workflow/final.js`, continued by a hand-built part 2 after a usage-limit stop): six review lenses, adversarial
  verification, fixes merged as R-clean-regressions, R-resume-state, R-privacy-ux, R-interactions, R-performance (see ledger).
- Cloud-box notes: agent() runs 2 at a time per workflow, so seeds were split over two concurrent workflows sharing `integ.lock`;
  `harness/pusher.sh` pushes the integrator-validated tip; `harness/run.sh` caps each run at 12 GB address space.
  Workflow cache-resume does not work for these concurrent scripts (call order differs); continue by rebuilding args from the journals.

Mock note: `--mock normal` returns `CZ: <English>`. BookTr correctly rejects that
as copied English for digital PDFs. Use `--mock pseudo` for text-layer English
PDFs. Scans are unaffected because OCR text comes from the mock.
