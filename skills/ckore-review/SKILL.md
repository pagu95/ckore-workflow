---
name: ckore-review
description: The one pre-PR review for a branch, covering Standards (repo rules, smells, security and data safety) and Spec (does it do what the ticket asked, and nothing more), in exactly two parallel subagents, plus how to act on review findings and an optional scored UI audit of a rendered page. Use when the user asks to review a branch, the diff or a PR, before opening a PR, or when responding to review comments. Replaces code-review, security-review and requesting-code-review run back to back.
shell: bash
allowed-tools: Bash(git branch --show-current) Bash(git symbolic-ref --short refs/remotes/origin/HEAD) Bash(git diff --shortstat origin/HEAD...HEAD) Bash(git diff --name-only origin/HEAD...HEAD)
---

# Review

Built on Matt Pocock's two-axis `code-review`, with parts of superpowers `requesting-code-review`, `receiving-code-review` and `verification-before-completion`, the built-in `security-review`, pstack's principles, one rule from DietrichGebert's ponytail, one check from Julius Brussee's caveman and the quiet-regression checks from Garry Tan's gstack. The front-end craft checks and the UI audit (step 6) come from a trial of pbakaus's impeccable, rewritten here. It has a fixed budget: **two subagents, one pass, a short report**. Don't spawn more agents, and don't re-run the review unless code changed since the last one.

**Profile.** Read the active profile in `~/.claude/profiles/`. Its sections "Branches and commits" and "Data store risks" fill in the specifics below. If no profile matches, use the project's CLAUDE.md.

## 1. Pin the diff

Filled in by Claude Code when this skill loaded (empty means the command failed):
- Branch: !`git branch --show-current 2>/dev/null || true`
- Remote default: !`git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null || true`
- Diff against it: !`git diff --shortstat origin/HEAD...HEAD 2>/dev/null || true`
- Every file it touches:
!`git diff --name-only origin/HEAD...HEAD 2>/dev/null || true`

These come from the folder this session started in. If the branch under review lives in another worktree, they describe the wrong checkout: run the commands below there instead.

- Base: the profile's base branch, or else the remote default above. Never assume `main`. If the user named a different base, use it.
- If the base is the remote default and the checkout is this one, the list above is the diff: don't run it again. Otherwise, before spawning anything, confirm the base resolves (`git rev-parse <base>`) and that `git diff --stat <base>...HEAD` isn't empty.

## 2. Gather the inputs (no agents yet)

- **Spec**: the ticket text or the agreed decisions from this conversation, the handoff file, or the ticket id in the branch or commits. If there's none, the Spec axis reports "no spec". If the spec or handoff has Scenarios (Acceptance proof: yes) and no folder matches `~/.claude/proofs/<ticket>-*`, remind the user once that `/ckore-prove` is available; never block on it.
- **Standards**: the root `CLAUDE.md` and every area `CLAUDE.md` on a path the diff touches, including their gotchas sections, plus the profile's "Data store risks".

## 3. Two subagents in parallel (one message, subagent_type: helper, model: opus, effort: high)

Spawn both as `helper`: they only read, grep and run git, and `helper` starts ~45k lighter than general-purpose (2026-12-18). Fall back to general-purpose if `helper` isn't an available type (run `install.sh`). Pass `effort: "high"` on both agents. Effort is the control for depth; don't add "be thorough" wording to the prompts.

Opus, because this is the last check before merge; one Opus pass per PR cost ~1–1.20 USD (2026-11-03, L11). Don't move either axis to Sonnet: in a 6-review trial a Sonnet shadow missed a logic or flow finding on both axes (L11). Start both descriptions with `[review-skill]` so `hooks/review_guard.py` lets them through. Fixes that come out of the review are mechanical: apply them inline or with a Sonnet agent. An overnight-council Hat (private overlay skills) that wrote or holds the spec does the Spec pass itself and spawns only the Standards agent (L21).

Add this to both prompts:

> Issue independent reads/greps/git commands together in one message; serialise only when a call needs the previous result. Under 300 words. Findings only, no praise, no summary of the diff. Report only findings you are over 80% sure are real; skip theoretical races, hardening ideas and style. Give each finding `file:line` and the exact scenario that breaks. When a finding depends on scale, say which load you assumed and where the repo states it. Last line: `model: <the exact model id your environment info gives you, or unknown>`.

**Standards agent.** Give it the diff command, the list of standards files, and this checklist. Repo rules always win over the heuristics.

- **Repo rules** (`repo-rule`). Any breach of a documented repo rule, with the file and the rule quoted (hard).
- **Security and data safety** (`security`, hard if real):
  - Injection: user-controlled input reaching queries or filters, in the forms the profile lists.
  - Missing auth, ownership or admin checks.
  - Secrets or PII in logs or in client code.
  - State writes without the expected status guard.
  - Unbounded queries or missing indexes, flagged only on hot tables or collections.
  - Non-idempotent job or webhook handlers, flagged only where the handler really retries.
  - Everything else listed in the profile's "Data store risks".
- **Tests** (`tautological-test`). Tautological tests, where the expected value is computed the same way the code computes it.
- **Quiet regressions** (`quiet-regression`, hard if real), from gstack's pre-landing checklist. Check these against the diff and its callers before reporting no findings on a non-trivial diff:
  - empty and special values: `null`, `undefined`, `None`, `0` or `""` now treated as falsy where they weren't before
  - shared state: globals or env the change mutates, or a default option or argument it changes
  - order: a side effect, callback or hook that no longer fires, or fires in a different order, around an early return or a throw
  - guards: an existing condition widened or narrowed beyond what the task needs
- **Modern web** (`legacy-web`), only when the diff touches UI, CSS or client JS. Judge by the guides the spec names (`npx -y modern-web-guidance@latest retrieve "<ids>"`; no ids: `search "<2–5 word capability>"` first) and the profile's "Browser support" (default: Baseline Widely available); label these "possible" unless a repo rule makes them hard:
  - a legacy pattern a guide covers
  - a feature that isn't Widely available, used without the guide's fallback
  - a native element (`<dialog>`, popover, `<details>`) re-implemented by hand
  - Optional: `npx -y modern-web-guidance@latest legacy-scan <file> --json` on each changed frontend file, never the whole repo. A scan finding is a claim: report it only when its `keepWhen`/`dropWhen` rubric and the surrounding code agree.
- **Motion** (`ui-motion`), only when the diff animates something (a `transition`, `@keyframes`, `@starting-style`, or a menu or overlay that opens and closes): the checks in the `ckore-motion` skill's step 5 (`~/.claude/skills/ckore-motion/SKILL.md`), labelled "possible" unless a rule is plainly broken.
- **Front-end craft** (`ui-craft`), only when the diff changes markup or CSS. A brand rule or the spec overrides any line here.
  - Contrast is computed, never judged by eye. For each text and background pair the diff sets, work out the WCAG ratio from the CSS values. Include button text, placeholders, small labels and the lightest stop of any gradient behind text. Below 4.5:1 for body text, or 3:1 for large text and control borders, is hard.
  - Every field a user types in or picks from has a visible label tied to it, by `<label>` or `aria-labelledby`. A placeholder is not a label (hard).
  - A message that appears after submit, error or success, sits in a `role="status"` or `aria-live` region, so a screen reader announces it. `aria-describedby` alone doesn't announce it (hard).
  - The page has one `<main>` (possible).
  - Template patterns (possible): a small-caps label above every heading, gradient-filled headline text, emoji used as icons, 01/02/03 step numbers, a grid of same-size icon cards, a coloured side bar on a callout.
  - Sample data in a mockup or chart says it is sample data (possible).
- **Smells.** Always label these "possible X", never as hard violations:
  - duplicated logic (`duplicated-logic`)
  - speculative generality, plus validators, guards or parsers beyond what the spec needs (`speculative-generality`)
  - validation repeated deep inside the code when it belongs at the API or job boundary (`deep-validation`)
  - wrappers with one caller, and pass-through layers that repeat the same arguments (`pass-through`)
  - the same status if-cascade at several sites (`status-cascade`)
  - the same fields always travelling together (`data-clump`)
  - mysterious names (`mysterious-name`)
  - shotgun surgery (`shotgun-surgery`)
  - raw strings standing in for ids and statuses (`raw-string-id`)
  - comments that narrate what the code does, or claim a constraint ("do not change") with no test or type behind it; keep only a non-obvious why (from poteto's `no-comments`) (`narrating-comment`)
  - a workaround the diff justifies instead of fixing its cause: a comment explaining why the quick fix is fine; a new lint or type suppression (`eslint-disable`, `@ts-ignore`, `# noqa`, `# type: ignore`); or a timer, retry or sleep (`setTimeout`, `requestAnimationFrame`) that hides an ordering problem. Name the cause the fix should address. A comment sitting on a workaround is reported under this id, not `narrating-comment`. Not a finding: a suppression with a rule code that repeats an existing repo pattern, such as `# noqa: E402` after a `sys.path` insert. If the same workaround shows up again, it's a `ckore-correct` candidate (from poteto's talk "All Code Is Slop (Except Mine)") (`justified-workaround`)

**Spec agent.** Give it the diff command, the spec, and the untracked files from `git status --short`: notes an agent writes are often never committed, so the diff alone misses them. It reports:
- missing or partial requirements
- behaviour that wasn't asked for (scope creep, which flags larger-than-needed fixes), including new markdown, docs or notes files the task didn't ask for
- requirements implemented wrongly

It quotes the spec line for each. It also flags, in a separate line, any place the spec itself looks wrong or misses a case.

## 4. Verify, then report in chat (≤250 words total)

A subagent's report is a claim. Open each `file:line` it cites and confirm it before it goes into your report. Drop any finding you can't confirm. "No findings" is a claim too: before you report zero findings on either axis for a non-trivial diff, check one thing that answer rests on with a targeted read or grep (adapted from caveman).

```
## Standards — N findings (worst: …)
- [hard] file:line — rule — scenario — fix
- [judgement] possible <smell> — file:line
## Spec — N findings (worst: …)
- …
Merge danger: <two-way|one-way> / <local|shared: readers> / <skim|read it all>
```

Then log every Standards finding for `ckore-retro --smells`, the ones you dropped too: append one line per finding to `~/.claude/retro/smells.jsonl` (create the folder if needed), `{"date": "<YYYY-MM-DD>", "repo": "<repo folder name>", "branch": "<branch>", "smell": "<id from the checklist>", "kind": "hard|judgement", "outcome": "confirmed|dropped", "reason": "<dropped only: what you checked that refutes it, ≤15 words>", "file": "<repo-relative path, no :line>", "model": "<id from the Standards agent's last line>", "effort": "<the effort you passed>"}` (L32); a finding in several files logs one line per file. Write one JSON object per line, each ending in a newline. The file is machine-local; never copy it into a repo. Skip the log when re-reviewing the same unchanged diff.

Keep the two axes separate and don't rerank across them. Leave out empty sections and anything a linter already enforces. Don't post the review on the PR.

**Merge danger** is the last line of every report, decided by you, not a subagent. Take the door and readers from `ckore-blast-radius` if it ran. Otherwise read them off the diff: a migration, a deleted field, a message sent, or a status the old code can't read is one-way. Write "read it all" for one-way or shared, otherwise "skim". The line goes first in the PR body, and `hooks/pr_body_guard.py` blocks `gh pr create` without it.

## 5. Acting on findings (ours or a human reviewer's)

- **Clear up first.** If any finding is unclear, ask about it before fixing any of them.
- **Check real usage.** Before building something a finding asks for, grep for how the code is actually used. If nothing calls it, the answer is "remove it" or "skip", not "build it properly".
- **Push back with evidence** when a finding is wrong.
- **Log what you skip.** When a confirmed Standards finding from our review isn't fixed (the user declined it, or it proved wrong), append each of its log lines again (one per file, same repo, branch, smell and file) with `"outcome": "skipped"` and the `reason`. One that is only postponed is not skipped.
- **Fix one at a time:** blocking first, simple next, complex last. Test after each one.
- **Keep replies short.** No "You're right!" and no thanks; state the fix in one line. On GitHub, reply inside the comment thread, not as a new top-level comment.

## 6. Optional UI audit

Run it when the user asks, or offer it once when the branch adds a public page. It checks the rendered page, which the diff review can't see. Do it yourself after step 4, not as a third agent. Open the page in the browser pane at 375 px and 1440 px wide and look at every screenshot.

Score five dimensions from 0 (broken) to 4 (nothing to fix):

1. Accessibility: the `ui-craft` checks above, plus keyboard focus you can see and touch targets of at least 24 px.
2. Performance: font weights and files loaded, image sizes, effects that repaint the whole page on scroll.
3. Theming: colours and spacing come from tokens, not hard-coded values.
4. Responsive: no sideways scroll at 375 px, and nothing fixed-size pushes the content below the first screen.
5. Integrity: remove the product name and copy. Could the page belong to any product in its category? If yes, the integrity verdict is fail and the dimension scores 1 or less.

Also scan for AI slop. Each line lists the signs of one group, with the fix where it isn't obvious; report hits as P2. Adapted from unslop by Damir Sokolovsky (@heydamir), CC BY 4.0, https://github.com/heydamir/unslop.

- Surfaces and colour: gradient backgrounds, buttons or text; coloured glows; blurred blobs; neon borders; five tints of one hue for text; everything highlighted. Fix: one neutral surface, hairline at 6–10% opacity, one accent used once or twice.
- Type: weight 800–900 headings; uppercase tracked labels; many sizes and weights; mixed number formats; negative tracking on small text; italic for emphasis. Fix: weight 400–500, sentence case, tabular figures.
- Icons: emoji as icons, status or pill decoration; a ✨ for AI; icons in mixed sizes and strokes. Fix: one line-icon set, one size and stroke, or nothing.
- Spacing: values off the 4px scale; rows of unequal height; groups closer to neighbours than to their own items; uneven padding in sibling cards.
- Copy: greeting headlines ("Welcome back! 👋"); exclamation marks; a change with no reference ("+12%!!"); hype words (supercharge, seamless, unlock); fake data (a revenue of "123,456 USD"). Fix: say what it does, "+12% vs last month".
- Components: glowing pills and "New ✨" badges; every element a full pill; rainbow or glowing chart bars; sparklines on every stat card; equal cards with the same chart; a gradient logo tile. Fix: radius by size, one main chart, compact stats.
- Motion: pulse or ping on static things, `transition-all`, bouncy springs, cards flying in on load, parallax, animated width or height (`ckore-motion` has the values).

Rank each finding by what it costs a user. P0 means someone can't complete the page's main task. P1 is a WCAG A or AA failure, or a broken flow. P2 is a template pattern or a degraded experience. P3 is polish.

```
UI audit — NN/20 (integrity: pass|fail)
| Dimension | Score | Worst finding |
- [P1] file:line — what fails, with the measured value — fix
```

Fix P0 and P1 on this branch. List P2 and P3 for the user to choose.
