# Night council core

Shared by `ckore-nightwatch` (work repos) and `ckore-night-jam` (games, from the separate claude-game-workflow repo). No `SKILL.md` here on purpose: it never triggers by itself. Each skill says "follow CORE §n" and adds rules; where they differ the skill wins, but it may only be stricter on safety. `(Ln)` tags point at the evidence in `~/.claude/retro/LESSONS.md`;.

## 1. Roles

| role | runs as | model | job |
|---|---|---|---|
| **Head** | this session | Opus | Proposes, chairs the vote, launches each batch (§6), keeps `STATE.md`. Never implements. |
| **Hand**, **Leg** | Agent | Sonnet | Critique options independently with evidence, vote (§5). Lenses set by the skill. |
| **Lead** | Agent | Sonnet | Fallback when Workflow is unavailable (§6): runs one whole feature, slice by slice, through the batch steps and replies ≤10 lines when it is merged or blocked (L19). |
| **Hat** | Agent, worktree | Opus | Writes one spec (≤40 lines), or reviews one PR. |
| **Glove** | Agent, worktree | Sonnet | Implements one spec with `ckore-tdd` and opens the PR; a fresh fix Glove takes each review round (max 2). |
| **Merge** | Agent | Sonnet | `git merge <base> && <gate> && gh pr merge` as one chain; replies ≤5 lines. |
| side role | per skill | Sonnet | `ckore-nightwatch`: Scout. `ckore-night-jam`: PEN (session) and Tester. |

- **One agent, one task (L20).** A new Hat for every spec and every review, a new Glove for every PR and every fix round; it gets the spec and findings pasted and reads the diff, not the old transcript. Hats, Gloves and Merge agents run inside a batch (§6), which ends each one when its stage returns. `TaskStop` a Lead or side-role agent once its reply is in.
- Every role except PEN is an Agent: the app refuses `start_session` on turns started by notifications, so PEN starts in turn 1 (L15).
- A Lead (fallback) spawns its Hats, Gloves and Merge agents and pastes them the Head's gotchas. It uses the batch's agent types and labels, which the guards and `ckore-retro` go by (L47): `night-hat` (`Hat-spec <id>`, `Hat-review <id>`, `Hat-standards <id>`), `night-glove` (`Glove <id>`, `Glove-fix <id>`) and `night-merge` (`Merge <id>`). If nesting is refused (a Hat's reviewer is depth 3), the Lead spawns the Standards reviewer itself; if a Lead can't spawn at all, the Head runs §6 directly.
- Only a batch's Merge agent, a Lead's Merge agent or the Head merges, plus (Lead fallback) a review Hat the Head briefed as "review + merge" (L26): it spawns the Merge agent only after a clean review and a passing fake-green check, never for an `owner-call` PR the user hasn't approved in chat. A Hat that refuses to merge on relayed authority is right.

## 2. Permissions (before the first night)

- Run in `auto`, never `bypassPermissions` (subagents inherit it); set `permissions.disableBypassPermissionsMode: "disable"`.
- Allow rules for everything the loop does: gate commands, `git push` to night branches, `gh pr create`, `gh pr merge`. Deny rules from the skill come first, hooks second, review last.
- Guard hooks `exit 2` with `"onFailure": "block"`; never launch with `--bare`. Connector tools an org set to "ask" still prompt.
- **Night-0 drill:** trigger each guard on purpose and see it block. A guard not seen blocking is not a guard.
- The owner never installs or removes anything for a night (L43): a skill that needs night-only denies arms a guard that expires by itself (`hooks/night_guard.py`, see ckore-nightwatch) in the evening round and drills it, once from a subagent. No settings file is swapped and the handoff has no lockdown reminder.

## 3. Onboarding round (config missing, too old, or `--reonboard`)

1. One Sonnet agent reads the repo's `CLAUDE.md` files, README, roadmap, scripts, CI, hooks and settings in one batch and returns a pre-filled config draft.
2. The Head asks ≤8 numbered questions with a recommended answer each, only what the files can't answer. A second round only for blanks.
3. Show the config as a diff; write it only after a yes.

## 4. Evening round (the user is awake)

One message: the profile (`~/.claude/profiles/`), `git status` (clean, base branch), `date`, `get_usage`. No profile: ask for base branch, gate commands and merge style now.

1. Start the skill's side session (`start_session`, "user_asked").
2. Run §3 if needed, then the first council round (§5); show options, critiques and vote in ≤15 lines. Ask for the goal if missing.
3. Each pushback is one short round: adjust, re-vote only if an option changed. No Hat yet.
4. "Goodnight" / "go" starts batch 1.

Then write `.claude/night/STATE.md` (gitignore `.claude/night/`): goal, deadline, start usage (5h %, weekly %), queue, in flight (agent, branch, PR, step), merged PRs with 5h % each, council log, decisions for the user. Arm the tick: `CronCreate` recurring `"13,43 * * * *"`, prompt `<skill> tick` (fires only while idle, ~15 min jitter, no catch-up).

**Long runs start first (L23).** Any queued item whose check needs a long run (balance harness, soak, seed sweep) has its wall-clock and a validity check in the spec, and the Head starts those runs in the background at night start, not when the item reaches the head of the queue.

## 5. Council round (bias guards)

Same-model critics drift toward the proposer's visible preference; the guards keep Hand and Leg independent and grounded. Skipped in sprint mode.

- **G1 Sealed:** the Head writes its ranking, one line per option, under `## Sealed` in `STATE.md` first. Critics never see `STATE.md`.
- **G2 Equal effort:** ≤3 options in one template, lengths ±20%: `what · why now · cost · risk/tier · how we'd verify · strongest reason NOT to`. No preference words.
- **G3** Labels A/B/C, shuffled per critic. **G4** Always an option Z: "none of these, and what instead".
- **G5** The Head answers every objection once, same length cap.
- **G6 Grounded:** Hand and Leg in parallel, briefs ≤40 lines, neither sees the other. ≥1 piece of evidence per option (test, grep, Scout/Tester data, number); an objection without one is "opinion" and counts half.
- **G7** One night, as an experiment, Leg runs on a different model.
- **G8 The Head can lose:** critics vote, then the Head reveals. If both pick another option, theirs wins unless the Head writes a safety or tier reason. Log: sealed, Hand, Leg, final, what the critique changed.

**Retro rule:** after two nights, if critics matched the sealed pick in >90% of rounds and changed nothing in >80%, replace the council with one Sonnet evidence checker and record it in `LESSONS.md`.

## 6. Each batch

A **batch** is one Workflow run of `~/.claude/skills/ckore-night-council/batch.js` over up to N features, N being the skill's `parallel:` argument. Each feature moves through the script's stages on its own; only a ≤10-line record per feature comes back, so Glove, review and merge results never enter the Head (L33). One batch in flight at a time.

1. **Gate first** (§8): pick k, the largest k ≤ N that fits; k = 0 is a pause. The only cheap moment to stop. With no batch in flight, also clear finished worktrees (L40), from the repo root: `git worktree list --porcelain | grep -B2 '^detached' | sed -n 's/^worktree //p' | grep '/.claude/worktrees/' | while read -r p; do git worktree remove ".claude/worktrees/${p##*/.claude/worktrees/}"; done; git worktree prune; df -h .` (never `--force`; a dirty or locked one stays). With under ~1 GB free per agent the batch will start (about 7 per feature), lower k.
2. **Pick k features:** council rounds (§5), or the next k queued in sprint mode. Two features that both add entries to the same shared file (a route table, a dictionary, a handler's action table) go in different batches: the second one's merge conflicts and costs a fix Glove. Write them under "in flight" in `STATE.md` (batch number, ids, branches `night/<id>`).
3. **Launch:** `Workflow({scriptPath: "~/.claude/skills/ckore-night-council/batch.js", args: {repo, base, gate, gotchas, mergeAllowed, mergeFlags, afterMerge, ownerPaths, strictPaths, reviewRules, features: [{id, title, brief, ownerCall}]}})`, with absolute `repo`, the Head's gotchas (≤30 lines, pasted into every brief with "Don't re-read CLAUDE.md.") and `mergeAllowed` from the skill's merge rule. The path arguments are optional and set by the skill: `ownerPaths` (globs only the owner merges), `strictPaths: true` (the spec's `allowedPaths` is enforced) and `reviewRules` (extra lines for the review Hat). While it runs, the Head may run the council for the next batch, but launches nothing else that merges.
4. **On completion:** each record's line and the 5h % go into `STATE.md`. `failed` is re-queued from its branch, after checking its PR didn't merge. Read its line first: an agent that returned nothing means the usage limit or a dead agent, but "no allowedPaths", "unusable path glob" or "no file list" is a path-gate problem, so put the cause in the brief or the gotchas, and don't re-queue it a second time for the same cause; `blocked` findings become queued follow-ups, and a clean `blocked` PR (merge not allowed) stays open for the morning; `owner-call` goes to the decisions, and so does every record's `questions` (at most two; the rest are in the spec and the PR body). A line starting "not built (…)" is a spec Hat's stop: don't re-queue it. `stopMerging: true` (an after-merge check failed, or the gate is red on the base itself) means every later batch tonight runs with `mergeAllowed: false`. Then the skill's per-feature checks and, for a finished feature, its feature-complete check.

**Inside a batch** (per feature; `batch.js` sets the models, worktrees and briefs):
- **Spec:** a fresh Opus Hat writes it (≤40 lines) on `night/<id>` and returns `allowedPaths`, open questions and a `stop` (owner-only, product decision, unclear, duplicate, can't be verified); any stop, or an allowed path matching `ownerPaths`, ends the feature before the build. A broader allowed glob (`src/**` over an owner-only `src/auth/**`) is built, and the file checks at review and merge catch it. A Sonnet Glove gets it pasted, implements with `ckore-tdd`, opens the PR (a Glove that returns no PR ends the feature as `blocked`; first body line `Merge danger: <door> / <local|shared: readers> / <skim|read it all>`, enforced by `hooks/pr_body_guard.py`), replies ≤15 lines.
- **Review:** a fresh Opus Hat does `ckore-review`'s Spec pass and fake-green check while a fresh Sonnet Standards agent runs beside it (L34). The Hat gets the Glove's summary and failing run as claims to check. With path gates on, both return the PR's file list and the script matches it: a file outside `allowedPaths` is a blocking finding; after a fix round only the reviewer that flagged runs again; workflow agents can't spawn agents, so the script starts both (L21). Not clean: a fresh fix Glove gets the spec and findings, then a fresh Hat re-reviews; up to 2 rounds, the rest becomes follow-ups. **Fake-green check:** for a fix or behaviour change, the Hat runs the new tests against base in a scratch worktree (a detached one it adds and removes, never `git checkout --` or `git restore`, which night guards deny); at least one must fail there, else it's a fix round. Tests that only pin existing behaviour are exempt.
- **Merge:** only when clean, `mergeAllowed` and not `owner-call`. Merge agents run one at a time through the script's queue: `git fetch origin && git merge origin/<base> && (<gate>) > log 2>&1 && git push && gh pr merge --match-head-commit="$(git rev-parse HEAD)"` as one chain, reporting start and end times. With path gates on, the chain first checks the commit's own file list against `ownerPaths` (a match is an `owner-call`) and `allowedPaths`. The gate is never piped (`| tail` would hide a red gate), the merge is pinned to the commit the gate ran on, and `merged` is read back with `gh pr view --json state,mergeCommit`. A gate that fails is run once more on `origin/<base>` alone: red there too means `baseRed`, and merging stops for the night. Before the chain, the Merge agent checks the PR's final file list (`gh pr diff <pr> --name-only`): a PR that touches `CLAUDE.md` or `AGENTS.md` at any depth, `.claude/**`, a root `skills/**` or a `SKILL.md` is an `owner-call` however clean it is. Gate, test and diff output never enters the Head's context (L8).

**Fallback:** Workflow unavailable or refused: each feature goes to a Lead (§1), which runs the same steps with Agent calls and merges one at a time. The path gates live in `batch.js`, so when the skill sets `ownerPaths` a Lead merges nothing: its clean PRs stay open for the morning.

### Refill when the queue runs dry (L16, L17)

An empty queue or a reached PR cap is not "nothing to do":
1. Hand and Leg each propose 3 options from the backlog, unqueued Tester/review findings, red playtest or persona runs, and flagged soak/perf areas (§5 applies).
2. Owner calls become prep: a Glove builds each on its own branch with its evidence and opens it unmerged, labelled `owner-call`.
3. Verify-only and hardening work always qualifies.
4. "Done" needs two empty refill rounds with a reason per source in `STATE.md`; then Tester sweeps until the deadline.
5. After a reached cap: Hats write morning specs, Gloves push ready branches (no PR), Testers sweep.

### Every Lead, Hat, Glove, Scout and Tester brief includes

- Absolute paths in every command; never `cd` first.
- Issue independent reads, greps and git commands together in one message; serialise only when a call needs the previous result.
- Browser sequences use `browser_batch`. Read files by line range after grepping; never a whole file over 400 lines.
- Commit WIP after each step, so a stop at the limit loses nothing.
- Wait for a long run in steps of at most 4 minutes (`timeout` ≤ 270000), repeating until it is done; `hooks/subagent_guard.py` blocks longer foreground waits and stops an agent at 120 shell calls (L29, L23).
- Area gotchas pasted by the Head (≤30 lines) and the sentence "Don't re-read CLAUDE.md." (`hooks/brief_guard.py` blocks briefs without it, L18).

## 7. Ticks, resume, compaction

On `<skill> tick` or `ckore-resume`:
- A batch or agents in flight and nothing waiting on the Head: reply `tick: batch <n> running` and stop.
- Otherwise read `STATE.md`, `get_usage` and `git log --oneline -5` together, put any in-flight feature whose batch ended without a record back in the queue (the next batch re-runs it from its branch), run the skill's per-tick check, continue with §6.

**The Head can't compact itself (L19).** A cron-fired `/compact` arrives as plain text and compacts nothing, so don't schedule one. Auto-compact fires at the `autoCompactWindow` setting (300k, L31), so `STATE.md` is current at the end of every turn and a compaction loses nothing. Keep the Head small too: every feature runs inside a batch (§6), so only its record reaches the Head (L33).

## 8. Usage gate

`get_usage` gives 5h % and weekly % plus `resetsAt`. `f` = average 5h % per merged feature (20% before the first).

| condition | action |
|---|---|
| weekly ≥ 90% | Wrap up (§10), no wake. |
| 5h % + 1.3 × `f` × 1 > 90% | **Pause:** no new batch; let nearly-done steps finish, stop the rest (§9). One-shot `CronCreate` at `resetsAt` + 7 min (off :00/:30), prompt `<skill> resume`. End the turn. |
| within 15 min of the deadline | No new batch; in-flight steps finish and merge if green, then wrap up. Overrunning the deadline is fine; stopping early is not. |
| otherwise | Next batch of k features: the largest k ≤ N with 5h % + 1.3 × `f` × k ≤ 90%. |

Two councils on one account share the 5h window; expect half the features each. One night used ~22 weekly points (L13).

## 9. If the limit hits anyway

In order, nothing else: `TaskStop` every agent (WIP is on their branches); `get_usage` and the §8 one-shot; in-flight branches into `STATE.md` and one 3-line note (limit hit, what merged, when it resumes).

## 10. Wrap-up

Never before the §8 deadline row (an empty queue or reached cap means refill, §6).

1. Full gate on a clean checkout of the final base branch.
2. Write `NIGHT-HANDOFF.md` in this order:
   - **Sprint review** (≤10 lines, for a stakeholder, no PR numbers or file names, L25): what we shipped, in player or user terms; what isn't finished and why; what needs you (a playtest, art, the top decisions); cost (PRs, $ or 5h windows, weekly % used).
   - **Decisions for you:** the 5 that matter most, ranked. The rest go in the appendix.
   - **Detail:** what merged (one line per PR), not done, the skill's sections, usage (5h windows, weekly start → end), council summary (rounds, sealed-pick matches, what the critique changed).
   - **Appendix:** remaining decisions and follow-ups.
3. `CronDelete` the tick. Archive nothing. Tell the user to run `/ckore-retro <session id>` from a fresh session, and to answer housekeeping (archiving PEN, etc.) there too: a reply here after hours idle re-writes the whole cache (about 5 USD).
