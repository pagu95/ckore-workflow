# Profile: <name>

Copy this file to `~/.claude/profiles/<name>.md` and fill in what applies. Leave out a section if it doesn't apply. The workflow skills read the active profile for every project-specific fact. Keep it under 80 lines.

## Applies to
<!-- folder paths or git remotes that select this profile -->

## Branches and commits
<!-- base branch, commit message format, hook quirks (e.g. --no-verify), authorship rules -->

## Environments and ids
<!-- environment names (prod, staging…), databases, deploy targets; id kinds that get confused -->

## Prod data access
<!-- the only approved way to read prod data (agent, scripts); what never to do -->

## Repos and readers
<!-- sibling repos, apps and jobs that read the same data or payloads; dependency maps -->

## Data store risks
<!-- review checklist additions for this stack: injection forms, auth gates, hot tables with their rough size and peak traffic (with the date you looked), limits -->

## Browser support
<!-- default: Baseline Widely available (Modern Web Guidance). List only what differs: the WebView floor of a Capacitor or other wrapped app (minimum Android System WebView and iOS version), a newer feature the project accepts, and the team's convention card if there is one -->

## Risky areas
<!-- task kinds that get an extra spec check in `ckore-build` -->

## Project skills
<!-- repo skills the workflow hands off to: shared-lib changes, finishing a feature (if the repo keeps specs, the finish step sets the spec's status to "Built in #<PR> — the code is the source of truth"), context upkeep, knowledge base -->

## Acceptance proof
<!-- for `ckore-prove`. Targets: name, URL, start command or "deployed by the user" (the skill never deploys). Sign-in: the user signs in once with the runner's signin.mjs; saved to ~/.claude/proofs/.auth/<target>.json. Login path: the app's sign-in page path when it is on the app's own host (e.g. /admin/login), passed as PROOF_LOGIN_PATH, or "off-host". Cleanup: command for test data the specs create, or "none". Specs path: folder in the repo, or "none" (specs stay in the proof folder). Feature map: folder for the app's feature map and kept drivers, default ~/.claude/proofs/.map/<app>/; a repo folder only if the team should share it. `publish proof: yes|no` (yes = offer a private claude.ai page) -->

## Guardrails
<!-- mechanical mistakes worth a hook (input for `ckore-correct`) -->

## Nightwatch
<!-- for `ckore-nightwatch`, one block per repo. Gate commands (test, types, lint, build); T3 path globs (migrations, auth, CI, env, shared code); mock tenants and which real tenants are never touched; smoke test and health URL; neighbour repos that read this repo's data, and off-limits repos; limits (PR cap, CI minutes); backlog source and the night label; night denies (CLIs, `mcp__<server>` prefixes, protected branches, no-write folders). Leave it out and the skill runs its onboarding round and drafts it. -->

## Names
<!-- names to use exactly as written (for `ckore-unslop`) -->

## Test and build
<!-- per-area test commands; what "done" must run -->
