export const meta = {
  name: 'night-batch',
  description: 'Night council batch: spec Hat, Glove, review Hat with up to 2 fix rounds, queued Merge, per feature',
  whenToUse: 'Launched by the night-council Head, ckore-night-council CORE section 6; args: repo, base, gate, gotchas, mergeAllowed, features',
  phases: [
    { title: 'Spec', detail: 'Opus Hat writes the spec on night/<id>', model: 'opus' },
    { title: 'Build', detail: 'Sonnet Glove implements with ckore-tdd and opens the PR', model: 'sonnet' },
    { title: 'Review', detail: 'Opus Spec Hat and Sonnet Standards agent; fresh fix Gloves, max 2 rounds; only the flagging reviewer re-runs', model: 'opus' },
    { title: 'Merge', detail: 'Sonnet Merge agents, one at a time', model: 'sonnet' },
  ],
}

// CORE §6 steps 3-5 for a batch of features. Intermediate results stay in this script; the Head
// gets one short record per feature: {id, pr, branch, status, line, followups, questions}.
// status: merged | blocked | owner-call | failed (failed = an agent returned null; re-queue from branch).

const A = args || {}
const REPO = A.repo
const BASE = A.base
const GATE = A.gate
const MERGE_FLAGS = A.mergeFlags || '--squash'
const MAX_FIX = 2
// Files that change what later agents are told or allowed to do: only the owner merges a PR that touches one.
const INSTRUCTION_FILES = '(^|/)(CLAUDE|AGENTS)[.]md$|(^|/)[.]claude/|^skills/|(^|/)SKILL[.]md$'
const AFTER = A.afterMerge || ''
// Optional path gates (nightwatch passes both). ownerPaths: globs only the owner merges (its T3 list), and a
// spec that names one is never built. strictPaths: a file outside the spec's allowedPaths is a blocking finding.
const STRICT = A.strictPaths === true
const REVIEW_RULES = String(A.reviewRules || '').trim()
let halted = '' // set when an after-merge check fails or the base itself is red: no more merges here, and stopMerging tells the Head

const one = (s, n = 200) => String(s == null ? '' : s).replace(/\s+/g, ' ').trim().slice(0, n)

const cleanPath = p => String(p).trim().replace(/\\/g, '/').replace(/^\.?\/+/, '').replace(/\/+$/, '')

// Glob -> a regex that means the same to JS and to `grep -E`: ** * ? and {a,b}; [ ] ( ) are literal, since Next.js
// folders use them. A folder covers what is under it; so does an owner-only wildcard, but an allowed one (src/*) doesn't. A dot becomes [.], so a pattern for .env files is not read
// as one of those files by the night guard. owner: also, a glob without a slash matches in every folder.
function globToEre(glob, owner) {
  const g = cleanPath(glob)
  if (!g || /['\n!]/.test(g)) throw new Error(`night-batch: unusable path glob "${glob}"`)
  let depth = 0
  const body = g.replace(/\*\*\/|\*\*|[\s\S]/g, (t) => {
    if (t === '**/') return '(.*/)?'
    if (t === '**') return '.*'
    if (t === '*') return '[^/]*'
    if (t === '?') return '[^/]'
    if (t === '{') { depth++; return '(' }
    if (t === '}') { depth--; return ')' }
    if (t === ',' && depth > 0) return '|'
    if (t === '.') return '[.]'
    return /[[\]()+^$|]/.test(t) ? `\\${t}` : t
  })
  if (depth !== 0) throw new Error(`night-batch: unbalanced braces in path glob "${glob}"`)
  const under = owner || !/[*?]/.test(g.split('/').pop())
  return `${owner && !g.includes('/') ? '(.*/)?' : ''}${body}${under ? '(/.*)?' : ''}`
}
const toEre = (globs, owner) => `^(${globs.map(g => globToEre(g, owner)).join('|')})$`
// An empty list is a missing config, not permission to merge everything.
if (A.ownerPaths !== undefined && !(Array.isArray(A.ownerPaths) && A.ownerPaths.length)) throw new Error('night-batch: args.ownerPaths must be a non-empty array of globs')
const OWNER_ERE = A.ownerPaths ? toEre(A.ownerPaths, true) : ''
const GUARDED = STRICT || Boolean(OWNER_ERE)
const ownerHits = files => (OWNER_ERE ? files.filter(p => new RegExp(OWNER_ERE).test(p)) : [])
const outsideSpec = (files, ere) => (STRICT ? files.filter(p => !new RegExp(ere).test(p)) : [])

// Every brief carries CORE §6 "Every ... brief includes", the Head's gotchas and the L18 line.
const RULES = [
  `Repo: ${REPO}. Base branch: ${BASE}. Gate: \`${GATE}\`.`,
  'Use absolute paths in every command; never cd first.',
  'Issue independent reads, greps and git commands together in one message.',
  'Read files by line range after grepping; never a whole file over 400 lines.',
  'Commit WIP after each step, so a stop at the usage limit loses nothing.',
  'Wait for a long run in steps of at most 4 minutes (timeout <= 270000), repeating until it is done.',
  `Worktree: work in your own git worktree of ${REPO}. If your current directory is not one, create it with \`git -C "${REPO}" worktree add "<abs path under ${REPO}/.claude/worktrees>" <branch>\`. When you finish, run \`git checkout --detach\` in it so the branch is free for the next agent.`,
  'Your final message is data for a script, not for a person: no preamble.',
  'Area gotchas from the Head:',
  (A.gotchas || '(none)').trim(),
  "Don't re-read CLAUDE.md.",
].join('\n')

const brief = (task) => `${task}\n\n${RULES}`

const SPEC = {
  type: 'object',
  properties: {
    branch: { type: 'string' },
    spec: { type: 'string', description: 'the spec, <=40 lines' },
    allowedPaths: { type: 'array', items: { type: 'string' }, description: 'every path the Glove may touch, tests included; repo-relative, globs allowed' },
    stop: { type: 'string', enum: ['none', 'owner-only', 'product-decision', 'unclear', 'duplicate', 'cannot-verify'], description: 'none = build it' },
    stopReason: { type: 'string', description: 'one line; empty when stop is none' },
    openQuestions: { type: 'array', items: { type: 'string' }, description: 'questions for the owner, one line each; the most important first' },
  },
  required: ['branch', 'spec', 'allowedPaths', 'stop', 'openQuestions'],
}
const BUILD = {
  type: 'object',
  properties: {
    pr: { type: 'number' },
    summary: { type: 'string', description: '<=15 lines' },
    redRun: { type: 'string', description: 'test name and failure line seen before the first source edit; "none: <reason>" for docs or text only' },
    openQuestions: { type: 'array', items: { type: 'string' }, description: 'questions for the owner that came up while building, one line each' },
  },
  required: ['pr', 'summary', 'redRun'],
}
// With path gates on, both reviewers also return the PR's file list, and the script does the matching.
const withFiles = schema => (GUARDED ? {
  ...schema,
  properties: { ...schema.properties, files: { type: 'array', items: { type: 'string' }, description: 'every path the file-list command printed, unedited' } },
  required: [...schema.required, 'files'],
} : schema)
const REVIEW = {
  type: 'object',
  properties: {
    clean: { type: 'boolean', description: 'true only with no blocking finding and fakeGreen pass or exempt' },
    findings: { type: 'array', items: { type: 'string' }, description: 'blocking findings, one line each' },
    fakeGreen: { type: 'string', enum: ['pass', 'fail', 'exempt'] },
  },
  required: ['clean', 'findings', 'fakeGreen'],
}
const STANDARDS = {
  type: 'object',
  properties: { clean: { type: 'boolean' }, findings: { type: 'array', items: { type: 'string' } } },
  required: ['clean', 'findings'],
}
const FIX = { type: 'object', properties: { summary: { type: 'string' } }, required: ['summary'] }
const MERGE = {
  type: 'object',
  properties: {
    merged: { type: 'boolean' },
    healthy: { type: 'boolean', description: 'false only if the after-merge check failed' },
    baseRed: { type: 'boolean', description: 'true only if the gate failed on the branch and again on the base alone' },
    instructionFiles: { type: 'boolean', description: 'true only if the file-list check printed a path; then nothing was merged' },
    ownerPath: { type: 'boolean', description: 'true only if the chain printed NIGHT-OWNER-PATH; then nothing was merged' },
    line: { type: 'string', description: 'one line: start and end time (date -Iseconds), merge sha or why not' },
  },
  required: ['merged', 'healthy', 'line'],
}

function record(f, st, status, line, followups) {
  return {
    id: one(f.id, 60),
    pr: st.pr || null,
    branch: st.branch || `night/${f.id}`,
    status,
    line: one(line),
    followups: (followups || []).slice(0, 3).map(x => one(x, 160)),
    questions: (st.questions || []).slice(0, 2).map(x => one(x, 160)),
  }
}

// Stage results carry {f, st, done}; once done is set, later stages pass it through.
const failed = (f, st, stage) => ({ done: record(f, st, 'failed', `failed at ${stage}: agent returned nothing; re-queue from ${st.branch || 'base'}`) })

async function spec(f) {
  const st = {}
  const r = await agent(brief([
    `You are a night-council Hat. Write the spec (<=40 lines) for feature ${f.id}: ${f.title}.`,
    `Brief from the council:\n${f.brief}`,
    `Create branch night/${f.id} from ${BASE}, commit the spec as docs/night/specs/${f.id}.md, push it. If the branch already exists (a re-queued feature), continue on it and keep its commits.`,
    'The spec has: goal, the paths the Glove may touch, the tests to write first, how to verify, a risk line, and any open questions.',
    STRICT ? 'allowedPaths is enforced: a changed file outside it blocks the PR. List every source and test file, and keep it narrow. Paths start at the repo root: `src/*` is one folder, `src/**` or a plain folder is everything under it, and `*.test.ts` without a folder matches only at the root.' : '',
    OWNER_ERE ? `Owner-only paths, never built at night: ${A.ownerPaths.join(', ')}. If the feature needs one, write the spec for the owner and return stop "owner-only".` : '',
    f.ownerCall
      ? 'This is an owner-call the Head wants prepared: an undecided product question is no reason to stop, so spec the recommended option and list the question.'
      : 'If it needs a product decision, is too unclear to spec even on a conservative reading, already exists, or cannot be verified at night, return that as stop with a one-line stopReason: nothing gets built. Otherwise stop is "none".',
    'A question that does not stop the work goes in openQuestions: take the conservative reading and say which one you took.',
    'Return {branch, spec, allowedPaths, stop, stopReason, openQuestions} with the full spec text.',
  ].filter(Boolean).join('\n')), { label: `Hat-spec ${f.id}`, phase: 'Spec', model: 'opus', agentType: 'night-hat', isolation: 'worktree', schema: SPEC })
  if (!r) return { f, st, ...failed(f, st, 'spec') }
  st.branch = r.branch
  st.spec = r.spec
  st.questions = r.openQuestions || []
  if (r.stop && r.stop !== 'none') {
    const status = r.stop === 'duplicate' ? 'blocked' : 'owner-call'
    return { f, st, done: record(f, st, status, `not built (${r.stop}): ${r.stopReason || 'no reason given'}`) }
  }
  const paths = r.allowedPaths || []
  // A bare folder (src/auth) means what is under it, so it is tried as a parent too.
  const hits = paths.filter(p => {
    const clean = cleanPath(p)
    return ownerHits([clean, `${clean}/x`]).length
  })
  if (hits.length) return { f, st, done: record(f, st, 'owner-call', `not built: the spec needs an owner-only path: ${hits[0]}`) }
  if (STRICT) {
    st.allowed = paths
    try {
      if (!paths.length) throw new Error('the spec lists no allowedPaths')
      st.allowedEre = toEre([`docs/night/specs/${f.id}.md`, ...paths], false)
    } catch (e) {
      return { f, st, done: record(f, st, 'failed', `failed at spec: ${e.message}; re-queue from ${st.branch}`) }
    }
  }
  return { f, st }
}

const pathRule = st => [
  STRICT ? `Change only files under these paths (enforced): ${st.allowed.join(', ')}. If the work needs another file, leave it out and say so.` : '',
  OWNER_ERE ? `Never change these owner-only paths: ${A.ownerPaths.join(', ')}.` : '',
].filter(Boolean).join('\n')

async function build(s) {
  if (s.done) return s
  const { f, st } = s
  const r = await agent(brief([
    `You are a night-council Glove. Implement this spec on branch ${st.branch} with the ckore-tdd skill (failing test first).`,
    `Spec:\n${st.spec}`,
    `Push, then open a PR against ${BASE} (if one is already open for the branch, use it). The first body line must be \`Merge danger: <door> / <local|shared: readers> / <skim|read it all>\`.`,
    pathRule(st),
    f.ownerCall ? 'This is an owner-call: open the PR with the label `owner-call`; it will not be merged tonight.' : '',
    'Before you edit any source file, write the test, run it and see it fail for the right reason; keep that test name and failure line as redRun (L38).',
    'If the spec leaves something open, take the conservative reading, and put the question in openQuestions and in the PR body.',
    'Return {pr, summary, redRun, openQuestions}; summary <=15 lines: what changed, tests added, gate result.',
  ].filter(Boolean).join('\n')), { label: `Glove ${f.id}`, phase: 'Build', model: 'sonnet', agentType: 'night-glove', isolation: 'worktree', schema: BUILD })
  if (!r) return { f, st, ...failed(f, st, 'build') }
  st.questions = st.questions.concat(r.openQuestions || [])
  // Without a PR number the reviewers would run on "PR #0" and Standards can pass it (night 11-28).
  if (!(Number(r.pr) > 0)) return { f, st, done: record(f, st, 'blocked', `no PR opened: ${String(r.summary || '').split('\n').slice(0, 3).join(' | ')}`) }
  st.pr = r.pr
  st.summary = r.summary
  st.redRun = r.redRun
  return { f, st }
}

const filesRule = st => (GUARDED
  ? `Also return files: every path printed by \`git -C "${REPO}" fetch origin && git -C "${REPO}" -c core.quotepath=off diff --no-renames --name-only origin/${BASE}...origin/${st.branch}\`, unedited.`
  : '')

function reviewPrompt(f, st, round) {
  return brief([
    `You are a night-council Hat. Review PR #${st.pr} (branch ${st.branch}, base ${BASE})${round ? `, re-review after fix round ${round}` : ''}. Read the diff with \`gh pr diff ${st.pr}\`.`,
    `Spec:\n${st.spec}`,
    'Do the Spec pass of the ckore-review skill yourself (does the PR do what the spec asked, and nothing more). Do not spawn any reviewer: a separate Standards agent runs alongside you.',
    `The first Glove's own report, as claims to check, not evidence:\n- summary: ${st.summary || '(none)'}\n- failing run seen before the first source edit: ${st.redRun || '(none)'}`,
    'If the failing run is missing, or says "none" on a change with testable behaviour, or names a test that is not in the diff, that is a finding.',
    REVIEW_RULES ? `Extra review rules from the Head: ${REVIEW_RULES}` : '',
    filesRule(st),
    `Fake-green check: for a fix or behaviour change, run the new tests against ${BASE} in a scratch worktree; at least one must fail there, else fakeGreen is fail. Tests that only pin existing behaviour: exempt.`,
    `Scratch worktree: \`git -C "${REPO}" worktree add --detach "<abs path under ${REPO}/.claude/worktrees>" origin/${BASE}\`, copy the new test files into it, run them, then \`git worktree remove\` it. Night guards deny discarding edits, so never \`git checkout -- <path>\`, \`git restore\`, \`git reset --hard\` or \`git clean\`, and never a database or deploy CLI.`,
    `Do not merge. Return {clean, findings, fakeGreen${GUARDED ? ', files' : ''}}; findings are blocking ones only, one line each.`,
  ].filter(Boolean).join('\n'))
}

// Workflow agents have no Agent tool (dry run 11-19), so the Standards reviewer is its own agent.
function standardsPrompt(f, st) {
  return brief([
    `You are the Standards reviewer of the ckore-review skill for PR #${st.pr} (branch ${st.branch}, base ${BASE}). Read the diff with \`gh pr diff ${st.pr}\`.`,
    "Check it against the repo rules, smells, security and data safety, following the ckore-review skill's Standards checklist.",
    'Exception to the line below: read the area CLAUDE.md files on paths the diff touches, and the root one only if it is not already in your context.',
    filesRule(st),
    `Return {clean, findings${GUARDED ? ', files' : ''}}; findings are blocking ones only, one line each.`,
  ].filter(Boolean).join('\n'))
}

async function review(s) {
  if (s.done) return s
  const { f, st } = s
  let r = null
  let h = null
  let sd = null
  for (let round = 0; ; round++) {
    // After a fix round only the reviewer that flagged runs again; a clean verdict is kept (L34).
    const hClean = h && h.clean && h.fakeGreen !== 'fail'
    // A path finding comes from the script, so Standards runs again to bring the new file list.
    const sdClean = sd && sd.clean && !(r && r.outside.length)
    ;[h, sd] = await parallel([
      () => (hClean ? h : agent(reviewPrompt(f, st, round), {
        label: `Hat-review ${f.id}`, phase: 'Review', model: 'opus', agentType: 'night-hat', isolation: 'worktree', schema: withFiles(REVIEW),
      })),
      () => (sdClean ? sd : agent(standardsPrompt(f, st), {
        label: `Hat-standards ${f.id}`, phase: 'Review', model: 'sonnet', agentType: 'night-hat', isolation: 'worktree', schema: withFiles(STANDARDS),
      })),
    ])
    if (!h || !sd) return { f, st, ...failed(f, st, `review round ${round}`) }
    // Only lists from this round count: a kept verdict describes the diff before the fix.
    st.files = [...new Set([hClean ? null : h, sdClean ? null : sd].flatMap(x => (x && x.files) || []))]
    if (GUARDED && !st.files.length) return { f, st, done: record(f, st, 'failed', `failed at review round ${round}: no file list for PR #${st.pr}; re-queue from ${st.branch}`) }
    const outside = outsideSpec(st.files, st.allowedEre)
    const scope = outside.length ? [`outside the spec's paths, take it out of the PR: ${outside.slice(0, 10).join(', ')}${outside.length > 10 ? ` and ${outside.length - 10} more` : ''}`] : []
    r = {
      clean: h.clean && sd.clean && h.fakeGreen !== 'fail' && !outside.length,
      findings: scope.concat(h.findings || [], sd.findings || []),
      fakeGreen: h.fakeGreen,
      outside,
    }
    if (r.clean) break
    if (round >= MAX_FIX) break
    const findings = (r.findings || []).concat(r.fakeGreen === 'fail' ? ['fake-green: the new tests pass on base too'] : [])
    const fx = await agent(brief([
      `You are a fresh night-council Glove fixing review findings on PR #${st.pr} (branch ${st.branch}). Read the diff with \`gh pr diff ${st.pr}\`.`,
      `Spec:\n${st.spec}`,
      `Findings to fix:\n- ${findings.join('\n- ')}`,
      pathRule(st),
      'Fix with the ckore-tdd skill, run the gate, push (at most one push). Never change or delete existing assertions.',
      'Return {summary} in <=5 lines.',
    ].filter(Boolean).join('\n')), { label: `Glove-fix ${f.id}`, phase: 'Review', model: 'sonnet', agentType: 'night-glove', isolation: 'worktree', schema: FIX })
    if (!fx) return { f, st, ...failed(f, st, `fix round ${round + 1}`) }
  }
  st.review = r
  return { f, st }
}

// The path gates again, on the exact commit being merged and inside the merge chain, so a reviewer's list is never the
// last word. grep must exit 1 (no match): a match, a bad pattern or an unreadable list all stop the chain.
function pathGate(st) {
  if (!GUARDED) return ''
  const list = '"$(git rev-parse --git-dir)/night-files.txt"'
  const none = (flags, ere, mark) => `{ grep ${flags} '${ere}' ${list}; [ $? -eq 1 ] || { echo ${mark}; false; }; } && `
  return `git -c core.quotepath=off diff --no-renames --name-only origin/${BASE}...HEAD > ${list} && `
    + (OWNER_ERE ? none('-E', OWNER_ERE, 'NIGHT-OWNER-PATH') : '')
    + (STRICT ? none('-vE', st.allowedEre, 'NIGHT-OUTSIDE-SPEC') : '')
}

// `--match-head-commit=` keeps its `=`: with a space the night guard reads the sha as a branch name and refuses the merge.
// Merges run one at a time: each waits for the previous one to settle.
let mergeChain = Promise.resolve()

async function merge(s) {
  if (s.done) return s.done
  const { f, st } = s
  const r = st.review
  if (!r.clean) {
    const left = (r.findings || []).concat(r.fakeGreen === 'fail' ? ['fake-green check failed'] : [])
    return record(f, st, 'blocked', `not clean after ${MAX_FIX} fix rounds; findings left as follow-ups`, left)
  }
  if (f.ownerCall) return record(f, st, 'owner-call', `clean; waiting for the owner on PR #${st.pr}`)
  const hits = ownerHits(st.files || [])
  if (hits.length) return record(f, st, 'owner-call', `clean; touches an owner-only path, waiting for the owner on PR #${st.pr}: ${hits[0]}`)
  if (!A.mergeAllowed) return record(f, st, 'blocked', `clean; merge not allowed tonight, PR #${st.pr} left open`)
  const p = mergeChain.then(() => (halted ? null : agent(brief([
    `You are a night-council Merge agent for PR #${st.pr} (branch ${st.branch}).`,
    'Run `date -Iseconds` first and last and put both times in your line.',
    `Then run \`gh pr diff ${st.pr} --name-only | grep -E '${INSTRUCTION_FILES}'\`. If it prints any path, the PR changes agent instruction files, which only the owner merges: run nothing else, and return merged false, instructionFiles true, with the first path in your line. If it prints nothing, instructionFiles is false; go on.`,
    `In your worktree on ${st.branch}, run as one chain, exactly as written: \`git fetch origin && ${pathGate(st)}git merge origin/${BASE} && (${GATE}) > "$(git rev-parse --git-dir)/night-gate.log" 2>&1 && git push && gh pr merge ${st.pr} ${MERGE_FLAGS} --match-head-commit="$(git rev-parse HEAD)"\`.`,
    GUARDED ? 'If the chain prints NIGHT-OWNER-PATH or NIGHT-OUTSIDE-SPEC, the PR changes a file that may not merge tonight: run nothing else, and return merged false with the first path in your line; ownerPath is true only for NIGHT-OWNER-PATH.' : '',
    'Never pipe the gate or any other step of the chain into another command (`| tail`, `| head`, `| tee`): a pipe replaces the exit status and a red gate would merge. Read the end of the log file only after the chain has stopped.',
    'If any step before the merge fails, stop, merge nothing, and say which step failed. Never force-push.',
    `If the gate was the step that failed, run it once more on the base alone: \`git checkout --detach origin/${BASE} && (${GATE}) > "$(git rev-parse --git-dir)/night-gate-base.log" 2>&1\`. If it fails there too, baseRed is true and your line says so; otherwise baseRed is false.`,
    `After the merge command, run \`gh pr view ${st.pr} --json state,mergeCommit\`: merged is true only if state is MERGED, and the merge commit sha goes in your line.`,
    AFTER
      ? `After the merge, run \`${AFTER}\`. If it fails, healthy is false: revert at once (the PR's revert line, or \`gh pr revert ${st.pr}\` and merge that) and say so.`
      : 'There is no after-merge check: healthy is true.',
    `Return {merged, healthy, baseRed, instructionFiles, ${GUARDED ? 'ownerPath, ' : ''}line}; line is one line.`,
  ].filter(Boolean).join('\n')), { label: `Merge ${f.id}`, phase: 'Merge', model: 'sonnet', agentType: 'night-merge', isolation: 'worktree', schema: MERGE })))
  mergeChain = p.catch(() => null)
  const m = await p
  if (!m && halted) return record(f, st, 'blocked', `clean; not merged: ${halted}`)
  if (!m) return record(f, st, 'failed', `failed at merge: agent returned nothing; check whether PR #${st.pr} merged before re-queueing ${st.branch}`)
  if (!m.merged && m.instructionFiles === true) return record(f, st, 'owner-call', `clean; touches agent instruction files, waiting for the owner on PR #${st.pr}: ${m.line}`)
  if (!m.merged && m.ownerPath === true) return record(f, st, 'owner-call', `clean; touches an owner-only path, waiting for the owner on PR #${st.pr}: ${m.line}`)
  if (!m.merged && m.baseRed === true) {
    halted = `base ${BASE} is red (the gate fails on it without PR #${st.pr}); stop merging for the night`
    return record(f, st, 'blocked', `clean; not merged: ${halted}`)
  }
  if (m.merged && AFTER && m.healthy !== true) {
    halted = `after-merge check failed on PR #${st.pr}; stop merging for the night`
    return record(f, st, 'blocked', `merged, then the after-merge check failed: ${m.line}`)
  }
  return record(f, st, m.merged ? 'merged' : 'blocked', m.line)
}

if (!REPO || !BASE || !GATE) throw new Error('night-batch needs args.repo, args.base and args.gate')
const features = A.features || []
log(`batch: ${features.length} feature(s) on ${BASE}`)
const out = await pipeline(features, spec, build, review, merge)
return out
  .map((r, i) => r || record(features[i], {}, 'failed', 'failed: a stage threw; re-queue from base'))
  .map(r => ({ ...r, stopMerging: Boolean(halted) }))
