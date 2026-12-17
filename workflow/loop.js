export const meta = {
  name: 'booktr-pdf-hardening-loop',
  description: 'Continuous loop: hunters craft niche PDFs that break BookTr (Windows app), fixers repair them in worktrees, a batching integrator merges and regression-gates',
  phases: [
    { title: 'Hunt', detail: 'one agent per niche PDF: craft, run offline, write oracle, report failures' },
    { title: 'Fix', detail: 'worktree-isolated fixers, one per failing PDF loop, up to 3 iterations' },
    { title: 'Integrate', detail: 'batched cherry-pick into claude/pdf-hardening + full tests + corpus gate' },
    { title: 'Sweep', detail: 'final full-corpus regression run and re-fix of regressions' },
    { title: 'Review', detail: 'read-only review of the whole hardening diff' },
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
4. Add a regression test under tests/ whose fixture is generated IN THE TEST using only project dependencies (Pillow, pypdfium2, pdfplumber, typst, or hand-written PDF bytes) — never reportlab/pikepdf/pymupdf in tests.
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

async function pdfLoop(item) {
  const hunt = await agent(huntPrompt(item), { label: `hunt:${item.id}`, phase: 'Hunt', schema: HUNT_SCHEMA })
  if (!hunt) return { id: item.id, status: 'hunter_failed' }
  for (const f of (hunt.follow_up_niches || [])) {
    const slug = String(f.slug || '').toLowerCase().replace(/[^a-z0-9-]+/g, '-').slice(0, 40)
    if (!slug || seenSlugs.has(slug) || started + queue.length >= MAX_LOOPS) continue
    seenSlugs.add(slug)
    followCount++
    queue.push({ id: FPREFIX + String(followCount).padStart(2, '0') + '-' + slug, slug, theme: f.theme, from: item.id })
  }
  if (!hunt.failures.length || hunt.check_passes_now) {
    log(`${item.id}: app handled it (baseline pass)`)
    return { id: item.id, status: 'baseline_pass', hunt }
  }
  log(`${item.id}: ${hunt.failures.length} failure(s) — ${hunt.failures.map(f => f.severity + ':' + f.title).join(' | ').slice(0, 300)}`)
  const res = await fixLoop(item, hunt)
  log(`${item.id}: loop closed → ${res.status}`)
  return { id: item.id, theme: item.theme, hunt, ...res }
}

async function lane() {
  while (queue.length && started < MAX_LOOPS) {
    const item = queue.shift()
    started++
    const r = await pdfLoop(item).catch(e => ({ id: item.id, status: 'error', error: String(e) }))
    outcomes.push(r)
  }
}

// Resume: re-run fix loops for cases that were hunted earlier but still fail.
// refix entries may carry: hunt (the hunter's full report) and/or commit (+branch, root_cause, summary,
// files_changed) of a fixer commit that was never integrated; that commit goes to the integrator first.
const resumed = A.refix && A.refix.length ? parallel(A.refix.map(r => async () => {
  const hunt = r.hunt || { pdf_path: `${S}/corpus/${r.id}`, failures: [{ title: 'case still failing at handoff', severity: 'major', symptom: r.reason, expected: 'check.py passes', evidence: r.reason, suspected_area: r.area || '' }] }
  let fb = `Resumed after an interrupted run. ${r.reason || ''}`
  if (r.commit) {
    const integ = await submitFix({ loop_id: r.id, commit: r.commit, branch: r.branch, root_cause: r.root_cause, summary: r.summary, files_changed: r.files_changed })
    if (integ.merged && integ.case_passes) { log(`${r.id}: pending commit integrated`); outcomes.push({ id: r.id, hunt, status: 'fixed', iter: 1, integ }); return }
    fb = `Integrator verdict for earlier fixer commit ${r.commit} (branch ${r.branch}): merged=${integ.merged} case_passes=${integ.case_passes}. ${integ.reason}`
  }
  const res = await fixLoop({ id: r.id, theme: r.theme || r.id }, hunt, fb)
  log(`${r.id}: resumed loop closed → ${res.status}`)
  outcomes.push({ id: r.id, hunt, ...res })
})) : Promise.resolve()
phase('Hunt')
if (A.finalOnly) log('finalOnly: skipping hunt/fix, straight to Sweep and Review')
log(`${queue.length} seed niches, ${LANES} concurrent PDF loops, up to ${MAX_LOOPS} loops incl. hunter follow-ups`)
await parallel(Array.from({ length: LANES }, () => lane))
await resumed
if (queue.length) log(`cap reached: ${queue.length} proposed niches not run: ${queue.map(q => q.slug).join(', ')}`)
if (A.final === false) return { outcomes, unrun: queue.map(q => q.slug) }

// ---- final sweep: whole corpus against final tip, re-fix regressions once ----
phase('Sweep')
const SWEEP_SCHEMA = {
  type: 'object',
  properties: {
    tip: { type: 'string' },
    failing: { type: 'array', items: { type: 'object', properties: { id: { type: 'string' }, reason: { type: 'string' } }, required: ['id', 'reason'] } },
    passing: { type: 'array', items: { type: 'string' } },
  },
  required: ['tip', 'failing', 'passing'],
}
const sweep = await agent(`Run the full corpus regression against the integrated tip and report.
${COMMON}
Run \`python3 ${S}/harness/regress.py ${S}/integ --all --tag sweep --jobs 6\` (it may take a while; slow cases included). Return the tip SHA (git -C ${S}/integ rev-parse HEAD), the failing case ids with their check.py reasons, and passing ids. Do not modify anything.`,
  { label: 'sweep:all', phase: 'Sweep', schema: SWEEP_SCHEMA })
const refix = []
if (sweep && sweep.failing.length) {
  log(`sweep: ${sweep.failing.length} case(s) failing at tip ${String(sweep.tip).slice(0, 8)}: ${sweep.failing.map(f => f.id).join(', ')}`)
  const byId = new Map(outcomes.filter(o => o && o.hunt).map(o => [o.id, o]))
  const r = await parallel(sweep.failing.map(f => async () => {
    const o = byId.get(f.id)
    const hunt = o ? o.hunt : { pdf_path: `${S}/corpus/${f.id}`, failures: [{ title: 'fails final sweep', severity: 'major', symptom: f.reason, expected: 'check.py passes', evidence: f.reason, suspected_area: '' }] }
    const item = { id: f.id, theme: (o && o.theme) || f.id }
    const res = await fixLoop(item, hunt, `FINAL SWEEP: this case fails at tip ${sweep.tip}: ${f.reason}. If it previously passed this is a REGRESSION caused by a later merged fix — find which (git log / ledger) and fix without undoing that fix's purpose.`)
    return { id: f.id, ...res }
  }))
  refix.push(...r.filter(Boolean))
}

// ---- review of the whole diff ----
phase('Review')
const REVIEW_SCHEMA = {
  type: 'object',
  properties: {
    findings: { type: 'array', items: { type: 'object', properties: {
      file: { type: 'string' }, line: { type: 'integer' }, severity: { type: 'string', enum: ['important', 'nit'] },
      summary: { type: 'string' }, failure_scenario: { type: 'string' } }, required: ['file', 'summary', 'failure_scenario', 'severity'] } },
    overview: { type: 'string' },
  },
  required: ['findings', 'overview'],
}
const review = await agent(`Review the complete hardening diff for correctness bugs with a Windows-app lens. Read-only.
${COMMON}
Diff: \`git -C ${S}/integ diff a8f4595..HEAD -- src tests\` and \`git -C ${S}/integ log --oneline a8f4595..HEAD\`. Look for: regressions on normal clean PDFs, over-eager OCR (cost to the user), false refusals, broken resume/checkpoint fingerprints, Windows-specific breakage (paths, encodings, file locks, POSIX-only APIs), user-facing strings not in Czech, logging of book content or keys, special-casing of fixtures, and fixes that conflict with each other. Only report issues you have verified in the code. Give an overview of what the branch changes.`,
  { label: 'review:diff', phase: 'Review', schema: REVIEW_SCHEMA })

return { outcomes, sweep, refix, review, unrun: queue.map(q => q.slug) }
