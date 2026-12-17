export const meta = {
  name: 'booktr-pdf-hardening-final-2',
  description: 'Final phase of the BookTr PDF hardening loop: corpus sweep and re-fix, EXTRACTION_VERSION consolidation, multi-lens review with adversarial verification, fixes, final sweep',
  phases: [
    { title: 'Sweep', detail: 'full-corpus regression on the integrated tip, re-fix failures' },
    { title: 'Consolidate', detail: 'collapse unreleased EXTRACTION_VERSION bumps into one' },
    { title: 'Review', detail: 'six independent review lenses over the whole hardening diff' },
    { title: 'Verify', detail: 'adversarial verification, one verifier per lens' },
    { title: 'Fix', detail: 'worktree fixers for confirmed important findings, integrated behind the gate' },
    { title: 'Final', detail: 'final full sweep, pytest and smoke on the tip' },
  ],
}

// Paths come from Workflow args (see README.md on this branch):
//   S = hardening work dir (this branch checked out: harness/, corpus/, ledger at reports/ledger.md, integ/ worktree, toolsvenv/)
//   REPO = the booktr git checkout, VPY = python with BookTr deps, TPY = python with PDF-crafting tools
const A = args || {}
const S = A.S  // also export HARDEN_DIR etc. (README)
const REPO = A.REPO
const VPY = A.VPY
const TPY = A.TPY
if (!S || !REPO || !VPY || !TPY) throw new Error('pass args {S, REPO, VPY, TPY, skip?: [...ids], refix?: [{id, reason}]}')
// Cloud box: agent() runs at most 2 at a time per workflow, so the seeds can be split over
// several concurrent workflows (args.seeds = [from, to] 1-based, args.fprefix for follow-up ids,
// args.maxLoops per workflow). args.final=false skips Sweep/Review; args.finalOnly runs only them.
const MAX_LOOPS = A.maxLoops || 80
const LANES = A.lanes || 12
const FPREFIX = A.fprefix || 'F'
const MAX_ITERS = 3
const TRAILER = 'Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>'

const SEEDS = [
  ['tiled-raster-scan', 'EXACT issue #2 repro: English 2-page academic article printed via "Microsoft Print to PDF" with NO text layer; each page is ~30 horizontal raster strips (300 DPI, ~1275x273 px tiles), includes a captioned historical illustration (map) and mixed-script words (Arabic, Hebrew, Greek, Latin diacritics). First page is the article start, not a cover.'],
  ['tiled-scan-per-line', 'Image-only PDF where every text LINE is its own raster image of varying width (Word/Edge print path), plus one real photo; no text layer.'],
  ['ccitt-jbig2-scan', 'Bilevel scanner output: CCITT G4 (and if you can, JBIG2) compressed page images, 600 DPI, some pages with tiny print; no text layer.'],
  ['scan-good-hidden-ocr', 'Searchable scan: page image plus invisible OCR text (render mode 3) aligned underneath, as produced by scanner software / OCRmyPDF.'],
  ['scan-garbage-hidden-ocr', 'Scan with a hidden OCR text layer that is garbage/misaligned (low-quality OCR: random chars, wrong order) over a readable image.'],
  ['rotated-pages', 'Mixed /Rotate 0/90/180/270 pages, plus pages whose content is rotated via the CTM instead of /Rotate.'],
  ['two-up-spreads', 'Landscape PDF where each PDF page contains two book pages side by side (scanned spread), with gutter shadow, page numbers on both halves.'],
  ['two-column-academic', 'Two-column academic paper with running headers/footers, page numbers, footnotes, a full-width abstract, figures spanning columns.'],
  ['no-tounicode-font', 'Embedded subset font with custom encoding and NO ToUnicode CMap, so extracted text is garbage glyph codes while the page looks like normal English.'],
  ['type3-fonts', 'Body text set in Type3 fonts (glyphs as procedures), as some TeX/old generators produce.'],
  ['ligatures-hyphenation', 'Text with fi/fl/ffi ligature glyphs, soft hyphens, and end-of-line hyphenation that splits words across lines and across pages.'],
  ['rtl-embedded', 'English prose with embedded Arabic and Hebrew quotations, bidi control characters (RLO/LRE/PDF), and RTL-numerals.'],
  ['polytonic-greek', 'Classics text: English commentary with long polytonic Greek passages, combining diacritics (decomposed NFD), and Latin with macrons.'],
  ['cjk-vertical', 'English book with embedded vertical CJK text blocks, full-width punctuation, ruby annotations.'],
  ['weird-codepoints', 'Text containing private-use-area glyphs, emoji (incl. ZWJ sequences), math alphanumeric symbols (surrogate pairs), zero-width spaces/joiners, BOMs, NUL and other C0/C1 control characters, U+FFFD, lone surrogates in ActualText.'],
  ['encrypted-user-password', 'PDF encrypted with a user (open) password. Expected: clear Czech refusal, no crash, no false success.'],
  ['owner-restricted', 'PDF with owner password only (no copy/print permissions, AES-256), openable without password.'],
  ['corrupt-xref', 'Damaged PDF: truncated tail, broken xref offsets, missing trailer (repairable by viewers).'],
  ['not-really-pdf', 'Files named .pdf that are actually: a DOCX/ZIP, an HTML page, zero bytes, a PDF with garbage before %PDF header. Pick the nastiest realistic one(s).'],
  ['blank-pages', 'PDF of only blank pages or near-blank pages (scanner noise, a lone page number), and a zero-content-stream PDF.'],
  ['extreme-page-sizes', 'One giant page (A0 or 200-inch) and tiny pages (business card), mixed with A4 in one document.'],
  ['boxes-offsets', 'Pages with MediaBox not at origin (negative coords), CropBox smaller than MediaBox, TrimBox/BleedBox, UserUnit != 1.'],
  ['huge-image', 'Extremely large embedded image (e.g. 20000x20000 bilevel or 12000x9000 RGB) on a page with text; memory/time stress on a modest Windows PC.'],
  ['exotic-image-formats', 'CMYK JPEG with ICC, 16-bit PNG with alpha/SMask, inline images (BI/ID/EI), stencil image masks, JPX (JPEG2000), Indexed/Lab color spaces.'],
  ['vector-diagram-labels', 'Flowcharts/diagrams drawn as vectors with many small text labels inside boxes and on arrows, between prose paragraphs.'],
  ['tables-heavy', 'Financial/statistical tables (ruled and unruled), multi-page tables with repeated headers, numbers with alignment.'],
  ['math-heavy', 'Math-heavy text: inline and display formulas with sub/superscripts, fractions, Greek symbols, equation numbers.'],
  ['poetry-linebreaks', 'Poetry collection: significant line breaks, indented stanzas, centered titles, short lines that must not be reflowed into prose.'],
  ['screenplay-dialogue', 'Play/screenplay: character names in caps, dialogue blocks, stage directions in italics/parentheses.'],
  ['dictionary-entries', 'Dictionary/glossary: thousands of short entries with bold headwords, abbreviations, pronunciation in IPA.'],
  ['monster-paragraph', 'One 15,000-word paragraph with no breaks, very long words/URLs/hashes without spaces, and a 5000-char "word".'],
  ['very-long-book', 'A 900+ page native-text novel with many chapters (scale/performance and memory on Windows). Mark case slow:true.'],
  ['annotation-form-text', 'Meaningful text only present in annotations (FreeText, Stamp, sticky notes) and filled AcroForm fields, with an XFA form flag.'],
  ['hidden-text-tricks', 'Optional content (OCG) layers with hidden text, white-on-white text, text clipped away or positioned off-page, tiny 0.1pt text.'],
  ['overprint-fake-bold', 'Fake bold made by drawing each line twice with 0.3pt offset, and drop shadows drawn as duplicate text.'],
  ['dropcaps-letterspacing', 'Drop caps (huge first letter separate from word), small caps, letter-spaced headings like "C H A P T E R  O N E".'],
  ['already-czech', 'Source already in Czech (or mixed Czech/English pages).'],
  ['non-english-sources', 'Non-English sources: German Fraktur-looking font, Russian Cyrillic, or French with heavy diacritics; the app translates to Czech.'],
  ['windows-filenames', 'Windows filename edge cases for the input PDF and derived output: reserved names (CON.pdf, nul.pdf), trailing dots/spaces, emoji, 200+ char Czech/Japanese names, names with # % & ; ~1 8.3 style, unicode normalization (NFD).'],
  ['metadata-title-chaos', 'Info vs XMP title conflict, title with newlines/control chars/RTL override, 5,000-char title, title that is just "Microsoft Word - Document1".'],
  ['outline-chaos', 'Bookmarks/outline with 500 nested entries, broken destinations, cyclic outline; headings on nearly every paragraph.'],
  ['footnote-edge', 'Footnote edge cases: references without notes, notes restarting per page, symbol markers (* † ‡ §), endnotes section, notes continuing across pages.'],
  ['image-caption-edge', 'Figures with captions above and below, captions inside the image, full-page plates, one image split across two pages, image-as-background behind text.'],
  ['cover-variants', 'Covers: text-only cover, image cover with overlaid title text, back-cover blurb, half-title page, frontispiece illustration.'],
  ['portfolio-attachments', 'PDF portfolio/collection or a cover sheet saying "open the attachment" with the real document as an embedded file.'],
  ['incremental-updates', 'Incremental updates where later revisions replace/delete page content, xref streams, object streams, linearized, PDF 2.0 header.'],
  ['non-embedded-fonts', 'Non-embedded TrueType fonts with odd names, standard-14 fonts, and a font name with spaces/Unicode (fonts unavailable on Windows).'],
  ['per-glyph-positioning', 'Every glyph drawn with its own Tj/TJ and explicit positioning (kerning arrays), no space characters at all (spaces only via positioning).'],
  ['justified-wordspacing', 'Justified text using Tw word spacing and Tc char spacing heavily, plus text drawn right-to-left order in the content stream for LTR text.'],
  ['headers-watermarks', 'Repeated headers/footers on every page plus a large diagonal "CONFIDENTIAL/DRAFT" watermark text across each page.'],
  ['mock-empty-translation', 'Clean native-text control PDF, run with harness --mock empty (model returns empty strings). Expected: never report success with untranslated/empty output.'],
  ['mock-echo-english', 'Clean native-text PDF, run with harness --mock echo (model returns the English unchanged). Expected: detection/retry/failure, not a "Czech" PDF that is English.'],
  ['mock-http400', 'Academic PDF run with harness --mock http400 (every API call returns HTTP 400 with request id). Expected: no success; Czech user-facing error with stage, status, provider code and request id in diagnostics, no key/content logged.'],
  ['mixed-scan-native', 'Native-text book where a few middle pages are image-only scans (inserted scanned pages), and one page is half native half pasted screenshot of text.'],
  ['photo-pages', 'Scanned photo plates with small captions, decorative ornament-only pages, and genuinely blank versos inside a scanned book.'],
  ['aged-skewed-scan', 'Low-contrast yellowed scan, 3 degree skew, colored background, handwritten marginalia and stamps.'],
  ['text-as-outlines', 'All text converted to vector outlines (paths), no fonts, no images: looks like text but has no text layer.'],
  ['cjk-source', 'Entire source in Japanese or Chinese (horizontal), native text.'],
  ['hebrew-source', 'Entire source in Hebrew (RTL), native text with niqqud.'],
]

const SKIP = new Set(A.skip || [])
const [SFROM, STO] = A.seeds || [1, SEEDS.length]
// args.items = explicit hunt queue [{id, slug, theme}] (used to continue after an interrupted run)
const queue = A.finalOnly ? [] : A.items ? A.items.map(x => ({ ...x })) : SEEDS.map((s, i) => ({ n: i + 1, id: String(i + 1).padStart(2, '0') + '-' + s[0], slug: s[0], theme: s[1] }))
  .filter(q => !SKIP.has(q.id) && q.n >= SFROM && q.n <= STO)
// slugs of ALL seeds count as seen, so follow-ups never duplicate a seed run by a sibling workflow
const seenSlugs = new Set(SEEDS.map(s => s[0]).concat(A.seenSlugs || []))
let started = 0
let followCount = 0
const outcomes = []

const COMMON = `
CONTEXT
- Product: BookTr, a Windows desktop app (BookTr.exe, embedded Python 3.12 runtime, bundled Typst, data under %APPDATA%\\BookTr) that translates English PDF books into Czech PDFs for a non-technical user (the owner's mom). ONLY the Windows app matters: ignore macOS launcher/build files. The translation engine in src/booktr is what the Windows app ships.
- Open GitHub issue #2 (read it with: gh api repos/davidbergman256/booktr/issues/2 --jq .body; only gh api works on this box): tiled image-only PDFs skip OCR and falsely report success; the issue's "Expected behavior / regression checks" section is the quality bar for everyone (no false success, OCR tiled scans, intact illustrations, keep first page, preserve mixed scripts, diagnostics for HTTP 400).
- Integration branch: claude/pdf-hardening (its working tree is ${S}/integ — NEVER edit or run git commands that modify ${S}/integ or ${REPO} unless you are the integrator).
- Offline harness (no network, mock OpenAI that routes by prompt tag): 
    Environment for all harness commands (run this export first in every shell): export HARDEN_DIR=${S} BOOKTR_REPO=${REPO} BOOKTR_PY=${VPY} TOOLS_PY=${TPY}
    ${S}/harness/snap.sh NAME   -> extracts current committed tip of claude/pdf-hardening to ${S}/snaps/NAME, prints "DIR SHA"
    ${S}/harness/run.sh SNAP_DIR PDF OUT_DIR [--mock normal|pseudo|empty|echo|http400|garbage] [--ocr-truth truth.json] [--font-size N] [--timeout S]
       -> runs the real Engine (ingest→segment→stylesheet→translate→merge→typeset) and prints/writes OUT_DIR/report.json:
          success, exception{type,code,detail,message,traceback_tail}, api_calls (counts by tag: OCR, TRANSLATE, REVIEW, LANG, ...),
          source & output summaries (per page: size, image count, extracted text), book (paragraphs, cover, images), extraction_report, job_status, output_pdf.
       USE --mock pseudo FOR DIGITAL (text-layer) ENGLISH PDFs: plain "normal" returns the English unchanged after "CZ: ", which BookTr's copied-English detector rightly rejects; "pseudo" appends "š" to every Latin word so prose counts as translated.
       Mock semantics (normal): TRANSLATE returns "CZ: <source paragraph>" so every translated paragraph in the output PDF starts with "CZ:"; OCR returns
       "Scanned paragraph number N recovered by OCR." unless --ocr-truth gives a JSON list of page strings (round-robin).
    ${S}/harness/regress.py SNAP_DIR [--gate|--all|--only ID,..]  -> corpus regression gate (see its docstring).
- PDF crafting tools: ${TPY} has reportlab, pikepdf, pymupdf (import pymupdf), fpdf2, pypdf, pillow, pdfplumber, fonttools. The app venv is ${VPY} (no reportlab there). This is a Linux cloud box: system fonts are under /usr/share/fonts/truetype (dejavu, liberation, noto, freefont, crosextra, wqy, libreoffice); fc-list lists them. Typst is the Python package in ${VPY}. The machine has 4 CPUs shared by several agents: keep runs lean.
- Loops run concurrently in sibling workflows; corpus ids are unique (seed number or follow-up prefix).
- Corpus case layout: ${S}/corpus/<ID>/ with the PDF, case.json {"pdf": "<filename>", "harness_args": [...], "slow": false, "timeout": 300}, and check.py (run as \`${TPY} check.py report.json\` from that dir; exit 0 = acceptable behaviour, nonzero = failure with a printed reason). Marker files: BASELINE_PASS, FIXED.
- Fix ledger of everything merged so far: ${S}/reports/ledger.md
- FINAL PHASE NOTE: this branch is unreleased. Once ingest.EXTRACTION_VERSION has been consolidated to 11 (one bump over v0.3.0's 10), do NOT bump it again: extend the v11 comment instead, since no user can hold an intermediate version.
- Review-fix loop ids start with "R-": they have no corpus case; for them case_passes means pytest, smoke_e2e and the corpus gate all pass on the integrated tip.
`

const HUNT_SCHEMA = {
  type: 'object',
  properties: {
    case_id: { type: 'string' },
    pdf_path: { type: 'string' },
    property_verified: { type: 'string', description: 'how you confirmed the PDF really has the niche property (tool + result)' },
    variants_tried: { type: 'integer' },
    tested_commit: { type: 'string' },
    app_reported_success: { type: 'boolean' },
    check_passes_now: { type: 'boolean' },
    failures: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          title: { type: 'string' },
          severity: { type: 'string', enum: ['blocker', 'major', 'minor'] },
          symptom: { type: 'string' },
          expected: { type: 'string' },
          evidence: { type: 'string', description: 'report.json fields, tracebacks, extracted text snippets' },
          suspected_area: { type: 'string', description: 'file:function of the likely root cause, e.g. src/booktr/engine/ingest.py:_page_kind' },
        },
        required: ['title', 'severity', 'symptom', 'expected', 'evidence', 'suspected_area'],
      },
    },
    follow_up_niches: {
      type: 'array',
      items: { type: 'object', properties: { slug: { type: 'string' }, theme: { type: 'string' } }, required: ['slug', 'theme'] },
    },
  },
  required: ['case_id', 'pdf_path', 'property_verified', 'app_reported_success', 'check_passes_now', 'failures', 'follow_up_niches'],
}

const FIX_SCHEMA = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['committed', 'already_passing', 'wont_fix', 'failed'] },
    branch: { type: 'string' },
    commit: { type: 'string' },
    files_changed: { type: 'array', items: { type: 'string' } },
    root_cause: { type: 'string' },
    summary: { type: 'string' },
    tests_added: { type: 'array', items: { type: 'string' } },
    check_py_changed: { type: 'boolean' },
    check_py_change_reason: { type: 'string' },
    notes: { type: 'string' },
  },
  required: ['status', 'root_cause', 'summary', 'notes'],
}

const INTEG_SCHEMA = {
  type: 'object',
  properties: {
    results: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          loop_id: { type: 'string' },
          commit: { type: 'string' },
          merged: { type: 'boolean' },
          new_commit: { type: 'string' },
          case_passes: { type: 'boolean' },
          reason: { type: 'string' },
        },
        required: ['loop_id', 'merged', 'case_passes', 'reason'],
      },
    },
    tip: { type: 'string' },
    pytest: { type: 'string' },
    gate_summary: { type: 'string' },
  },
  required: ['results', 'tip', 'pytest', 'gate_summary'],
}

function huntPrompt(item) {
  return `You are a PDF HUNTER in a continuous find→fix loop hardening BookTr. Your niche: "${item.slug}" — ${item.theme}
${COMMON}
YOUR JOB (case id ${item.id}, workspace ${S}/corpus/${item.id}/ — create it; write nothing outside it except a snapshot via snap.sh). Put harness output dirs under ${S}/corpus/${item.id}/runs/ (git-ignored). Keep committed files (PDF variants, generator, case.json, check.py, truth json) small, ideally < 5 MB each: the corpus is pushed to GitHub.
1. Snapshot the current app: \`${S}/harness/snap.sh ${item.id}-h\`. Skim the relevant parts of the snapshot's src/booktr (engine/ingest.py, segment.py, typeset.py, publication.py, validation.py, errors.py) to understand how this niche could break it.
2. Synthesize a realistic but ultra-niche PDF for this theme with the tools venv (synthetic generation only — do not download files from the internet). Verify the niche property actually holds by inspecting the file (pikepdf/pymupdf/pdfplumber), not by assumption. Your goal is to MINIMIZE the app's success rate: try up to 3 variants within the niche and keep the one(s) that break it worst, but stay plausible for a real document a Windows user might feed the app (Microsoft Print to PDF, Word Save-as-PDF, scanner software, phone scan apps, library e-books, academic papers).
3. Run it through the harness (default --mock normal unless your theme names a mock mode). Inspect report.json AND the output PDF (open it with pymupdf/pdfplumber, render pages to PNG and look at them with the Read tool when layout matters).
4. Write the ORACLE: case.json and check.py in your workspace. check.py must encode what a correct Windows app should do for THIS input, judged as the end user: either (a) success with a complete, readable Czech PDF — every source body paragraph represented by translated text (mock: "CZ:" prefix / OCR mock strings for scans), no lost first page, illustrations once and intact (not strips), no garbage pages, mixed-script characters preserved; or (b) for genuinely unprocessable input, a clean refusal (BookTrError with a sensible code and Czech-facing message; never an unhandled traceback, hang, or false success). Be strict but fair; do not demand things the mock cannot produce. Keep it deterministic and fast; it may read report['output_pdf'] with pdfplumber/pymupdf.
5. Run check.py on your report. If it passes, create the marker file BASELINE_PASS (the app handles this niche) and report no failures. Otherwise list every distinct failure with concrete evidence and your best root-cause location.
6. Suggest up to 2 follow_up_niches: DIFFERENT, nastier niches this exploration suggests (short kebab slug + one-sentence theme).
Do not modify the repo or ${S}/integ. Keep any single harness run under 10 minutes.`
}

function fixPrompt(item, hunt, iter, feedback) {
  return `You are a FIXER in a continuous find→fix loop hardening BookTr for Windows. Loop ${item.id} (iteration ${iter}/${MAX_ITERS}). Niche: ${item.theme}
${COMMON}
HUNTER REPORT for corpus case ${S}/corpus/${item.id}/ (PDF: ${hunt.pdf_path}):
${JSON.stringify(hunt.failures, null, 1)}
${feedback ? `\nPREVIOUS ATTEMPT FEEDBACK (from integrator/earlier iteration — address it):\n${feedback}\n` : ''}
You are running inside your own isolated git worktree (your cwd). Steps:
1. \`git checkout -B loop/${item.id}-i${iter} claude/pdf-hardening\` so you start from the latest integrated fixes. Read ${S}/reports/ledger.md to see what others already changed.
2. Reproduce: \`${S}/harness/run.sh "$PWD" <pdf> ${S}/corpus/${item.id}/fix-i${iter} <harness_args from case.json>\` then \`cd ${S}/corpus/${item.id} && ${TPY} check.py ${S}/corpus/${item.id}/fix-i${iter}/report.json\`. If it ALREADY PASSES on the latest tip (another loop fixed the root cause), return status "already_passing" without changing anything.
3. Find and fix the ROOT CAUSE generally — never special-case this fixture (no filename/hash/size checks). Prefer a small, localized diff: several other fixers are editing the same engine concurrently and the integrator must cherry-pick cleanly. Rules: change only src/booktr/** and tests/** (the code the Windows app ships); no new dependencies (the Windows build is hash-locked to build/windows-x64.lock); Windows-safe code (pathlib, explicit encoding="utf-8", no POSIX-only APIs, no shelling out); user-facing messages in Czech following errors.py / strings_cs.py conventions; never log API keys or book content; keep resume/checkpoint fingerprints coherent (bump extraction/contract versions only if outputs change semantics, and say so).
4. Do NOT add any new tests or test files (the user asked for no new tests in this phase). Existing tests must keep passing; you may adjust an existing test only if your fix deliberately changes the behaviour it asserts, and say so in notes.
5. Verify: \`PYTHONPATH="$PWD/src" ${VPY} -m pytest -q\` must fully pass (run from your worktree root), \`PYTHONPATH="$PWD/src" ${VPY} tests/smoke_e2e.py\` must pass, the corpus case check.py must pass against your worktree (harness with SNAP_DIR="$PWD"), and \`python3 ${S}/harness/regress.py "$PWD" --gate --tag fix-${item.id}\` must not newly fail.
6. If check.py is genuinely wrong/unfair (demands something incorrect), you may fix check.py in the corpus dir — set check_py_changed and justify it. Never weaken it just to pass.
7. Commit on your branch with a clear message ending with the line "${TRAILER}". Do not push. Return the full commit SHA and branch.
If after real effort the input is unfixable within scope, return "wont_fix" with reasons (and make sure the app at least refuses cleanly — that IS a fix you should commit).`
}

function integratePrompt(batch) {
  return `You are the INTEGRATOR of a continuous find→fix loop hardening BookTr (Windows app). You alone may modify ${S}/integ (worktree of branch claude/pdf-hardening).
${COMMON}
Fix commits to integrate now (each from a fixer's branch; all are in the shared repo object store):
${JSON.stringify(batch.map(b => ({ loop_id: b.loop_id, commit: b.commit, branch: b.branch, root_cause: b.root_cause, summary: b.summary, files: b.files_changed })), null, 1)}

Procedure (work in ${S}/integ):
0. A sibling workflow has its own integrator. Take the shared lock first: \`until mkdir ${S}/integ.lock 2>/dev/null; do sleep 20; done\` (if \`find ${S}/integ.lock -maxdepth 0 -mmin +90\` prints it, it is stale: remove it and take it). Release it with \`rm -rf ${S}/integ.lock\` as your very last step, on success AND on failure.
1. \`git -C ${S}/integ status\` must be clean (if a previous integrator died mid cherry-pick: \`git cherry-pick --abort\` then \`git reset --hard $(cat ${S}/integ-validated-tip)\`); note the starting tip.
2. For each commit in order: \`git -C ${S}/integ cherry-pick <sha>\`. Resolve conflicts by understanding BOTH intents (read the ledger; keep earlier merged behaviour working). If two fixes address the same root cause, keep the better one and adapt. If a commit is unsalvageable, \`git cherry-pick --abort\` and mark it merged=false with the reason.
3. Validate the combined tip: \`cd ${S}/integ && PYTHONPATH=${S}/integ/src ${VPY} -m pytest -q\`, \`PYTHONPATH=${S}/integ/src ${VPY} tests/smoke_e2e.py\`, each batch case: \`python3 ${S}/harness/regress.py ${S}/integ --only <loop_id> --tag integ\`, and the gate: \`python3 ${S}/harness/regress.py ${S}/integ --gate --tag integ\`.
4. If something fails, bisect within the batch: drop (git reset --hard to before it / revert) the offending commit(s) and re-validate, so the branch tip always passes pytest, smoke and the gate. A dropped commit gets merged=false with a precise reason the fixer can act on (failing test names, check.py output, conflict description).
5. For each merged commit whose case now passes: \`touch ${S}/corpus/<loop_id>/FIXED\` and append to ${S}/reports/ledger.md: loop id, new commit sha, root cause, files, one line on behaviour change.
6. Once the tip passes pytest, smoke and the gate, record it: \`git -C ${S}/integ rev-parse HEAD > ${S}/integ-validated-tip\` (a background job pushes that SHA). Do not push. Do not touch ${REPO}'s own checkout. Release the lock. Return per-commit results, the final tip SHA, the pytest summary line and the gate summary.`
}

// ---- batching integrator (single integration agent at a time) ----
const pending = []
let integrating = false
function submitFix(fix) {
  return new Promise(resolve => { pending.push({ fix, resolve }); kick() })
}
async function kick() {
  if (integrating || !pending.length) return
  integrating = true
  const batch = pending.splice(0, 6)
  try {
    const r = await agent(integratePrompt(batch.map(b => b.fix)), {
      label: `integrate:${batch.map(b => b.fix.loop_id).join(',')}`, phase: 'Integrate', schema: INTEG_SCHEMA,
    })
    for (const b of batch) {
      const res = r && r.results ? r.results.find(x => x.loop_id === b.fix.loop_id) : null
      b.resolve(res || { loop_id: b.fix.loop_id, merged: false, case_passes: false, reason: 'integrator returned no result for this commit' })
    }
    if (r) log(`integrated batch [${batch.map(b => b.fix.loop_id).join(', ')}] → tip ${String(r.tip).slice(0, 8)}; ${r.gate_summary}`)
  } catch (e) {
    for (const b of batch) b.resolve({ loop_id: b.fix.loop_id, merged: false, case_passes: false, reason: 'integrator error: ' + String(e) })
  } finally {
    integrating = false
    kick()
  }
}

// ---- dedup of concurrent fixes on the same root cause ----
const inflight = new Map()
function areaKey(hunt) {
  const a = (hunt.failures[0] && hunt.failures[0].suspected_area) || ''
  return a.replace(/\s+/g, '').toLowerCase()
}

async function fixLoop(item, hunt, startFeedback) {
  let feedback = startFeedback || null
  for (let iter = 1; iter <= MAX_ITERS; iter++) {
    const key = areaKey(hunt)
    if (key && inflight.has(key)) {
      log(`${item.id}: waiting for in-flight fix on ${key}`)
      await inflight.get(key).catch(() => null)
    }
    let release
    const p = new Promise(r => { release = r })
    if (key) inflight.set(key, p)
    try {
      const fix = await agent(fixPrompt(item, hunt, iter, feedback), {
        label: `fix:${item.id}#${iter}`, phase: 'Fix', schema: FIX_SCHEMA, isolation: 'worktree',
      })
      if (!fix) return { status: 'fixer_failed', iter }
      if (fix.status === 'already_passing') return { status: 'fixed_elsewhere', iter, fix }
      if (fix.status !== 'committed' || !fix.commit) {
        feedback = `Previous fixer returned ${fix.status}: ${fix.notes}`
        if (fix.status === 'wont_fix') return { status: 'wont_fix', iter, fix }
        continue
      }
      const integ = await submitFix({ loop_id: item.id, ...fix })
      if (integ.merged && integ.case_passes) return { status: 'fixed', iter, fix, integ }
      feedback = `Integrator verdict for ${fix.commit}: merged=${integ.merged} case_passes=${integ.case_passes}. ${integ.reason}`
    } finally {
      if (key && inflight.get(key) === p) inflight.delete(key)
      release()
    }
  }
  return { status: 'unresolved', feedback }
}


// ======================= FINAL PHASE =======================
// args.startPhase: 'Sweep' (default) | 'Consolidate' | 'Review' | 'Final' -- skip earlier phases after an interruption.
const ORDER = ['Sweep', 'Consolidate', 'Review', 'Final']
const START = ORDER.indexOf(A.startPhase || 'Sweep')
const BASE = 'a8f4595'
const result = { sweep: null, sweepRefix: [], consolidate: null, reviews: [], verified: [], fixes: [], finalSweep: null }

const VERDICT_SCHEMA = {
  type: 'object',
  properties: { verdicts: { type: 'array', items: { type: 'object', properties: {
    id: { type: 'string' }, confirmed: { type: 'boolean' }, severity: { type: 'string', enum: ['important', 'nit'] },
    reason: { type: 'string', description: 'how you reproduced or refuted it' }, fix_hint: { type: 'string' } }, required: ['id', 'confirmed', 'severity', 'reason'] } } },
  required: ['verdicts'],
}

// ======================= FINAL PHASE, PART 2 (continuation after a usage-limit stop) =======================
// No new tests in this phase (user request). Baked inputs from the interrupted run's journal:
const D = {"pending": [{"lens": "resume-state", "items": [{"id": "v10-scan-migration-freezes-v030-output", "file": "src/booktr/engine/__init__.py", "line": 142, "severity": "important", "summary": "The new v10 arm of the all-scan migration (`for old in (9, 10)`) keeps the v0.3.0 pages.json, book.json and every downstream artifact as if they were v11. For v10 jobs it saves nothing, because OCR replays free from the v0.3.0 visual checkpoints. Resumed v0.3.0 scan books therefore never get the v11 segmentation and OCR-page fixes.", "failure_scenario": "A v0.3.0 job of a scanned book containing a duplex notice page (\"This page intentionally left blank\") is resumed or rerun after the upgrade. The output still prints the translated notice (\"CZ: This page intentionally left blank.\"), while a fresh v11 run drops it. The same goes for every other book.json-level v11 change on OCR'd text.", "evidence": "craft/scan-plain.pdf (3 plain JPEG page scans) with --ocr-truth craft/truth-blank.json and --mock pseudo. v0.3.0 output contained 'Thisš pageš intentionallyš leftš blankš'. The tip on the same job made 0 calls (migrated) and its output still contains it; the tip clean run's output does not; grep of book.json gave 1 vs 0. Refusing costs nothing: for craft/scan-icc.pdf (migration refused) the tip after v0.3.0 made 0 API calls too (`True {}`), because `_visual_request` replays from the v0.3.0 `visual-page-*` chunks. The ledger (CONS entry) also states that refused v0.3.0 books replay OCR with 0 API calls.", "verifier": "Reproduced in /home/user/harden/review/verify-rs/f2-*. I checked that the snapshots match: review-resume equals integ src at 460b90a, and base-snap equals a8f4595. I ran v0.3.0 on craft/scan-plain.pdf with --ocr-truth truth-blank.json --mock pseudo, then ran the tip on the same job. The tip made 0 API calls (migrated) and its output PDF still contains 'intentionallyš' once. A clean tip run makes 3 OCR calls and contains it 0 times. Code: __init__.py:141-143 calls `ensure_fingerprint(\"extraction\", signature, [], [])` for old in (9, 10), so book.json and every downstream artifact from v0.3.0 is kept. One part of the finding is inaccurate. Refusing is not quite free: OCR replays from the visual checkpoints, but changed chapters are translated again. On scan-icc (refused), the tip after v0.3.0 made {'TRANSLATE': 1, 'REVIEW': 1}, not {}, and its output dropped the notice. Native v0.3.0 books already pay that same cost. The arm also buys nothing for real users. No release ever shipped extraction 9: v0.2.0 (64ad20d) has EXTRACTION_VERSION = 8, v0.3.0 has 10, and the GitHub releases are v0.1.4, v0.2.0 and v0.3.0. So the only live arm is the one that freezes v0.3.0 scan books. Any v0.3.0 scan job that is resumed or picked again (from_pdf reuses the jobs/<sha1> folder) hits this.", "fix_hint": "Drop the migration for v10, i.e. remove the `for old in (9, 10)` block. v9 never shipped, so the whole all-scan migration can go; v0.3.0 scans replay their OCR from the visual checkpoints."}, {"id": "resume-skips-source-normalisation", "file": "src/booktr/state.py", "line": 87, "severity": "important", "summary": "Junk-prefix stripping and portfolio/attachment unwrapping happen only in Job._from_source (when a file is picked). Resuming an interrupted job from the start screen (list_unfinished, then Job(dir), then Engine.run) reuses the v0.3.0 source.pdf as it is. ingest.run neither strips nor unwraps.", "failure_scenario": "(a) A v0.3.0 job for a download with a PHP warning before %PDF- (>1 KB) failed in v0.3.0 and was left 'running'. After the upgrade the start screen offers it; 'Pokračovat' fails with bad_pdf, and the job is now marked permanently 'refused', although picking the same file again translates fine. (b) An interrupted v0.3.0 job for an interlibrary-loan wrapper or portfolio resumes and 'successfully' produces a Czech translation of the one-page delivery cover letter, not the attached book. That is the false success that fix 45 removed.", "evidence": "bin/resume_dir.py reopens the folder like gui.show_resume. Corpus 19 a_php_warning_prefix.pdf (%PDF- at offset 2076): v0.3.0 gave `bad_pdf ... Data format error`, status running. Resume on the tip: `listed for resume: [...]`, then `ERR BookTrError bad_pdf`, status 'refused'. Re-picking the file on the tip: `True {'TRANSLATE': 1, 'REVIEW': 1}`. Corpus 45 ill-delivery.pdf: v0.3.0 job set to running, then resumed on the tip: `OK ... {}` with output text 'CZ: Interlibraryš Loanš Electronicš Deliveryš ... Thisš firstš pageš isš onlyš a deliveryš coverš sheet...'.", "verifier": "Code: attached_book and _pdf_header_offset are called only in state.Job._from_source (state.py:94-108). gui.show_resume -> start_job(job) and Engine/ingest just open job.source_pdf (grep finds no other caller). (a) Running v0.3.0 on corpus 19 a_php_warning_prefix.pdf gave bad_pdf 'Data format error'. progress.json showed status 'running', and source.pdf begins with '<br />...Deprecated'. Resuming on the tip via Job(dir) (resume_dir.py): it was listed by list_unfinished, then failed with `ERR BookTrError bad_pdf`, and the status became 'refused'. (b) I killed v0.3.0 on corpus 45 ill-delivery.pdf at translate 0/1 (status running). Resuming on the tip gave `OK ... {'TRANSLATE': 1, 'REVIEW': 1}`, and the output text is 'CZ: Interlibraryš Loanš Electronicš Deliveryš ... Thisš firstš pageš isš onlyš a deliveryš coverš sheetš', i.e. a false success. v0.3.0 leaves every load failure 'running', and the GUI puts the first unfinished job on the start screen. So a user who ever tried such a download in v0.3.0 meets this the first time they open the upgraded app. Picking the file again works, but a non-technical user is told the book is bad.", "fix_hint": "Normalise source.pdf on resume as well: run the junk-prefix strip and attached_book unwrap on an existing job's source.pdf (for example in Engine.run or Job.__init__ for source.pdf), rewriting it atomically before ingest."}]}, {"lens": "privacy-ux", "items": [{"id": "cutoff-warning-never-shown", "file": "src/booktr/engine/ingest.py", "line": 3679, "severity": "important", "summary": "For a cut-off download (FA12), ingest writes a Czech notice to warnings.json: the file is incomplete, page N is missing a picture or text, download it again. That file stays in %APPDATA%\\BookTr\\jobs\\<sha>\\ and the user never sees it. The finished screen shows only the old generic line 'Některá místa vyžadují kontrolu. Podrobnosti jsou u uložené knihy.' Nothing is written next to the saved book, and the output PDF contains no notice, so the details the message points to do not exist.", "failure_scenario": "The user picks a PDF whose download was interrupted. The app reports 'Vaše kniha je hotová.', the Desktop folder holds only 'Kniha – … (česky).pdf', and the missing picture on page 8 is never named. The one useful instruction ('stáhněte knihu znovu') never reaches her. Before the branch nothing wrote warnings.json, so this GUI line was dead code. The branch made it live with a misleading pointer.", "evidence": "Ran /home/user/harden/harness/run.sh on corpus/FA12…/a_cut_in_last_jpeg.pdf with --mock pseudo. Result: success=True, `find fa12a/output` lists only the PDF, and jobs/*/warnings.json holds ['Soubor PDF je neúplný … stáhněte knihu znovu.', 'Strana 8 původní knihy je neúplná: chybí obrázek.']. A pymupdf search of the output for 'neúpln'/'stáhněte' returns False. gui.py:320-324 only checks that warnings.json is non-empty and prints the generic 'Podrobnosti jsou u uložené knihy.' `git grep warnings.json a8f4595 -- src` shows that at the base only gui.py read the file and nothing wrote it.", "verifier": "Reproduced on snapshot 460b90a (/home/user/harden/snaps/vpux) by running run.sh on corpus FA12 a_cut_in_last_jpeg.pdf with --mock pseudo. The run reported success=True and job status done. The job's warnings.json holds the Czech notice ('Soubor PDF je neúplný … stáhněte knihu znovu.' and 'Strana 8 původní knihy je neúplná: chybí obrázek.'). The output folder contains only 'Kniha – a cut in last jpeg (česky).pdf'. A pymupdf search of the output for 'neúpln', 'stáhn', 'incomplete' and 'missing' found none of them. The only code that reads warnings.json is gui.py:320-324, which checks the list is non-empty and then shows the generic line 'Některá místa vyžadují kontrolu. Podrobnosti jsou u uložené knihy.' Nothing writes these details next to the saved book. At a8f4595 nothing wrote warnings.json, so the branch makes this misleading line reachable and the 're-download' instruction is lost. A real user with an interrupted download would hit it.", "fix_hint": "In show_done, display the warnings.json entries themselves, at least the _CUT_OFF_NOTICE text, instead of pointing to details that do not exist (or write them next to the output PDF)."}]}, {"lens": "interactions", "items": [{"id": "tiles-disabled-by-any-live-text", "file": "src/booktr/engine/ingest.py", "line": 3290, "severity": "important", "summary": "Fix 02's tile detection runs only when the page has no text at all: `tiles = ([] if text.strip() or any(...scan_background...) else _scan_tiles(...))`. A tiled per-line scan that also carries a live header or footer (for example Edge/Chrome print headers: date, title, file URL, \"1/3\") is never OCR'd. Fix 54's text_raster fallback cannot rescue it either, because each one-line strip is under 3% of the page and has fewer than 3 lines.", "failure_scenario": "This is the issue #2 input (one raster strip per text line, union coverage under 85%) plus a live 8 pt header and footer. With 1 page the header text survives as \"body\", so the job reports SUCCESS with 0 OCR calls and all 24 English line strips reprinted as pictures in the Czech book. That is the exact false success issue #2 forbids. With 3 pages the repeated header and footer are stripped as running margins, and the job is PERMANENTLY refused: bad_pdf \"No readable text found on any of 3 source pages\", status 'refused' via Engine._refuse. The same PDF without the header is OCR'd correctly (3 OCR calls).", "evidence": "Generator /home/user/harden/review/interactions/mk_t1.py and mk_t1b.py; PDFs in t1/. Runs with run.sh on snap 460b90a:\n- plain.pdf (no stamp): success, api_calls {'OCR': 3, ...}.\n- stamp.pdf (3 pages): success False, BookTrError bad_pdf 'No readable text found on any of 3 source pages', api_calls {}.\n- stamp1.pdf (1 page, --mock pseudo): success True, api_calls {'LANG':1,'TRANSLATE':1,'REVIEW':1}, no OCR; book paragraphs ['12/17/26, 10:04 AM The Old House', 'file:///C:/...the-old-house.html 1/3']; output page 1 has images: 24.\nCode: ingest.run lines 143-144 of run() (file line ~3290): tiles gated on `text.strip()`. The text_raster rescue loop (file line ~3391) needs an area of at least 3% of the page and at least 3 text lines per raster.", "verifier": "Reproduced on a fresh snapshot of 460b90a (/home/user/harden/snaps/verify-inter); PDFs were regenerated with the reviewer's mk_t1b.py into /home/user/harden/review/verify-interactions. plain3 (no stamp): success, OCR 3, 0 images in the output. stamp3 (live 8 pt header and footer): success False, BookTrError bad_pdf 'No readable text found on any of 3 source pages', api_calls {}, job_status 'refused'. stamp1 (1 page, --mock pseudo): success True with no OCR call; the only paragraphs are the header and footer, and output page 2 carries all 24 English line-strip images. That is the false success issue #2 forbids. The code matches: lines 3290-3291 read `tiles = ([] if text.strip() or any(...scan_background...) else _scan_tiles(...))`. I also tried issue-like band geometry: 6 bands of 4 lines each, 58% coverage, plus the same header and footer (mk_bands.py). The text_raster rescue does not save it either. Only 2 of 3 pages were OCR'd, and the output reprints 16 English band images (output pages [0,5,5,6]); page 3 was never OCR'd. So the bug is wider than the per-line-strip case the reviewer described.", "fix_hint": "Stop gating _scan_tiles on text.strip(). Run it whenever the page's live text sits outside the tiles or is only running-margin text, for example when the non-margin chars over the tiles are fewer than MIN_TEXT_CHARS."}, {"id": "scanned-document-global-flag", "file": "src/booktr/engine/ingest.py", "line": 3230, "severity": "important", "summary": "`scanned_document = not _has_text_layer(pdf)` is a whole-document flag. Fix 03's rule (\"sparse scanned pages with small JBIG2/CCITT masks go to OCR\") is therefore switched off for every page as soon as ANY page has any text. Triggers: a digitiser's or library's native notice page, or a single FreeText annotation, which fix 33 flattens into page text before this flag is computed (the integrator chose that order for fix 03).", "failure_scenario": "A JBIG2/CCITT scan (corpus 03's keepers-log-scan.pdf) with either a native \"About this digital edition\" page appended, or one small FreeText note (Edge \"Add text\") on page 7. Pages 1-3 are no longer OCR'd: OCR runs 5 times instead of 8. The English title-page scan becomes the book cover, and the copyright and dedication masks are reprinted as English pictures. The job reports success.", "evidence": "Generator /home/user/harden/review/interactions/mk_t2.py plus an inline pymupdf add_freetext_annot script; PDFs t2/scan-plus-notice.pdf and t2/scan-freetext.pdf; corpus case 03 itself gets 8 OCR calls.\n- scan-plus-notice: success True, api_calls {'OCR': 5, ...}, book cover True, images 8. Output pages 0-3 = [1 image (cover), title, '1' with 1 image, '2' with 1 image].\n- scan-freetext: identical, {'OCR': 5, ...}, cover True.\nCode: `scanned_document = not _has_text_layer(pdf)` (computed after _flatten_text_annotations), used at `if scanned_document and assets and not full_scan:`.", "verifier": "Ran corpus 03's keepers-log-scan.pdf as the base: success, OCR 8, cover False, no images in the output. scan-plus-notice.pdf (reviewer's mk_t2.py appends one native notice page) with --mock pseudo: success True, OCR 5, cover True, output pages carry images [1,0,1,1,0]. The English title scan became the cover and the sparse pages were reprinted as masks. With --mock normal it failed validation on the native English notice page, which is an artifact of the mock. scan-freetext.pdf (one pymupdf FreeText annotation on page 7, which I made myself): success True, OCR 4 (the reviewer saw 5; the difference is annotation placement), cover True, output images [1,0,1,1,1]. In the code, `scanned_document = not _has_text_layer(pdf)` (line 3230) is computed after _flatten_text_annotations, and it is the only gate of `if scanned_document and assets and not full_scan:` (line 3414). Google Books public-domain PDFs have exactly this shape (a native notice page plus image-only scan pages), so real users can hit it.", "fix_hint": "Decide per page: apply the sparse bilevel/strip rule whenever the page has no non-annotation text of its own and most other pages are image-only. Do not use a whole-document text-layer flag."}, {"id": "outlined-text-disabled-by-live-folio", "file": "src/booktr/engine/ingest.py", "line": 3424, "severity": "important", "summary": "Fix 57's outlined-lettering detection is gated on `if not text.strip() and not full_scan:`. A page whose prose was converted to outlines but whose page number (or any running head) is still live text is never OCR'd.", "failure_scenario": "This is corpus 57's outlined article with the folio left as live text, a common partial-outline export. All 3 pages go down the native path with only the folio. The folio is dropped, and the job is PERMANENTLY refused with bad_pdf \"No readable text found on any of 3 source pages\", although the article is fully readable and the same file without the live folio succeeds. With non-repeating live text, the outlined paragraphs would instead be reprinted as English vector pictures.", "evidence": "Generator /home/user/harden/review/interactions/t3/gen57b.py (a copy of corpus 57's make_pdf.py with the folio drawn via drawCentredString); t3/outlined-livefolio.pdf (pymupdf text per page: ['1','2','3']).\nrun.sh --mock normal: success False, BookTrError bad_pdf 'No readable text found on any of 3 source pages', api_calls {}.\nCode: `if not text.strip() and not full_scan:  # Text converted to outlines ...`.", "verifier": "Took the reviewer's gen57b.py, a copy of corpus 57's make_pdf.py that draws the folio with drawCentredString and drops _strip_fonts, which is needed to keep the live font. I regenerated the PDF in my scratch directory; its pymupdf text per page is ['1','2','3']. run.sh --mock normal: success False, bad_pdf 'No readable text found on any of 3 source pages', api_calls {}, status refused. The corpus 57 outlined.pdf succeeds on the same snapshot with OCR 3. In the code, line 3424 `if not text.strip() and not full_scan:` gates the whole _outlined_text detection. A user would hit this when a designer outlines body text but leaves master-page folios live. That input is uncommon, but the result is a permanent refusal of a readable book.", "fix_hint": "Gate outlined-text detection on the absence of body text (non-running-margin chars below MIN_TEXT_CHARS), not on `not text.strip()`."}, {"id": "encrypted-cutoff-download-unflagged", "file": "src/booktr/engine/ingest.py", "line": 3176, "severity": "important", "summary": "An ordering bug between fix 17 (_without_security) and FA12 (cut-off download detection). Every encrypted PDF that opens with the empty password (ordinary owner-restricted ebooks) is replaced by PDFium's decrypted bytes, and the damaged-xref and cut-off branch is gated on `not isinstance(source, bytes)`. A truncated download of an owner-restricted book therefore never runs _cut_off_object, adds no page warning, and writes no warnings.json. The ledger acknowledges this gap only for joined files.", "failure_scenario": "A 4-page book whose last incremental update was cut halfway through its last stream (FA12 style). Unencrypted: success, with the extraction warning 'Source page 4 is incomplete ... its text ends early' and a Czech warnings.json shown on the finished screen. The SAME file with an owner password (AES-128, copy forbidden): success with no warnings and no warnings.json. The mother is never told that part of the book is missing.", "evidence": "Generator /home/user/harden/review/interactions/mk_t5c.py; t5/plain-inc-cut.pdf vs t5/enc-inc-cut.pdf (FPDF_GetSecurityHandlerRevision 4).\n- plain: success True, extraction_report.warnings ['Source page 4 is incomplete: the PDF file is cut off ...']; warnings.json present ('Soubor PDF je neúplný ...', 'Strana 4 původní knihy je neúplná: chybí konec textu.').\n- enc: success True, warnings [], warnings.json absent.\nCode: `decrypted = None if isinstance(source, bytes) else _without_security(pdf, source)` ... `source = decrypted`, then `if not isinstance(source, bytes) and _xref_damaged(layout_pdf, source, len(pdf)):` (the only place _cut_off_object/_cut_off_damage are called).", "verifier": "Ran the reviewer's mk_t5c.py into my scratch t5/. PDFium reads 4 pages in both files; the encrypted one has security handler revision 4. plain-inc-cut --mock pseudo: success, with extraction warning 'Source page 4 is incomplete: the PDF file is cut off ...' and a warnings.json in the job. enc-inc-cut: success, warnings [], no warnings.json. In the code, `decrypted = None if isinstance(source, bytes) else _without_security(pdf, source)` replaces source with bytes. Then `if not isinstance(source, bytes) and _xref_damaged(...)` (line 3176), the only caller of _cut_off_object/_cut_off_damage, is skipped. The ledger names only the joined-file gap. Owner-restricted ebooks are common, so a truncated download of one silently produces a book whose last page is incomplete.", "fix_hint": "Run the _xref_damaged/_cut_off_object check on the original file path before swapping in the decrypted bytes (as for joined parts), and carry the damage map over to the decrypted copy."}]}], "perf": [{"id": "native-ingest-2.4x", "file": "src/booktr/engine/ingest.py", "line": 3274, "severity": "important", "summary": "Ingest of ordinary digital books is about 2.4x slower than a8f4595. The cost grows linearly with page count and accounts for most of case 32's 194 s -> 305 s. About 70% of the extra time comes from three places: (a) a second full content-stream parse per page (see finding double-parse-glyph-id-fonts); (b) the custom visibility interpreter `visibility.reader_page` / `_visible_layout`, which overrides `render_char` for every glyph; (c) `document.extract_layout` taking 14.6 s vs 3.4 s on base. Inside (c) the largest items are `_column_gutters` 4.9 s, `_lines` 6.2 s vs 4.9 s, `without_running_margins` 3.4 s vs 2.7 s, `without_overprints` 2.3 s, `_side_by_side` 1.0 s, and `decoded_texts` / `readable_glyphs` / `decode_legacy_cyrillic` together about 1.6 s.", "failure_scenario": "A 950-page novel (case 32, --mock pseudo): ingest takes 160 s on the tip vs 68 s on base. A 150-page two-column paper: 79 s vs 32 s. On a modest 4-core Windows PC, likely slower than this Linux box, the progress bar sits in the reading stage 1.5 to 2.5 minutes longer per long book before any translation starts.", "evidence": "Driver bin/go.sh with --mock pseudo, ingest seconds base -> tip:\n- novel300 (321 pages): 21.4 -> 51.3\n- the_salt_road.pdf (953 pages): 68.0 -> 159.8, VmHWM 117 MB -> 112 MB\n- twocol150: 31.9 -> 78.8\n- corpus 30 dictionary: 2.25 -> 5.58\n- corpus 31 monster paragraph: 2.48 -> 6.82\n- 3-page dense 4.5 pt letter: 3.4 -> 10.1\n- 2-page 8-column broadsheet: 9.7 -> 33.2\n\nUnprofiled function wall times (bin/timed.py) on novel300, tip ingest 52.7 s: `reader_page` 15.96 s (of which `_visible_layout` 8.26 s), `_glyph_id_fonts` 13.43 s, `extract_layout` 14.56 s, `_lines` 6.19 s, `_column_gutters` 4.90 s, `without_running_margins` 3.37 s, `without_overprints` 2.30 s.\nBase, ingest 22.4 s: `extract_layout` 3.38 s, `_lines` 4.90 s, `without_running_margins` 2.73 s.\n\nPer-page cost is flat (0.160 s/page at 321 pages, 0.168 s/page at 953 pages), so this is a constant-factor slowdown, not quadratic."}, {"id": "audit-reading-text-quadratic", "file": "src/booktr/engine/publication.py", "line": 202, "severity": "important", "summary": "`publication.audit` calls `_reading_text(path, page, index)` for every output page whose text contains Hebrew/Arabic letters or combining-mark clusters. Each call reopens the whole output PDF with `pdfplumber.open(path, pages=[index + 1])`. Opening rebuilds the pdfminer document and walks the entire page tree, so each call costs O(total pages) and the audit costs O(pages^2) for mixed-script books. These are the issue #2 'preserve mixed scripts' books and IPA/linguistics texts.", "failure_scenario": "An English scholarly book that quotes Hebrew/Arabic words on most pages (as in issue #2) and comes out as a 600-page Czech PDF. Typeset spends about 3 minutes, and this grows quadratically, inside the post-compile audit while the UI shows the typesetting stage frozen. A 1000-page output would take about 8 minutes or more. The stage is on the critical path of every export and reprint.", "evidence": "bin/make_rtlbook.py builds an A5 book with one Hebrew and one Arabic word per paragraph; full pipeline, tip, --mock pseudo:\n- rtl300 -> typeset 31.97 s, `publication._reading_text` 200 calls 30.04 s (0.15 s/call)\n- rtl900 -> typeset 172.8 s, `_reading_text` 604 calls 167.12 s (0.277 s/call)\n3x the pages gave 5.6x the time.\n\nOpen cost alone (bin/bench_open.py): `pdfplumber.open(path, pages=[i+1])` with no parsing takes 0.064 s on a 254-page output and 0.194 to 0.230 s on the 778-page case 32 output.\n\nCode, publication.py:\n  `with pdfplumber.open(path, pages=[index + 1]) as pdf:\n        chars = with_actual_text(page, pdf.pages[0].chars)`\nIt is called from the per-page loop in audit:\n  `if (any(unicodedata.bidirectional(c) in (\"R\", \"AL\") for c in printed) or _mark_clusters(printed)):\n        printed = _reading_text(path, page, index).rstrip()`\n\nThe base fails these books with 'Rendered PDF text differs', so the check is a correctness fix. Its cost should come from opening pdfplumber once, outside the loop, and closing each page after use."}, {"id": "with-actual-text-quadratic", "file": "src/booktr/engine/ingest.py", "line": 2547, "severity": "important", "summary": "`with_actual_text` matches glyphs to /ActualText spans with `for key, ... in spans.items(): inside = [c for c in chars if ...]`, which costs O(spans x chars) per page. LibreOffice and Typst put every pointed Hebrew cluster in its own span, so spans grow with the text. On native right-to-left pages, `ingest.run` calls it twice per page: once in the undecodable gate (`with_actual_text(page, layout_pdf.pages[index].chars) if has_rtl(text)`) and again for the native chars.", "failure_scenario": "A native pointed-Hebrew source PDF (or any page with many /ActualText spans plus a Hebrew letter). A dense A4 page spends about 8 s in this function alone, against about 0.6 s per page for the whole base ingest. A 300-page Hebrew book with full A4 pages would add about 40 minutes of ingest on a modest PC. Even A5 pages from corpus 59 cost 0.11 to 0.14 s per call.", "evidence": "bin/spans.py times one call per page.\n- corpus 59 lo.pdf: 1324 chars / 614 span objects -> 0.115 s; 1474 / 670 -> 0.144 s\n- bin/make_hebdense.py (Typst, A4, 10 pt, corpus 59 content): 4713 chars / 1819 spans -> 1.654 s; 7329 chars / 2795 spans -> 4.142 s\nThat is about 32x the work for 5.5x the glyphs, so the growth is quadratic.\n\nWhole ingest of hebdense.pdf (2 pages): tip 13.55 s, of which `with_actual_text` takes 10.74 s over 4 calls; base 1.26 s.\n\nAn index of spans by x-range or baseline (or a sweep over glyphs sorted by x) would make this near-linear. The undecodable gate could also reuse the result for the native path."}, {"id": "double-parse-glyph-id-fonts", "file": "src/booktr/engine/ingest.py", "line": 2882, "severity": "important", "summary": "`_glyph_id_fonts` forces a full plain pdfplumber parse of every page that has text (`chars = pl_page.chars  # loads the page's fonts`). Shortly after, `visibility.reader_page` interprets the same content stream again with its own interpreter and calls `pl_page.flush_cache()`, discarding the first parse. Every native page is therefore interpreted twice by pdfminer, where base did it once. The first parse only serves to discover glyph-id fonts (and the unfiltered chars that `undecodable_share` reads).", "failure_scenario": "Every digital book pays one wasted pdfminer pass per page. This is about 17% of tip ingest: roughly 9 s on a 321-page novel and about 25 to 30 s on case 32's 953 pages.", "evidence": "In tip the call `if text.strip() and _glyph_id_fonts(layout_pdf.pages[index]):` runs before `reader_page`. `reader_page` does: `layout = _visible_layout(pl_page, states)` ... `pl_page.flush_cache(); pl_page._layout = layout`.\n\nThe novel profile (logs/tip-novel.prof) shows 635 calls to pdfminer `PDFPageInterpreter.render_contents` / `execute` for 319 pages. The base profile shows 319.\n\nbin/bench_parse.py on novel300: plain `.chars` 13.4 s, `reader_page` 15.7 s, both (as the tip does) 29.2 s.\n\nExperiment in the scratch copy review/performance/tipfix: one-line change to `_glyph_id_fonts(reader_page(layout_pdf.pages[index], page, oc_states))`. The fonts are loaded during reader_page's own interpretation, and reader_page caches its R2. render_contents then runs once per page (60 calls for 60 pages), and novel300 ingest drops from 52.7 s to 44.0 s."}, {"id": "on-ink-unbounded-render", "file": "src/booktr/engine/visibility.py", "line": 805, "severity": "important", "summary": "`_on_ink` renders the whole page at a fixed `scale = 2` (`pdfium_page.render(scale=scale, may_draw_forms=False).to_pil().convert(\"L\")`) whenever a page has any white glyph. It ignores the `RENDER_MAX_PIXELS` / `RENDER_MAX_SIDE` budget that `ingest._render_scale` applies to every other render. Memory therefore grows with page area: a 14400 pt (200 in, the PDF maximum) page becomes a 28800x28800 bitmap of about 2.5 GB, plus a grey copy of about 0.8 GB.", "failure_scenario": "A large-format poster or map PDF (200 x 200 in) with one white text line: peak RSS jumps from 42 MB (base) to 5.7 GB, and the page takes 6.2 s in this check. On an 8 GB Windows PC this pushes the app into heavy paging or MemoryError. Under a 3 GB limit the MemoryError is caught and logged as 'White-text check failed', so the check is silently skipped. A 100-inch page still needs about 0.8 GB.", "evidence": "bin/make_bigwhite.py builds a 14400x14400 pt page with 20 black lines and 1 white line.\n- tip: ingest 7.39 s, VmHWM 5,721,276 kB\n- base: ingest 0.06 s, VmHWM 42,152 kB\nbin/onink.py, which wraps `_on_ink`, records 1 call: 29 white glyphs, page 14400x14400, 6.21 s, VmHWM 5,716,112 kB.\nWith `ulimit -v 3000000`: MemoryError in PIL `Image.new` inside `convert`, peak 2.49 GB.\nOrdinary letter-size pages take about 10 ms, so only area is the problem. Using `min(2, ingest._render_scale(w, h))` and scaling glyph boxes by it would cap memory."}, {"id": "column-gutters-fallback-every-page", "file": "src/booktr/engine/document.py", "line": 618, "severity": "nit", "summary": "When no central gutter is found, which is every ordinary single-column page, `_column_gutters` runs a three-column search. It steps x 1 pt at a time across 70% of the text width and, at each step, rescans every row's glyphs (`sum(any(a < x + 1 and b > x for a, b in row) for row in rows)`). That costs O(text width in pt x glyphs) per page. It also runs on 8-column pages, where it cannot succeed because it requires exactly two clear strips.", "failure_scenario": "About 9% of ingest for an ordinary novel (4.9 s of 52.7 s over 321 pages). On large-format dense pages (a broadsheet newsletter, 1700 pt wide, 8 columns) it takes 4.2 s of a 13.3 s page.", "evidence": "Unprofiled (bin/timed.py):\n- novel300: `document._column_gutters` 316 calls 4.90 s\n- broad1.pdf (1700x2200 pt, 8 columns, 7 pt): `_column_gutters` 4.19 s of ingest 13.30 s\nIn the cProfile, the generator at document.py:620 was called 2,204,570 times for 316 pages (novel) and 289,425 times for one broadsheet page. Computing a per-x coverage histogram once (one pass over glyph intervals) would make this O(glyphs + width)."}, {"id": "encrypted-copy-memory", "file": "src/booktr/engine/ingest.py", "line": 3093, "severity": "nit", "summary": "For any encrypted (owner-password) source, `_without_security` keeps a full decrypted in-memory copy. It runs `pdf.save(buffer, ...)` then `buffer.getvalue()` and, for revision >= 4, first reads the whole file with `Path(path).read_bytes()` to search for /Crypt. Ingest then works from that bytes object. Peak memory grows by about 1.7x the file size, which base did not pay.", "failure_scenario": "A 400 MB owner-restricted scanned book would add roughly 0.7 GB of resident memory for the whole ingest on an 8 GB PC. This is the cost of a correctness fix, but scanning the file for /Crypt could use mmap, as `_unterminated_update` already does, instead of `read_bytes()`.", "evidence": "A 28.6 MB 60-page scan, encrypted with AES-256 R6 (owner password only, via pikepdf), --mock normal: base VmHWM 142,028 kB, tip 189,288 kB (+47 MB). The ingest time is the same (14.9 s vs 15.0 s). Code: `data = Path(path).read_bytes(); if CRYPT_FILTER.search(data): ...` followed by `pdf.save(buffer, flags=raw.FPDF_REMOVE_SECURITY) ... return buffer.getvalue()`."}], "cr": {"commit": "a0e0e60371774eca2b8fee977c505566a3e71331", "branch": "loop/R-clean-regressions-i1", "root_cause": "(1) document._isolated_folio, top branch: it treated any body-size number that was the first line of a page, started in the top 10% and sat more than 1.5 leadings above the next line as a folio. Weight, font and whether the page already had a folio were never checked, so bold diary year headings ('1943'..'1947') and bare chapter numbers were deleted. (2) extract_layout continuation detection: after a page with notes, any short column rule followed within 25 pt by a line of the note's size (within 1.5 pt) opened a continuation region. The sentence-end check only applied to Word's wide rules. A table header rule on the next page therefore pulled the table rows, the following heading and paragraphs into the previous note. This happened whenever the note text was the same size as the body (LibreOffice/pandoc docx), or close to it (11 pt body / 10 pt notes).", "summary": "The fix is in src/booktr/engine/document.py.\n\n- _isolated_folio's top branch now keeps the number if any of its glyphs is in a heavier face than the body (new _HEAVY_FONT regex: bold, black, heavy, or demi but not demilight; new helper _font_family strips the subset tag), or if the page already has a folio-shaped line in its bottom tenth. If the body face is itself bold, the old behaviour stays. A plain lone top number with no folio at the foot is still dropped as a pocket-book folio.\n- Continuation detection now records whether the previous note is unfinished (no closing [.!?]) and uses it for both kinds of rule. A rule only opens a continuation if one of these holds: the note broke off mid-sentence, the following line's size differs by at least 0.5 pt from the most common size of the column text above the rule, or there is no text above the rule. A rejected rule no longer ends the search, so a real note rule lower on the page can still match.\n\nThe only change to src/booktr/engine/ingest.py is the v11 comment (EXTRACTION_VERSION stays 11, as the FINAL PHASE NOTE requires).\n\nNew tests in tests/test_top_numbers_and_table_rules.py use hand-written PDF bytes with standard Helvetica and Helvetica-Bold. Four of them fail on tip 460b90a and pass here; the two guard tests (plain lone top folio still dropped, a real same-size note broken mid-sentence still continues under a short rule) pass on both.\n\nVerification:\n- pytest: 695 passed, 24 skipped.\n- smoke_e2e: OK.\n- Gate (--tag fix-R-clean-regressions): 91/91.\n- Review fixtures from /home/user/harden/review/clean-regressions: diary.pdf keeps all five years (30 paragraphs, as base a8f4595 had). In lo_nonfic.pdf the notes are now exactly the two real notes, and the table rows plus 'A short note on sources' stay in the body. fntable.pdf, which failed on base too, is now fixed. An ingest+build_book comparison of tip against this fix on all 19 review fixtures showed differences only in diary, fntable, lo_nonfic and lo/nonfic (the same document as lo_nonfic); the other 15 are byte-identical.", "files_changed": ["src/booktr/engine/document.py", "src/booktr/engine/ingest.py", "tests/test_top_numbers_and_table_rules.py"]}}
const R2 = { integrated: null, fixes: [], perfVerdicts: null, finalSweep: null }
const hintText = 'These are VERIFIED review findings, not a corpus case: there is no corpus dir for this id (create none). Fix each finding (skip one only if you prove it is not a bug, and say so in notes). Do NOT add new tests or test files. Verify with pytest, smoke and the corpus gate.'
function huntOf(items) {
  return { pdf_path: '(review finding, no corpus PDF)', failures: items.map(f => ({ title: f.summary, severity: 'major', symptom: f.failure_scenario, expected: 'fixed without regressing any corpus case', evidence: `${f.evidence}\nVERIFIER: ${f.verifier || ''}\nFIX HINT: ${f.fix_hint || ''}`, suspected_area: `${f.file}:${f.line || ''}` })) }
}
async function lensFix(id, items) {
  const res = await fixLoop({ id, theme: `review findings (${id}) on the hardening branch` }, huntOf(items), hintText)
  log(`${id}: review fixes → ${res.status}`)
  R2.fixes.push({ id, status: res.status, findings: items.map(f => f.id), integ: res.integ || null, feedback: res.feedback || null })
}
phase('Fix')
await parallel([
  async () => {
    const integ = await submitFix({ loop_id: 'R-clean-regressions', ...D.cr })
    R2.integrated = integ
    log(`R-clean-regressions: committed fix ${String(D.cr.commit).slice(0, 8)} → merged=${integ.merged} passes=${integ.case_passes}`)
    if (!(integ.merged && integ.case_passes)) R2.fixes.push({ id: 'R-clean-regressions', status: 'not_merged', integ })
  },
  ...D.pending.map(p => () => lensFix(`R-${p.lens}`, p.items)),
  async () => {
    phase('Verify')
    const v = await agent(`You are an ADVERSARIAL VERIFIER. Try hard to REFUTE each finding below from the performance review of the BookTr hardening branch; confirm only what you can reproduce yourself (time/profile it, or quote the exact lines). Re-rate severity honestly: "important" only if a real user of the Windows app on a modest PC would feel it (minutes of extra wait, memory blow-up).
${COMMON}
Branch diff: \`git -C ${S}/integ diff ${BASE}..HEAD -- src\`. READ-ONLY; scratch under ${S}/review/performance-verify/.
FINDINGS:
${JSON.stringify(D.perf, null, 1)}
Return one verdict per finding id with how you reproduced or refuted it and, for confirmed ones, a one-line fix hint.`, { label: 'verify:performance', phase: 'Verify', schema: VERDICT_SCHEMA })
    R2.perfVerdicts = v
    const imp = ((v && v.verdicts) || []).filter(x => x.confirmed && x.severity === 'important')
    log(`verify:performance: ${imp.length} important confirmed`)
    if (imp.length) await lensFix('R-performance', imp.map(x => ({ ...(D.perf.find(f => f.id === x.id) || {}), verifier: x.reason, fix_hint: x.fix_hint || '' })))
  },
])
phase('Final')
R2.finalSweep = await agent(sweepPrompt('final'), { label: 'final:sweep', phase: 'Final', schema: SWEEP_SCHEMA })
if (R2.finalSweep) log(`final sweep: tip ${String(R2.finalSweep.tip).slice(0, 8)}, ${R2.finalSweep.passing.length} pass, ${R2.finalSweep.failing.length} fail; pytest: ${R2.finalSweep.pytest}`)
return R2
