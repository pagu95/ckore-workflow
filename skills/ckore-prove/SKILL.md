---
name: ckore-prove
description: Optional. Prove a finished change works by running its scenarios in a real browser and recording screenshots, a trace and a video, then writing a proof page and a PR paragraph. Use when the user says "prove it", "show me it works", "/ckore-prove", or wants evidence for a PR or ticket. Costs about 60–150k tokens (~1–4 USD) for 3–5 scenarios; re-runs are cheap.
argument-hint: "[ticket] [target]"
---

# Prove

Runs the change's scenarios in a browser, one `step()` per Given/When/Then line, and records what happened. A second, fresh agent (the checker) reads the screenshots and says which steps the evidence actually shows. Optional, never a gate: nobody has to prove anything to finish or merge.

Overall verdict is one of **Proven**, **Not proven** or **Not checked**. A step that failed or that the checker could not prove is never shown as a tick.

Privacy: screenshots that you or the checker read are sent to Anthropic. Recordings and traces stay on disk. Traces, videos and `report\` hold the signed-in session's cookies: never share them, only `proof.html` and `pr-proof.md`.

**Profile.** Read the active profile's `## Acceptance proof`: targets, start commands, URLs, whether specs go into the repo, `Feature map`, `publish proof`, and a cleanup step. If there is none, take what you need from the project's CLAUDE.md and ask for the rest.

Paths: the skill is at `%USERPROFILE%\.claude\skills\ckore-prove`, the runner at `%USERPROFILE%\.claude\proofs\.runner`, sign-in files at `%USERPROFILE%\.claude\proofs\.auth\<target>.json`, and each proof at `%USERPROFILE%\.claude\proofs\<ticket>-<YYYY-MM-DD>\`.

**Feature map.** The app's user-facing features, kept so scenarios and specs aren't redrafted every run. It lives at the profile's `Feature map: <path>`, else `%USERPROFILE%\.claude\proofs\.map\<app>\`. It goes into a repo only when the profile names a repo path. The folder holds `README.md` (one line per feature: name, how a user reaches it), one `<feature>.md` per feature and `drivers\<feature>.spec.ts`. A driver holds one `test()` per kept scenario, titled with the scenario's Given line. A feature file has these sections:

```
# <Feature name>
## How to get to it    clicks or URL from a signed-in start, in the user's words ("Admin sidebar → Menu")
## Code                one path glob per line (`src/app/admin/menu/**`); ** crosses folders, * doesn't
## Scenarios           Given/When/Then lines that proved it
## Driver              `drivers/<feature>.spec.ts`
## Gotchas             what tripped a spec (re-sorts after save, toast covers the button)
```

Only step 10 writes to the map. Nobody maps the whole app up front.

## 1. Scenarios

Take the scenarios from the `## Scenarios` section of the handoff (the spec). With no spec, draft 3–5 from what the change does, in Given/When/Then lines. If the map folder exists, run `python "$env:USERPROFILE\.claude\skills\ckore-prove\featuremap.py" "<map dir>" --base origin/<base branch>` from the repo. It lists the features whose `Code` globs the change touches, with their scenario count and driver. Offer their kept scenarios as optional regression lines, marked as such, below the change's own. Then ask:

> Still valid, or tweak first? Costs about 60–150k tokens (~1–4 USD) for 3–5 scenarios; re-runs are cheap.

Don't go on without an answer. If the user declines, stop; the verdict is Not checked.

## 2. Target

Pick the target from the profile's `## Acceptance proof`; ask if there are several. A target is either a local server (start command plus URL) or a deployed environment (URL). Start a local server in the background and stop it at the end. The skill never deploys: if the change isn't on the target yet, say so and stop.

## 3. Runner and sign-in

- If `%USERPROFILE%\.claude\proofs\.runner` is missing, run `powershell -NoProfile -File "$env:USERPROFILE\.claude\skills\ckore-prove\runner\setup.ps1"`.
- If the target needs a login and its auth file is missing, or the last run printed `PROOF_SIGNIN_NEEDED`, run `node signin.mjs <target> <login url>` from the runner dir (with `PROOF_LOGIN_PATH` set if the profile names one). A visible Chrome opens and the user signs in there. The window closes by itself once it is back on the app off the login page; the user can also close it. It is a fresh Chrome profile: the user's own profile can't be automated, so Google sign-in starts from a signed-out Google. Claude never types a password, a code or a token.

## 4. Specs

Write one spec per scenario into `<proof dir>\specs`. Import `test`, `expect`, `step`, `proofName`, `recordCreated` and `measure` from `'proof-kit'`. Specs live outside the runner, so before running write `<proof dir>\tsconfig.json` with `{"compilerOptions": {"baseUrl": ".", "paths": {"proof-kit": ["<runner dir>/proof-kit.ts"]}}}` (forward slashes in the path).

- A scenario from a mapped feature with a driver starts from that scenario's `test()`, copied from the driver into its spec. Read the feature's `How to get to it` and `Gotchas`, then edit only the steps the change alters. Write scenarios that have no kept test from scratch.
- One `step("Given/When/Then line", async () => { ... })` per line of the scenario, worded as in the scenario. The kit takes a screenshot titled `screenshot: <title>` after each step.
- For a Then line about a computed value (padding, size, count) call `await measure(label, value)` inside the step: a screenshot can't show it.
- The screenshot is of the viewport where the step leaves the page: scroll the thing being proven into view. Use `step(title, fn, { fullPage: true })` only when the whole page is the point.
- Name test data with `proofName(label)` (`proof-<YYYYMMDD>-<label>`) and call `await recordCreated(kind, name)` (it is async) for everything created.
- A step must assert something the user would look at, not only click.
- Specs go into the project repo only when the profile names a path; otherwise they stay in the proof dir. A repo copy imports `'proof-kit'`, which the project can't resolve, so it is a reference copy, not part of the project's own test run.

## 5. Run

In the background, from the runner dir: `npx playwright test` with env `PROOF_DIR`, `PROOF_BASE_URL` and `PROOF_AUTH` set (PowerShell: `$env:PROOF_DIR = "..."` first). If the app signs in on its own host, also set `PROOF_LOGIN_PATH` to the profile's login path (e.g. `/admin/login`); without it an expired session shows up as a selector timeout, not `PROOF_SIGNIN_NEEDED`. With it, a step that fails while on the login page reports `PROOF_SIGNIN_NEEDED`. Specs that open the login page on purpose still pass. If such a spec fails, read its trace before asking the user to sign in again. Retries are 0. Don't pass `--reporter` on the command line: it replaces the config's reporters, so `results.json` and `report\` aren't written.

- A spec error (bad selector, wrong wording, timing): fix the spec and re-run.
- `PROOF_SIGNIN_NEEDED`: back to step 3.
- An app bug (the app does the wrong thing): stop, don't bend the spec to pass, and report it to the user with the failing step and screenshot.

## 6. Check

Write `meta.json` in the proof dir: `{ticket, commit, target, base_url, date, page_url?}`. Spawn the checker: a Sonnet subagent whose brief is `checker.md` in this skill's folder, given only the approved scenarios and the proof folder path. It writes `verdict.json`. Don't pass it your notes or the source.

## 7. Summarise

Run `python "$env:USERPROFILE\.claude\skills\ckore-prove\summarize.py" "<proof dir>"`. It writes `proof.html` and `pr-proof.md` in the proof dir. Open `<proof dir>\proof.html` for the user (`Start-Process`). It is the main view: the verdict badge, the counts and a checklist per scenario, with each step's checker note, measured values and a screenshot thumbnail that opens full size. In chat, give the verdict and every step that is not proven, with the checker's note. `proof.html` links the Playwright report (`report\index.html`, with trace and video), which stays local because it holds the session's cookies. `proof.html` and `pr-proof.md` are the cookie-free files for sharing.

The folder holds `proof.html`, `report\` (Playwright HTML report), a trace and video per scenario, `results.json`, `meta.json`, `verdict.json` and `pr-proof.md`.

## 8. Publish (only if the profile says `publish proof: yes`)

Offer a private claude.ai page of the proof. Never change its sharing. Put its link in `meta.json` as `page_url` and run `summarize.py` again so `pr-proof.md` carries it.

## 9. Test data

List what `recordCreated` logged. If the profile names a cleanup step, offer it. Never clean up by yourself. Stop any server you started.

## 10. Feature map

Only when the verdict is **Proven**. After Not proven or Not checked, the map stays as it was. If the map folder doesn't exist yet, ask once ("Keep these as the start of a feature map for <app>?") and create it only on yes. For each feature the run proved:

- Add or update its `<feature>.md` and its line in `README.md`. Merge its scenarios with the ones already there and keep both. Set `Code` to globs that cover the changed files for this feature, not the whole repo.
- Put each proven scenario's `test()` into `drivers\<feature>.spec.ts`. Replace a test with the same title and keep the others. A test that needed a spec fix in step 5 (stale selector, timing) is saved in its fixed form, and the cause goes into `Gotchas` in one line.
- A kept scenario the user dropped in step 1 because the change made it obsolete is removed, both its lines and its test.
- Name test data with `proofName` only. A driver holds no URLs with tenant ids, tokens or cookies. The target comes from `PROOF_BASE_URL`.

Say in one line what changed in the map.
