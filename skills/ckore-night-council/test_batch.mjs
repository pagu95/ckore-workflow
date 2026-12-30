// Tests for batch.js, run with: node --test skills/ckore-night-council/test_batch.mjs
// batch.js is a Workflow-tool script (globals agent/pipeline/phase/log/args), so the harness
// strips `export` and runs the body with mocks that behave like the Workflow runtime.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const SRC = readFileSync(fileURLToPath(new URL('./batch.js', import.meta.url)), 'utf8')
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor

async function pipeline(items, ...stages) {
  return Promise.all(items.map(async (item, i) => {
    let prev = item
    try {
      for (const s of stages) prev = await s(prev, item, i)
      return prev
    } catch { return null }
  }))
}

const tick = (ms) => new Promise(r => setTimeout(r, ms))

// reply(kind, prompt, opts, n) decides each agent's answer; kind comes from the label's first word.
async function run(args, reply = () => undefined) {
  const calls = []
  const merges = []
  const counts = {}
  const agent = async (prompt, opts = {}) => {
    const kind = (opts.label || '').split(' ')[0]
    const id = (opts.label || '').split(' ').pop()
    counts[kind + id] = (counts[kind + id] || 0) + 1
    calls.push({ kind, id, prompt, opts })
    const custom = reply(kind, prompt, opts, counts[kind + id], id)
    if (custom !== undefined) return custom
    if (kind === 'Hat-spec') return { branch: `night/${id}`, spec: 'spec text' }
    if (kind === 'Glove') return { pr: 100 + Number(id.replace(/\D/g, '') || 0), summary: 'built' }
    if (kind === 'Hat-review') return { clean: true, findings: [], fakeGreen: 'pass' }
    if (kind === 'Hat-standards') return { clean: true, findings: [] }
    if (kind === 'Glove-fix') return { summary: 'fixed' }
    if (kind === 'Merge') {
      const m = { id, start: performance.now() }
      merges.push(m)
      await tick(20)
      m.end = performance.now()
      return { merged: true, line: `merged at 01:0${merges.length}` }
    }
    return null
  }
  const body = SRC.replace(/^export const meta/m, 'const meta')
  const fn = new AsyncFunction('agent', 'pipeline', 'parallel', 'phase', 'log', 'args', body)
  const result = await fn(agent, pipeline, async t => Promise.all(t.map(f => f())), () => {}, () => {}, args)
  return { result, calls, merges }
}

const ARGS = {
  repo: 'C:/repo', base: 'night-dryrun', gate: 'npm test', mergeAllowed: true,
  gotchas: 'GOTCHA-LINE: never touch save.ts',
  features: [
    { id: 'f1', title: 'one', brief: 'do one' },
    { id: 'f2', title: 'two', brief: 'do two' },
  ],
}

test('meta is a pure literal and the script avoids non-resumable built-ins', () => {
  const meta = SRC.match(/^export const meta = (\{[\s\S]*?\n\})/m)
  assert.ok(meta, 'export const meta = {...} at top level')
  assert.doesNotMatch(meta[1], /\$\{|\.\.\.|\(/, 'no interpolation, spreads or calls in meta')
  assert.doesNotMatch(SRC, /Date\.now|Math\.random|new Date\(\)/)
})

test('clean features merge, one merge at a time', async () => {
  const { result, merges } = await run(ARGS)
  assert.deepEqual(result.map(r => r.status), ['merged', 'merged'])
  assert.equal(merges.length, 2)
  const [a, b] = [...merges].sort((x, y) => x.start - y.start)
  assert.ok(b.start >= a.end, 'second merge started only after the first ended')
})

test('every agent gets the brief rules, a model and a worktree', async () => {
  const { calls } = await run(ARGS)
  assert.ok(calls.length >= 8)
  for (const c of calls) {
    assert.match(c.prompt, /Don't re-read CLAUDE\.md\./, c.opts.label)
    assert.match(c.prompt, /GOTCHA-LINE/, c.opts.label)
    assert.match(c.prompt, /C:\/repo/, c.opts.label)
    assert.match(c.prompt, /270000/, c.opts.label)
    assert.ok(['opus', 'sonnet'].includes(c.opts.model), c.opts.label)
    assert.equal(c.opts.isolation, 'worktree', c.opts.label)
  }
  const models = Object.fromEntries(calls.map(c => [c.kind, c.opts.model]))
  assert.deepEqual(models, { 'Hat-spec': 'opus', Glove: 'sonnet', 'Hat-review': 'opus', 'Hat-standards': 'sonnet', Merge: 'sonnet' })
})

test('labels start with the role word brief_guard matches', async () => {
  const { calls } = await run(ARGS)
  for (const c of calls) assert.match(c.opts.label, /^(Hat|Glove|Merge)\b/)
})

test('owner-call features never reach the merge queue', async () => {
  const args = { ...ARGS, features: [{ id: 'f1', title: 'one', brief: 'b', ownerCall: true }] }
  const { result, calls } = await run(args)
  assert.equal(result[0].status, 'owner-call')
  assert.equal(calls.filter(c => c.kind === 'Merge').length, 0)
  assert.match(calls.find(c => c.kind === 'Glove').prompt, /owner-call/)
})

test('mergeAllowed false leaves a clean PR unmerged', async () => {
  const { result, calls } = await run({ ...ARGS, mergeAllowed: false })
  assert.deepEqual(result.map(r => r.status), ['blocked', 'blocked'])
  assert.equal(calls.filter(c => c.kind === 'Merge').length, 0)
})

test('two fix rounds by fresh fix Gloves, then blocked with follow-ups', async () => {
  const dirty = { clean: false, findings: ['missing null check in spawn.ts'], fakeGreen: 'pass' }
  const { result, calls } = await run(
    { ...ARGS, features: [ARGS.features[0]] },
    kind => (kind === 'Hat-review' ? dirty : undefined))
  assert.equal(calls.filter(c => c.kind === 'Hat-review').length, 3)
  assert.equal(calls.filter(c => c.kind === 'Hat-standards').length, 1, 'a clean Standards verdict is kept, not re-run')
  const fixes = calls.filter(c => c.kind === 'Glove-fix')
  assert.equal(fixes.length, 2)
  for (const f of fixes) assert.match(f.prompt, /missing null check/)
  assert.equal(result[0].status, 'blocked')
  assert.deepEqual(result[0].followups, ['missing null check in spawn.ts'])
  assert.equal(calls.filter(c => c.kind === 'Merge').length, 0)
})

test('a fix round that comes back clean merges', async () => {
  const { result, calls } = await run(
    { ...ARGS, features: [ARGS.features[0]] },
    (kind, p, o, n) => (kind === 'Hat-review' && n === 1
      ? { clean: false, findings: ['x'], fakeGreen: 'fail' } : undefined))
  assert.equal(calls.filter(c => c.kind === 'Glove-fix').length, 1)
  assert.equal(result[0].status, 'merged')
})

test('a dead agent marks the feature failed and keeps its branch for re-queue', async () => {
  const { result, calls } = await run(ARGS, (kind, p, o, n, id) => (kind === 'Glove' && id === 'f1' ? null : undefined))
  const f1 = result.find(r => r.id === 'f1')
  assert.equal(f1.status, 'failed')
  assert.equal(f1.branch, 'night/f1')
  assert.match(f1.line, /build/)
  assert.equal(calls.filter(c => c.id === 'f1' && c.kind === 'Hat-review').length, 0)
  assert.equal(result.find(r => r.id === 'f2').status, 'merged')
})

test('a failed merge is blocked, not merged, and the queue carries on', async () => {
  const { result } = await run(ARGS, (kind, p, o, n, id) =>
    (kind === 'Merge' && id === 'f1' ? { merged: false, line: 'gate red after merging base' } : undefined))
  assert.equal(result.find(r => r.id === 'f1').status, 'blocked')
  assert.equal(result.find(r => r.id === 'f2').status, 'merged')
})

test('each record stays within 10 single-line fields', async () => {
  const long = 'x'.repeat(2000) + '\nsecond line'
  const { result } = await run(ARGS, kind => (kind === 'Hat-review'
    ? { clean: false, findings: [long, long, long, long, long], fakeGreen: 'pass' } : undefined))
  for (const r of result) {
    const lines = [r.id, r.pr, r.status, r.branch, r.line, ...r.followups, ...r.questions].map(String)
    assert.ok(lines.length <= 10)
    for (const l of lines) {
      assert.ok(!l.includes('\n'), 'no newlines')
      assert.ok(l.length <= 200, 'clipped')
    }
  }
})

test('afterMerge runs in the Merge chain, and a failed check stops later merges', async () => {
  const args = { ...ARGS, afterMerge: 'curl -fsS https://example.test/health' }
  const { result, calls } = await run(args, (kind, p, o, n, id) =>
    (kind === 'Merge' ? { merged: true, healthy: false, line: 'merged; health FAILED, reverted' } : undefined))
  const merges = calls.filter(c => c.kind === 'Merge')
  assert.equal(merges.length, 1, 'second merge never launched')
  assert.match(merges[0].prompt, /curl -fsS https:\/\/example\.test\/health/)
  assert.deepEqual(result.map(r => r.status), ['blocked', 'blocked'])
  const lines = result.map(r => r.line).join(' | ')
  assert.match(lines, /after-merge check failed: merged; health FAILED/)
  assert.match(lines, /not merged: after-merge check failed/)
})

test('Standards is its own agent; its findings alone trigger a fix round, and only it re-reviews', async () => {
  const { result, calls } = await run(
    { ...ARGS, features: [ARGS.features[0]] },
    (kind, p, o, n) => (kind === 'Hat-standards' && n === 1 ? { clean: false, findings: ['raw string not in *_TEXT'] } : undefined))
  const std = calls.filter(c => c.kind === 'Hat-standards')
  assert.equal(std.length, 2)
  assert.equal(calls.filter(c => c.kind === 'Hat-review').length, 1, 'the clean Spec Hat is not re-run')
  assert.match(std[0].prompt, /Standards/)
  assert.match(calls.find(c => c.kind === 'Hat-review').prompt, /do not spawn/i)
  assert.match(calls.find(c => c.kind === 'Glove-fix').prompt, /raw string not in \*_TEXT/)
  assert.equal(result[0].status, 'merged')
})

test('a clean review with a failed fake-green check is a fix round, not a merge', async () => {
  const { result, calls } = await run(
    { ...ARGS, features: [ARGS.features[0]] },
    kind => (kind === 'Hat-review' ? { clean: true, findings: [], fakeGreen: 'fail' } : undefined))
  assert.equal(calls.filter(c => c.kind === 'Glove-fix').length, 2)
  assert.equal(calls.filter(c => c.kind === 'Merge').length, 0)
  assert.equal(result[0].status, 'blocked')
})

test('with afterMerge, a Merge reply without healthy: true stops merging for the night', async () => {
  const { result, calls } = await run({ ...ARGS, afterMerge: 'curl -fsS https://example.test/health' },
    kind => (kind === 'Merge' ? { merged: true, line: 'merged' } : undefined))
  assert.equal(calls.filter(c => c.kind === 'Merge').length, 1)
  assert.ok(result.every(r => r.stopMerging === true), 'Head is told to stop merging')
})

test('a Merge agent that dies is failed with a check-before-re-queue line', async () => {
  const { result } = await run({ ...ARGS, features: [ARGS.features[0]] },
    kind => (kind === 'Merge' ? null : undefined))
  assert.equal(result[0].status, 'failed')
  assert.match(result[0].line, /check whether PR #\d+ merged/)
})

test('the Glove must return the failing run it saw before the first source edit (L38)', async () => {
  const { calls } = await run({ ...ARGS, features: [ARGS.features[0]] })
  const glove = calls.find(c => c.kind === 'Glove')
  assert.ok(glove.opts.schema.required.includes('redRun'))
  assert.match(glove.prompt, /redRun/)
})

test('the Tester type has the Glove tools and no app or plugin tools (L37)', () => {
  const tools = readFileSync(fileURLToPath(new URL('../../agents/night-tester.md', import.meta.url)), 'utf8')
    .match(/^tools: (.*)$/m)[1].split(/,\s*/)
  for (const t of ['Bash', 'Read', 'Write', 'Monitor', 'mcp__Claude_Browser__javascript_tool', 'mcp__Claude_Browser__computer'])
    assert.ok(tools.includes(t), `night-tester needs ${t}`)
  assert.ok(!tools.some(t => t === 'Skill' || t === 'ToolSearch' || t === 'Agent'), 'night-tester stays slim')
})

test('every role runs as its slim agent type (L34)', async () => {
  const { calls } = await run(ARGS)
  const want = { 'Hat-spec': 'night-hat', 'Hat-review': 'night-hat', 'Hat-standards': 'night-hat', Merge: 'night-merge', Glove: 'night-glove', 'Glove-fix': 'night-glove' }
  for (const c of calls) assert.equal(c.opts.agentType, want[c.kind], `${c.kind} agentType`)
})

test('CORE tells a fallback Lead the agent types and labels the batch uses (L47)', async () => {
  const core = readFileSync(fileURLToPath(new URL('./CORE.md', import.meta.url)), 'utf8')
  const lead = core.split('\n').find(l => l.startsWith('- A Lead (fallback) spawns'))
  const { calls } = await run(ARGS)
  assert.ok(calls.length > 0)
  for (const c of calls) {
    assert.ok(lead.includes(`\`${c.opts.agentType}\``), `the Lead rule names ${c.opts.agentType}`)
    if (c.kind.startsWith('Hat-')) assert.ok(lead.includes(`\`${c.kind}`), `the Lead rule names the ${c.kind} label`)
  }
})

test('the slim agents keep the tools their briefs need and drop the Skill and app tools', () => {
  const tools = name => readFileSync(fileURLToPath(new URL(`../../agents/${name}.md`, import.meta.url)), 'utf8')
    .match(/^tools: (.*)$/m)[1].split(/,\s*/)
  // Hat-spec writes and pushes the spec, Hat-review runs tests in a scratch worktree, Standards reads the skill file.
  for (const t of ['Bash', 'Read', 'Write', 'Edit']) assert.ok(tools('night-hat').includes(t), `night-hat needs ${t}`)
  // Merge runs the merge chain and, after a failed check, the revert.
  assert.ok(tools('night-merge').includes('Bash'), 'night-merge needs Bash')
  // Gloves build, wait on long runs and check UI in the in-app browser.
  for (const t of ['Bash', 'Read', 'Write', 'Edit', 'Monitor', 'mcp__Claude_Browser__javascript_tool', 'mcp__Claude_Browser__computer'])
    assert.ok(tools('night-glove').includes(t), `night-glove needs ${t}`)
  for (const name of ['night-hat', 'night-merge']) {
    assert.ok(!tools(name).some(t => t === 'Skill' || t === 'ToolSearch' || t.startsWith('mcp__')), `${name} stays slim`)
  }
})

// Merge gates (2026-11-25, from the OmniRoute merge-gate comparison).
const ONE = { ...ARGS, features: [ARGS.features[0]] }
const mergePrompt = async (args = ONE) => (await run(args)).calls.find(c => c.kind === 'Merge').prompt

test('the merge is pinned to the commit the gate ran on', async () => {
  assert.match(await mergePrompt(), /gh pr merge 101 --squash --match-head-commit="\$\(git rev-parse HEAD\)"/)
})

test('the gate keeps its own exit status: output goes to a log file, never through a pipe', async () => {
  const p = await mergePrompt()
  assert.match(p, /\(npm test\) > "\$\(git rev-parse --git-dir\)\/night-gate\.log" 2>&1 && git push/)
  assert.match(p, /never pipe/i)
})

test('a gate that also fails on the base stops merging for the night', async () => {
  const { result, calls } = await run(ARGS, kind =>
    (kind === 'Merge' ? { merged: false, healthy: true, baseRed: true, line: 'gate red on the branch and on origin/night-dryrun' } : undefined))
  const merges = calls.filter(c => c.kind === 'Merge')
  assert.equal(merges.length, 1, 'second merge never launched')
  assert.match(merges[0].prompt, /baseRed/)
  assert.match(merges[0].prompt, /git checkout --detach origin\/night-dryrun/)
  assert.deepEqual(result.map(r => r.status), ['blocked', 'blocked'])
  assert.match(result.map(r => r.line).join(' | '), /base night-dryrun is red/)
  assert.ok(result.every(r => r.stopMerging === true), 'Head is told to stop merging')
})

test('a gate that fails only on the branch does not stop the queue', async () => {
  const { result } = await run(ARGS, (kind, p, o, n, id) =>
    (kind === 'Merge' && id === 'f1' ? { merged: false, healthy: true, baseRed: false, line: 'gate red on the branch only' } : undefined))
  assert.equal(result.find(r => r.id === 'f2').status, 'merged')
  assert.ok(result.every(r => r.stopMerging === false))
})

test('a PR that touches agent instruction files waits for the owner', async () => {
  const { result } = await run(ARGS, (kind, p, o, n, id) =>
    (kind === 'Merge' && id === 'f1' ? { merged: false, healthy: true, instructionFiles: true, line: 'not merged: .claude/settings.json in the diff' } : undefined))
  const f1 = result.find(r => r.id === 'f1')
  assert.equal(f1.status, 'owner-call')
  assert.match(f1.line, /instruction files/)
  assert.equal(result.find(r => r.id === 'f2').status, 'merged', 'the queue carries on')
  assert.ok(result.every(r => r.stopMerging === false))
})

test('instruction files are checked by command on the final diff, right before the merge', async () => {
  const p = await mergePrompt()
  const cmd = p.match(/gh pr diff 101 --name-only \| grep -E '([^']+)'/)
  assert.ok(cmd, 'the Merge brief carries the check as a command')
  assert.ok(p.indexOf('gh pr diff 101 --name-only') < p.indexOf('git fetch origin'), 'the check comes before the chain')
  const re = new RegExp(cmd[1])
  for (const f of ['CLAUDE.md', 'src/ui/CLAUDE.md', 'AGENTS.md', '.claude/settings.json', '.claude/agents/lens.md', 'skills/ckore-tdd/SKILL.md', 'skills/ckore-night-council/batch.js', 'docs/x/SKILL.md'])
    assert.ok(re.test(f), `${f} is an instruction file`)
  for (const f of ['src/game/skills.ts', 'docs/CLAUDE-notes.md', 'README.md', 'src/claude/client.ts'])
    assert.ok(!re.test(f), `${f} is not`)
})

test('the check does not depend on a reviewer that a fix round skips', async () => {
  const { calls } = await run(ONE)
  assert.ok(!calls.find(c => c.kind === 'Hat-standards').opts.schema.required.includes('instructionFiles'))
})

test('merged is read back from GitHub, not assumed from the chain', async () => {
  const p = await mergePrompt()
  assert.match(p, /gh pr view 101 --json state,mergeCommit/)
  assert.match(p, /merged is true only if state is MERGED/)
})

test('a Glove that opens no PR ends the feature as blocked, and nothing reviews "PR #0"', async () => {
  const { result, calls } = await run(
    { ...ARGS, features: [ARGS.features[0]] },
    kind => (kind === 'Glove' ? { pr: 0, summary: 'push refused\nsecond line', redRun: 'x' } : undefined))
  assert.equal(result[0].status, 'blocked')
  assert.match(result[0].line, /no PR opened: push refused/)
  assert.equal(calls.filter(c => c.kind.startsWith('Hat-review') || c.kind === 'Hat-standards' || c.kind === 'Merge').length, 0)
})

test('the review Hat runs the fake-green check in a scratch worktree, without the commands night guards deny', async () => {
  const { calls } = await run({ ...ARGS, features: [ARGS.features[0]] })
  const hat = calls.find(c => c.kind === 'Hat-review')
  assert.match(hat.prompt, /worktree add --detach .* origin.night-dryrun/)
  assert.match(hat.prompt, /never `git checkout -- <path>`/)
})

// Path gates, stop reasons and questions (2026-12-28).
const T3 = ['supabase/migrations/**', 'src/auth/**', 'app/(auth)/**', '.env*', 'vercel.json', '.github/workflows/**']
const GATED = { ...ONE, ownerPaths: T3, strictPaths: true, reviewRules: 'RULE-LINE: check readers' }
// Agents of a gated batch: a spec with allowedPaths, and reviewers that report the PR's files.
const gated = (files, over = () => undefined) => (kind, p, o, n, id) => {
  const custom = over(kind, p, o, n, id)
  if (custom !== undefined) return custom
  const list = typeof files === 'function' ? files(kind, n) : files
  if (kind === 'Hat-spec') return { branch: `night/${id}`, spec: 'spec text', allowedPaths: ['src/cart/**', 'app/[id]/page.tsx'], stop: 'none', openQuestions: [] }
  if (kind === 'Hat-review') return { clean: true, findings: [], fakeGreen: 'pass', files: list }
  if (kind === 'Hat-standards') return { clean: true, findings: [], files: list }
  return undefined
}
const kinds = calls => calls.map(c => c.kind)

test('without path args the batch behaves as before', async () => {
  const { calls } = await run(ONE)
  assert.ok(!calls.find(c => c.kind === 'Hat-review').opts.schema.required.includes('files'))
  assert.match(calls.find(c => c.kind === 'Merge').prompt, /`git fetch origin && git merge origin\/night-dryrun &&/)
})

test('a gated PR inside its paths merges', async () => {
  const { result, calls } = await run(GATED, gated(['src/cart/a.ts', 'app/[id]/page.tsx', 'docs/night/specs/f1.md']))
  assert.equal(result[0].status, 'merged')
  assert.match(calls.find(c => c.kind === 'Hat-review').prompt, /RULE-LINE/)
  assert.ok(!calls.find(c => c.kind === 'Hat-standards').prompt.includes('RULE-LINE'))
})

test('a spec that names an owner-only path is not built', async () => {
  for (const path of ['supabase/migrations/20261228_x.sql', './src/auth/guard.ts', 'supabase\\migrations\\x.sql', 'src/auth']) {
    const { result, calls } = await run(GATED, gated([], kind => (kind === 'Hat-spec'
      ? { branch: 'night/f1', spec: 's', allowedPaths: ['src/cart/**', path], stop: 'none', openQuestions: [] } : undefined)))
    assert.equal(result[0].status, 'owner-call', path)
    assert.deepEqual(kinds(calls), ['Hat-spec'], path)
  }
})

test('a file outside the spec is a finding; when the fix removes it the PR merges', async () => {
  const { result, calls } = await run(GATED, gated((kind, n) => (n === 1 ? ['src/cart/a.ts', 'src/other/b.ts'] : ['src/cart/a.ts'])))
  assert.match(calls.find(c => c.kind === 'Glove-fix').prompt, /outside the spec's paths.*src\/other\/b\.ts/)
  assert.equal(calls.filter(c => c.kind === 'Hat-review').length, 1, 'only Standards re-runs for a path finding')
  assert.equal(calls.filter(c => c.kind === 'Hat-standards').length, 2)
  assert.equal(result[0].status, 'merged')
})

test('a file outside the spec that stays is never merged', async () => {
  const { result, calls } = await run(GATED, gated(['src/other/b.ts']))
  assert.equal(result[0].status, 'blocked')
  assert.ok(!kinds(calls).includes('Merge'))
  assert.match(result[0].followups[0], /src\/other\/b\.ts/)
})

test('an owner-only file in the diff waits for the owner, without a Merge agent', async () => {
  const args = { ...ONE, ownerPaths: T3 }
  const { result, calls } = await run(args, gated(['src/cart/a.ts', 'supabase/migrations/x.sql']))
  assert.equal(result[0].status, 'owner-call')
  assert.ok(!kinds(calls).includes('Merge'))
})

test('an owner-only file the merge chain finds waits for the owner', async () => {
  const { result } = await run(GATED, gated(['src/cart/a.ts'], kind => (kind === 'Merge'
    ? { merged: false, healthy: true, ownerPath: true, line: 'src/auth/x.ts' } : undefined)))
  assert.equal(result[0].status, 'owner-call')
  assert.equal(result[0].stopMerging, false)
})

test('path gates fail closed: no file list, no allowedPaths, or a bad ownerPaths argument', async () => {
  const noList = await run(GATED, gated([]))
  assert.equal(noList.result[0].status, 'failed')
  const noPaths = await run(GATED, gated(['src/cart/a.ts'], kind => (kind === 'Hat-spec'
    ? { branch: 'night/f1', spec: 's', allowedPaths: [], stop: 'none', openQuestions: [] } : undefined)))
  assert.equal(noPaths.result[0].status, 'failed')
  assert.deepEqual(kinds(noPaths.calls), ['Hat-spec'])
  for (const ownerPaths of [[], 'src/auth/**', ["it's"], ['src/{a,b'], ['!src/auth']])
    await assert.rejects(run({ ...ONE, ownerPaths }), /night-batch/, JSON.stringify(ownerPaths))
})

test('the merge chain checks owner-only paths first, on the commit it merges', async () => {
  const { calls } = await run(GATED, gated(['src/cart/a.ts']))
  const p = calls.find(c => c.kind === 'Merge').prompt
  assert.match(p, /git fetch origin && git -c core\.quotepath=off diff --no-renames --name-only origin\/night-dryrun\.\.\.HEAD/)
  assert.ok(p.indexOf('echo NIGHT-OWNER-PATH') < p.indexOf('git merge origin/night-dryrun'))
  const re = new RegExp(p.match(/grep -E '([^']+)' "\$/)[1])
  for (const f of ['supabase/migrations/1.sql', 'src/auth/a/b.ts', 'app/(auth)/login/page.tsx', '.env', 'apps/web/.env.local', 'vercel.json', 'apps/web/vercel.json', '.github/workflows/ci.yml'])
    assert.ok(re.test(f), `${f} is owner-only`)
  for (const f of ['src/authors/a.ts', 'app/auth/page.tsx', 'docs/supabase/migrations.md', 'src/env.ts', 'vercelXjson'])
    assert.ok(!re.test(f), `${f} is not`)
})

test('a stop reason ends the feature before the build', async () => {
  for (const [stop, status] of [['owner-only', 'owner-call'], ['product-decision', 'owner-call'], ['unclear', 'owner-call'], ['cannot-verify', 'owner-call'], ['duplicate', 'blocked']]) {
    const { result, calls } = await run(ONE, kind => (kind === 'Hat-spec'
      ? { branch: 'night/f1', spec: 's', allowedPaths: [], stop, stopReason: 'WHY', openQuestions: ['which plan?'] } : undefined))
    assert.equal(result[0].status, status, stop)
    assert.match(result[0].line, /WHY/)
    assert.deepEqual(result[0].questions, ['which plan?'])
    assert.deepEqual(kinds(calls), ['Hat-spec'])
  }
})

test('questions that do not stop the work reach the record, at most two', async () => {
  const { result } = await run(ONE, kind => {
    if (kind === 'Hat-spec') return { branch: 'night/f1', spec: 's', allowedPaths: [], stop: 'none', openQuestions: ['q1'] }
    if (kind === 'Glove') return { pr: 7, summary: 'built', redRun: 'x', openQuestions: ['q2\nmore', 'q3'] }
    return undefined
  })
  assert.equal(result[0].status, 'merged')
  assert.deepEqual(result[0].questions, ['q1', 'q2 more'])
})

test('the review Hat gets the Glove report as claims; Standards does not', async () => {
  const { calls } = await run(ONE, kind => (kind === 'Glove' ? { pr: 7, summary: 'SUMMARY-X', redRun: 'cart.test.ts RED-Y' } : undefined))
  const hat = calls.find(c => c.kind === 'Hat-review').prompt
  assert.match(hat, /claims to check, not evidence/)
  assert.match(hat, /SUMMARY-X/)
  assert.match(hat, /RED-Y/)
  assert.doesNotMatch(calls.find(c => c.kind === 'Hat-standards').prompt, /SUMMARY-X/)
})
test('an allowed `src/*` stays in one folder; a plain folder and `**` cover what is under them', async () => {
  const run1 = async (allowed, file) => (await run(GATED, gated([file], kind => (kind === 'Hat-spec'
    ? { branch: 'night/f1', spec: 's', allowedPaths: [allowed], stop: 'none', openQuestions: [] } : undefined)))).result[0].status
  assert.equal(await run1('src/*', 'src/a.ts'), 'merged')
  assert.equal(await run1('src/*', 'src/deep/x.ts'), 'blocked')
  assert.equal(await run1('src/*.ts', 'src/a.ts/x'), 'blocked')
  assert.equal(await run1('src/cart', 'src/cart/deep/x.ts'), 'merged')
  assert.equal(await run1('src/**', 'src/deep/x.ts'), 'merged')
})

test('an owner-only `src/shared/*` covers subfolders too', async () => {
  const { result } = await run({ ...ONE, ownerPaths: ['src/shared/*'] }, gated(['src/shared/deep/x.ts']))
  assert.equal(result[0].status, 'owner-call')
})

test('both path gates sit in the merge chain and stop it on a match or a grep error', async () => {
  const p = (await run(GATED, gated(['src/cart/a.ts']))).calls.find(c => c.kind === 'Merge').prompt
  const chain = p.match(/`(git fetch origin && git -c [^`]+)`/)[1]
  const gates = [...chain.matchAll(/\{ grep (-v?E) '[^']+' "[^"]*"[^;]*; \[ \$\? -eq 1 \] \|\| \{ echo (NIGHT-[A-Z-]+); false; \}; \} &&/g)].map(m => [m[1], m[2]])
  assert.deepEqual(gates, [['-E', 'NIGHT-OWNER-PATH'], ['-vE', 'NIGHT-OUTSIDE-SPEC']])
  assert.ok(chain.lastIndexOf('NIGHT-OUTSIDE-SPEC') < chain.indexOf('git merge origin/'))
})

test('a repo path with a space is quoted in every git command', async () => {
  const { calls } = await run({ ...GATED, repo: 'D:/my work/repo' }, gated(['src/cart/a.ts']))
  for (const c of calls) assert.doesNotMatch(c.prompt, /git -C D:|worktree add (--detach )?<abs path under/, c.kind)
  assert.match(calls.find(c => c.kind === 'Hat-standards').prompt, /git -C "D:\/my work\/repo" fetch origin/)
})
