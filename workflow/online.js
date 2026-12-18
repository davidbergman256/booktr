export const meta = {
  name: 'booktr-online-pdf-breakers',
  description: 'Hunt real PDFs online (public test corpora) that break BookTr, verify each failure is fair, then fix them in a find→fix loop',
  phases: [
    { title: 'Hunt', detail: 'one agent per online source: download candidates, run offline, keep the worst breaker, write oracle' },
    { title: 'Verify', detail: 'skeptic checks that each claimed failure is a real defect, not an unfair oracle' },
    { title: 'Fix', detail: 'worktree-isolated fixers, one per confirmed failing PDF, up to 3 iterations' },
    { title: 'Integrate', detail: 'batched cherry-pick into claude/pdf-hardening + full tests + corpus gate' },
  ],
}

// args: {S, REPO, VPY, TPY, mode: 'probe'|'loop', items: [{id, slug, theme}], refix?: [{id, hunt, verdict}],
//        prefix: 'OA', maxLoops, lanes}
const A = args || {}
const { S, REPO, VPY, TPY } = A
if (!S || !REPO || !VPY || !TPY) throw new Error('pass args {S, REPO, VPY, TPY, mode, items}')
const MODE = A.mode || 'probe'
const MAX_LOOPS = A.maxLoops || 40
const LANES = A.lanes || 4
const PREFIX = A.prefix || 'OX'
const MAX_ITERS = 3
const TRAILER = 'Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>'

const COMMON = `
CONTEXT
- Product: BookTr, a Windows desktop app (BookTr.exe, embedded Python 3.12, bundled Typst) that translates English PDF books into Czech PDFs for a non-technical user (the owner's mother). Only the Windows app matters. The engine in src/booktr is what it ships.
- Quality bar: GitHub issue #2's "Expected behavior / regression checks" (read: gh api repos/davidbergman256/booktr/issues/2 --jq .body; only gh api works here, and only for that repo): no false success, OCR scans, intact illustrations, keep first page, preserve mixed scripts, Czech user-facing errors with diagnostics.
- Integration branch: claude/pdf-hardening, working tree ${S}/integ — NEVER modify ${S}/integ or ${REPO} unless you are the integrator.
- Offline harness (no real OpenAI; mock routes by prompt tag). First in every shell: export HARDEN_DIR=${S} BOOKTR_REPO=${REPO} BOOKTR_PY=${VPY} TOOLS_PY=${TPY}
    ${S}/harness/snap.sh NAME -> extracts the committed tip of claude/pdf-hardening to ${S}/snaps/NAME, prints "DIR SHA"
    ${S}/harness/run.sh SNAP_DIR PDF OUT_DIR [--mock normal|pseudo|empty|echo|http400|garbage] [--ocr-truth truth.json] [--timeout S]
       -> runs the real Engine and writes OUT_DIR/report.json (success, exception{type,code,detail,message,traceback_tail}, api_calls by tag, source/output per-page summaries with extracted text, book stats, extraction_report, output_pdf).
       Use --mock pseudo for digital (text-layer) PDFs: it appends "š" to every Latin word so prose counts as translated. Scans: OCR mock returns "Scanned paragraph number N recovered by OCR." unless --ocr-truth supplies per-page strings (round-robin) — for scans write a truth json with the real page text so the pipeline sees realistic OCR.
    ${S}/harness/regress.py SNAP_DIR [--gate|--all|--only ID,..] [--tag T] -> corpus regression gate.
- Tools: ${TPY} has pikepdf, pymupdf, pypdf, pdfplumber, pillow, reportlab, fonttools. ${VPY} is the app venv. 4 shared CPUs: keep runs lean (one harness run at a time, --timeout 600 max).
- Corpus case layout: ${S}/corpus/<ID>/ with the PDF, case.json {"pdf": "<file>", "harness_args": [...], "slow": false, "timeout": 300, "source_url": "...", "sha256": "..."}, and check.py (run as \`${TPY} check.py report.json\` from that dir; exit 0 = acceptable, nonzero = failure, print the reason). Marker files: BASELINE_PASS, FIXED. Downloaded PDFs are git-ignored (third-party files are never committed); case.json keeps their URL and sha256.
- Fix ledger: ${S}/reports/ledger.md. URLs already used by other hunters: ${S}/reports/online-seen.txt (one URL per line).
`

const HUNT_SCHEMA = {
  type: 'object',
  properties: {
    case_id: { type: 'string' },
    pdf_path: { type: 'string' },
    source_url: { type: 'string' },
    why_it_breaks: { type: 'string', description: 'what property of this real PDF trips the app' },
    candidates_tried: { type: 'array', items: { type: 'object', properties: { url: { type: 'string' }, outcome: { type: 'string' } }, required: ['url', 'outcome'] } },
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
          evidence: { type: 'string' },
          suspected_area: { type: 'string', description: 'file:function of the likely root cause' },
        },
        required: ['title', 'severity', 'symptom', 'expected', 'evidence', 'suspected_area'],
      },
    },
    follow_up_sources: {
      type: 'array',
      items: { type: 'object', properties: { slug: { type: 'string' }, theme: { type: 'string' } }, required: ['slug', 'theme'] },
    },
  },
  required: ['case_id', 'pdf_path', 'source_url', 'why_it_breaks', 'candidates_tried', 'app_reported_success', 'check_passes_now', 'failures', 'follow_up_sources'],
}

const VERDICT_SCHEMA = {
  type: 'object',
  properties: {
    verdicts: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          case_id: { type: 'string' },
          real_failure: { type: 'boolean', description: 'true only if the app genuinely misbehaves for an end user on this input' },
          oracle_fair: { type: 'boolean' },
          reason: { type: 'string' },
          check_py_fixed: { type: 'boolean', description: 'you corrected an unfair check.py' },
        },
        required: ['case_id', 'real_failure', 'oracle_fair', 'reason'],
      },
    },
  },
  required: ['verdicts'],
}

const FIX_SCHEMA = {
  type: 'object',
  properties: {
    status: { type: 'string', enum: ['committed', 'already_passing', 'wont_fix', 'failed'] },
    branch: { type: 'string' }, commit: { type: 'string' },
    files_changed: { type: 'array', items: { type: 'string' } },
    root_cause: { type: 'string' }, summary: { type: 'string' },
    check_py_changed: { type: 'boolean' }, check_py_change_reason: { type: 'string' },
    notes: { type: 'string' },
  },
  required: ['status', 'root_cause', 'summary', 'notes'],
}

const INTEG_SCHEMA = {
  type: 'object',
  properties: {
    results: { type: 'array', items: { type: 'object', properties: {
      loop_id: { type: 'string' }, commit: { type: 'string' }, merged: { type: 'boolean' }, new_commit: { type: 'string' },
      case_passes: { type: 'boolean' }, reason: { type: 'string' } }, required: ['loop_id', 'merged', 'case_passes', 'reason'] } },
    tip: { type: 'string' }, pytest: { type: 'string' }, gate_summary: { type: 'string' },
  },
  required: ['results', 'tip', 'pytest', 'gate_summary'],
}

function huntPrompt(item) {
  return `You are an ONLINE PDF HUNTER hardening BookTr. Your success metric is the app's FAILURE RATE: find a real PDF on the internet that breaks the CURRENT app as badly as possible — but only by genuine defects, judged fairly (a skeptic will audit your oracle, and an unfair check counts as a pass).
Your source / theme: "${item.slug}" — ${item.theme}
${COMMON}
DOWNLOADING
- This box's network allows https://raw.githubusercontent.com/<owner>/<repo>/<ref>/<path> (public GitHub files), https://registry.npmjs.org (npm tarballs) and PyPI via \`${TPY} -m pip download --no-deps --no-binary :all: <pkg>==<ver> -d DIR\` (sdists often contain test PDFs). Every other host is blocked; do not probe other hosts. GitHub's API and github.com pages are NOT reachable for other repos, so find file names from index files you can fetch raw (test manifests, test source files that reference fixture names, README links, files.json, sdist listings).
- Download with curl -fsSL into ${S}/corpus/${item.id}/downloads/. Skip files over 40 MB. Append every URL you test to ${S}/reports/online-seen.txt and skip URLs already listed there.
- Prefer files that resemble something a Windows user might really want translated (books, articles, papers, reports, manuals, letters, scanned pages, e-book exports) or that a real producer emits (Word, Print to PDF, scanners, phone apps, LaTeX, InDesign). Pure fuzz/structure junk counts only if a real-world tool could plausibly produce or a user plausibly receive it — and then the correct behaviour may be a clean Czech refusal, which is a PASS.

YOUR JOB (case id ${item.id}, workspace ${S}/corpus/${item.id}/; write nothing else except a snapshot via snap.sh; put harness outputs under ${S}/corpus/${item.id}/runs/)
1. \`${S}/harness/snap.sh ${item.id}-h\` and skim the relevant parts of src/booktr (engine/ingest.py, segment.py, typeset.py, publication.py, errors.py) so you can aim at weaknesses.
2. Find candidates in your source and run several (aim for 4–8, fewer if runs are slow) through the harness. Keep the one that breaks the app worst by a fair standard; copy it to the workspace root (keep its original file name if sane, else source.pdf).
3. Inspect report.json AND the output PDF (render pages to PNG and look at them with the Read tool when layout matters; compare with the source pages).
4. Write the ORACLE (case.json with source_url and sha256, check.py). check.py encodes what a correct Windows app should do for THIS input, judged as the end user: either (a) success with a complete, readable Czech PDF — every source body paragraph represented by translated text (pseudo mock: "š"-suffixed words; OCR mock/truth strings for scans), no lost first page, illustrations once and intact, no garbage pages, mixed scripts preserved; or (b) for genuinely unprocessable input, a clean refusal (BookTrError with a sensible code and Czech message; never an unhandled traceback, hang, MemoryError or false success). Be strict but fair: tolerate running headers/footers/page numbers being dropped, do not demand what the mock cannot produce, and use thresholds (e.g. >= 90% of source body words) rather than exact equality where extraction is fuzzy. Deterministic and fast.
5. Run check.py. If it passes, create BASELINE_PASS and report no failures. Otherwise list each distinct failure with concrete evidence and your best root-cause location.
6. Suggest up to 2 follow_up_sources: OTHER online sources or file families likely to break the app (slug + one sentence naming the repo/path or package and why).
Do not modify the repo or ${S}/integ.`
}

function verifyPrompt(hunts) {
  return `You are a SKEPTIC auditing claimed failures of BookTr on real PDFs downloaded from the internet. Hunters are rewarded for failures, so they may have written unfair oracles. For each case decide whether the app GENUINELY misbehaves for an end user (the owner's mother translating a document) and whether check.py is fair.
${COMMON}
Cases (hunter reports):
${JSON.stringify(hunts.map(h => ({ case_id: h.case_id, pdf: h.pdf_path, source_url: h.source_url, why_it_breaks: h.why_it_breaks, failures: h.failures })), null, 1)}
For each case: read ${S}/corpus/<case_id>/check.py and case.json, look at the latest report.json under runs/ (re-run the harness on a fresh snapshot if unsure: ${S}/harness/snap.sh verify-<case_id>), open the source and output PDFs and look at rendered pages. Default to real_failure=false when the evidence is weak. A clean Czech refusal of genuinely unusable input is NOT a failure. Dropped headers/footers/folios are not failures. If check.py is unfair but a real failure remains, correct check.py in place (keep it strict about the real defect) and set check_py_fixed. If there is no real failure, make check.py pass on the current app's correct behaviour (or leave it if already lenient) and create BASELINE_PASS. Return one verdict per case.`
}

function fixPrompt(item, hunt, iter, feedback) {
  return `You are a FIXER hardening BookTr for Windows. Loop ${item.id} (iteration ${iter}/${MAX_ITERS}). Real-world PDF from ${hunt.source_url || 'the internet'}: ${hunt.why_it_breaks || item.theme}
${COMMON}
FAILURES (verified) for corpus case ${S}/corpus/${item.id}/ (PDF: ${hunt.pdf_path}):
${JSON.stringify(hunt.failures, null, 1)}
Full hunter report and skeptic verdict, when present: ${S}/corpus/${item.id}/hunt.json and verdict.json — read them first.
${feedback ? `\nFEEDBACK FROM EARLIER ATTEMPTS / VERIFIER (address it):\n${feedback}\n` : ''}
You are in your own isolated git worktree (your cwd). Steps:
1. \`git checkout -B loop/${item.id}-i${iter} claude/pdf-hardening\`. Read ${S}/reports/ledger.md for what others changed.
2. Reproduce: \`${S}/harness/run.sh "$PWD" <pdf> ${S}/corpus/${item.id}/fix-i${iter} <harness_args from case.json>\` then \`cd ${S}/corpus/${item.id} && ${TPY} check.py ${S}/corpus/${item.id}/fix-i${iter}/report.json\`. If it ALREADY PASSES on the latest tip, return "already_passing" without changes.
3. Fix the ROOT CAUSE generally — never special-case this file (no name/hash/size checks). Small, localized diff (other fixers edit the same engine concurrently). Rules: change only src/booktr/**; do NOT add new test files or new test functions (the owner asked for no new tests; the corpus case is the regression check) — you may adjust existing tests only when behaviour intentionally changes; no new dependencies (build hash-locked in build/windows-x64.lock); Windows-safe code (pathlib, encoding="utf-8", no POSIX-only APIs, no shelling out); user-facing messages in Czech via errors.py / strings_cs.py; never log API keys or book content; keep resume/checkpoint fingerprints coherent (bump extraction versions only if outputs change semantics, and say so).
4. Verify: \`PYTHONPATH="$PWD/src" ${VPY} -m pytest -q\` fully passes (from your worktree root; tests/test_narration_ingest.py::test_resumed_body_scan_checkpoint_still_requires_first_page_transcription is a known timing flake under load — rerun it alone if only it fails), \`PYTHONPATH="$PWD/src" ${VPY} tests/smoke_e2e.py\` passes, the case's check.py passes against your worktree, and \`python3 ${S}/harness/regress.py "$PWD" --gate --tag fix-${item.id}\` has no new failures.
5. If check.py is genuinely unfair you may correct it (set check_py_changed, justify). Never weaken it just to pass.
6. Commit on your branch, message ending with the line "${TRAILER}". Do not push. Return the full SHA and branch.
If the input is unfixable within scope, make sure the app refuses cleanly in Czech (commit that) and return "wont_fix" with reasons.`
}

function integratePrompt(batch) {
  return `You are the INTEGRATOR hardening BookTr (Windows app). You alone may modify ${S}/integ (worktree of claude/pdf-hardening).
${COMMON}
Commits to integrate:
${JSON.stringify(batch.map(b => ({ loop_id: b.loop_id, commit: b.commit, branch: b.branch, root_cause: b.root_cause, summary: b.summary, files: b.files_changed })), null, 1)}
Procedure (in ${S}/integ):
0. Take the shared lock: \`until mkdir ${S}/integ.lock 2>/dev/null; do sleep 20; done\` (if \`find ${S}/integ.lock -maxdepth 0 -mmin +90\` prints it, it is stale: remove and take it). Release with \`rm -rf ${S}/integ.lock\` as your very last step, on success AND failure.
1. \`git -C ${S}/integ status\` must be clean (after a dead integrator: \`git cherry-pick --abort\`; \`git reset --hard $(cat ${S}/integ-validated-tip)\`).
2. Cherry-pick each commit in order; resolve conflicts by understanding both intents (ledger). Same root cause twice: keep the better one. Unsalvageable: abort, merged=false with reason.
3. Validate: \`cd ${S}/integ && PYTHONPATH=${S}/integ/src ${VPY} -m pytest -q\` (the narration resume test above is a known load flake: rerun alone), \`PYTHONPATH=${S}/integ/src ${VPY} tests/smoke_e2e.py\`, each batch case \`python3 ${S}/harness/regress.py ${S}/integ --only <loop_id> --tag integ\`, and \`python3 ${S}/harness/regress.py ${S}/integ --gate --tag integ\`.
4. On failure bisect within the batch so the tip always passes pytest, smoke and the gate; dropped commits get merged=false with a precise reason.
5. For merged commits whose case passes: \`touch ${S}/corpus/<loop_id>/FIXED\` and append to ${S}/reports/ledger.md (loop id, new sha, root cause, files, behaviour change).
6. \`git -C ${S}/integ rev-parse HEAD > ${S}/integ-validated-tip\` once the tip passes (a background job pushes it). Do not push. Release the lock. Return per-commit results, tip, pytest summary, gate summary.`
}

const pending = []
let integrating = false
function submitFix(fix) { return new Promise(resolve => { pending.push({ fix, resolve }); kick() }) }
async function kick() {
  if (integrating || !pending.length) return
  integrating = true
  const batch = pending.splice(0, 6)
  try {
    const r = await agent(integratePrompt(batch.map(b => b.fix)), { label: `integrate:${batch.map(b => b.fix.loop_id).join(',')}`, phase: 'Integrate', schema: INTEG_SCHEMA })
    for (const b of batch) {
      const res = r && r.results ? r.results.find(x => x.loop_id === b.fix.loop_id) : null
      b.resolve(res || { loop_id: b.fix.loop_id, merged: false, case_passes: false, reason: 'integrator returned no result for this commit' })
    }
    if (r) log(`integrated [${batch.map(b => b.fix.loop_id).join(', ')}] → tip ${String(r.tip).slice(0, 8)}; ${r.gate_summary}`)
  } catch (e) {
    for (const b of batch) b.resolve({ loop_id: b.fix.loop_id, merged: false, case_passes: false, reason: 'integrator error: ' + String(e) })
  } finally { integrating = false; kick() }
}

const inflight = new Map()
const areaKey = hunt => ((hunt.failures[0] && hunt.failures[0].suspected_area) || '').replace(/\s+/g, '').toLowerCase()

async function fixLoop(item, hunt, startFeedback) {
  let feedback = startFeedback || null
  for (let iter = 1; iter <= MAX_ITERS; iter++) {
    const key = areaKey(hunt)
    if (key && inflight.has(key)) { log(`${item.id}: waiting for in-flight fix on ${key}`); await inflight.get(key).catch(() => null) }
    let release
    const p = new Promise(r => { release = r })
    if (key) inflight.set(key, p)
    try {
      const fix = await agent(fixPrompt(item, hunt, iter, feedback), { label: `fix:${item.id}#${iter}`, phase: 'Fix', schema: FIX_SCHEMA, isolation: 'worktree' })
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

const queue = (A.items || []).map(x => ({ ...x }))
const seenSlugs = new Set((A.seenSlugs || []).concat(queue.map(q => q.slug)))
let started = 0, followCount = A.followStart || 0
const outcomes = []

function enqueueFollowUps(hunt) {
  for (const f of (hunt.follow_up_sources || [])) {
    const slug = String(f.slug || '').toLowerCase().replace(/[^a-z0-9-]+/g, '-').slice(0, 40)
    if (!slug || seenSlugs.has(slug) || started + queue.length >= MAX_LOOPS) continue
    seenSlugs.add(slug)
    followCount++
    queue.push({ id: PREFIX + String(followCount).padStart(2, '0') + '-' + slug, slug, theme: f.theme })
  }
}

async function hunt(item) {
  return agent(huntPrompt(item), { label: `hunt:${item.id}`, phase: 'Hunt', schema: HUNT_SCHEMA })
}

async function verifyOne(h) {
  const v = await agent(verifyPrompt([h]), { label: `verify:${h.case_id}`, phase: 'Verify', schema: VERDICT_SCHEMA })
  return v && v.verdicts ? v.verdicts.find(x => x.case_id === h.case_id) || v.verdicts[0] : null
}

if (MODE === 'probe') {
  // Measure: hunt every item, then a skeptic audits each claimed failure (pipelined, no barrier).
  phase('Hunt')
  log(`probe: ${queue.length} online sources`)
  const results = await pipeline(queue,
    item => hunt(item),
    async (h, item) => {
      if (!h) return { id: item.id, status: 'hunter_failed' }
      if (!h.failures.length || h.check_passes_now) return { id: item.id, status: 'pass', hunt: h }
      const verdict = await verifyOne(h)
      const real = !!(verdict && verdict.real_failure)
      log(`${item.id}: ${real ? 'CONFIRMED failure' : 'claimed failure rejected'} — ${verdict ? verdict.reason.slice(0, 200) : 'no verdict'}`)
      return { id: item.id, status: real ? 'fail' : 'pass_after_verify', hunt: h, verdict }
    })
  return { results }
}

// ---- loop mode: fix confirmed failures and keep hunting online until the cap ----
async function pdfLoop(item) {
  const h = await hunt(item)
  if (!h) return { id: item.id, status: 'hunter_failed' }
  enqueueFollowUps(h)
  if (!h.failures.length || h.check_passes_now) { log(`${item.id}: app handled it`); return { id: item.id, status: 'baseline_pass', hunt: h } }
  const verdict = await verifyOne(h)
  if (!verdict || !verdict.real_failure) { log(`${item.id}: claimed failure rejected by skeptic`); return { id: item.id, status: 'rejected', hunt: h, verdict } }
  log(`${item.id}: CONFIRMED — ${h.failures.map(f => f.severity + ':' + f.title).join(' | ').slice(0, 300)}`)
  const res = await fixLoop(item, h, `Skeptic verdict: ${verdict.reason}`)
  log(`${item.id}: loop closed → ${res.status}`)
  return { id: item.id, hunt: h, verdict, ...res }
}
async function lane() {
  while (queue.length && started < MAX_LOOPS) {
    const item = queue.shift()
    started++
    outcomes.push(await pdfLoop(item).catch(e => ({ id: item.id, status: 'error', error: String(e) })))
  }
}
const resumed = parallel((A.refix || []).map(r => async () => {
  const res = await fixLoop({ id: r.id, theme: r.hunt.why_it_breaks }, r.hunt, r.verdict ? `Skeptic verdict: ${r.verdict.reason}` : null)
  log(`${r.id}: loop closed → ${res.status}`)
  outcomes.push({ id: r.id, hunt: r.hunt, ...res })
}))
phase('Hunt')
log(`loop: ${queue.length} queued sources, ${(A.refix || []).length} confirmed failures to fix, cap ${MAX_LOOPS}`)
await parallel(Array.from({ length: LANES }, () => lane))
await resumed
return { outcomes, unrun: queue }
