# ckore-workflow

A set of skills, hooks and a global `CLAUDE.md` for Claude Code, which I use every day to design, build, review and hand off work. Most of the skills can also be installed for [OpenAI Codex](#codex). Every rule came from a measured session: what it cost, what went wrong, and the change that fixed it. The flow is in [WORKFLOW.md](WORKFLOW.md).

It works in the Claude Code CLI and the desktop app.

| Skill | Use |
|---|---|
| `ckore-guide` | New here? `/ckore-guide <skill>` gives a short usage card for any skill, or picks one from your situation |
| `ckore-design` | Start of any feature. Question rounds, 2–3 approaches, a short spec and a size gate |
| `ckore-build` | Big features in a fresh session. Opus orchestrator, Sonnet workers |
| `ckore-diagnose` | Bugs and incidents. Pin env and ids, build a red loop, then the smallest fix |
| `ckore-explain` | Read-only answers: how it works, why it's built this way, where a change belongs |
| `ckore-map` | Chart work too big for one session as a GitHub map of decision tickets, settled one ticket per session |
| `ckore-watch` | Understand a video (YouTube, reels, meeting recordings): Whisper transcript plus screenshots, then discuss, steps, action items or a skill draft |
| `ckore-prototype` | Settle a design fork by building a throwaway sketch and observing it |
| `ckore-motion` | Menus, drawers, overlays and transitions: a pattern catalogue plus rules and gotchas, used by design, build and review |
| `ckore-refactor` | Behaviour-preserving reshapes, pinned by a test before and proven after |
| `ckore-tdd` | Test-first rules used by every implementation path |
| `ckore-review` | One pre-PR review: two agents (Standards, Spec), one pass |
| `ckore-blast-radius` | What a change breaks outside the diff, with the safety fact proven |
| `ckore-handoff` | Phase-boundary check, plus a short handoff file when needed |
| `ckore-resume` | Pick up after a break or a handoff: reconcile the trail with live state, one next action |
| `ckore-correct` | Turns repeated corrections into hooks, tests or lints |
| `ckore-retro` | Measures real session cost (subagents included, dated prices) and counts what went wrong (undone work, review-fix commits, hook blocks, failed tool calls), finds patterns across sessions, tracks lessons in `~/.claude/retro/LESSONS.md` |
| `ckore-prove` | Optional proof a change works: Playwright scenarios with screenshots, trace and video, then proof.html and a PR paragraph |
| `ckore-unslop` | Short, plain text for PRs, commits and proposals |
| `ckore-context-trim` | Measures what a session loads before any work, sorts it by real usage, trims per repo and asks before account-wide changes |
| `ckore-nightwatch` | Unattended overnight work on a repo: a short evening round, then agents build, review and merge approved changes while you sleep, behind the night guard |
| `ckore-night-council` | The council core the night skills share (`CORE.md`, `batch.js`): roles, briefs, gates and the batch runner. Not typed directly |
| `ckore-clean-worktrees` | Frees disk: one script removes provably safe leftover worktrees across all repos, then one table and one question for the rest |

Every skill is named `ckore-<name>`, so none clashes with a Claude Code built-in (Claude Code has its own resume and design commands) or with another plugin's skill.

## Requirements

- Claude Code
- Python 3.9+ for the hooks and the cost scripts
- bash. On Windows use Git Bash, with Developer Mode on so it can make real symlinks
- node, for `ckore-design`'s browser mockups and for Modern Web Guidance (`npx`)

One plugin is used for frontend work: [Modern Web Guidance](#modern-web-guidance). The installer adds it.
This repo's own `.claude/settings.json` turns it and the Vercel plugin off, for sessions in this repo only:
neither plugin's skills were ever called here (`ckore-context-trim`, 2026-12-18), and together their listings
cost ~2k tokens at every session start. The skills here call the guidance CLI through `npx`, so nothing depends on the plugin.

## Install

```bash
git clone https://github.com/pagu95/ckore-workflow.git
ckore-workflow/install.sh
```

Installed it when the repo was called `claude-workflow`? Run `git pull` in that folder instead of cloning again. If you do move to a new clone, delete the old `@.../claude-workflow/CLAUDE.md` line from `~/.claude/CLAUDE.md`, or the rules load twice.

The installer:
- links each skill into `~/.claude/skills/`, so a `git pull` updates them. Re-run it after a pull that adds, renames or removes a skill: it also removes the links it left for skills that no longer exist.
- adds `@<clone>/CLAUDE.md` to the top of `~/.claude/CLAUDE.md`. Your own rules stay below that line. It never overwrites the file.
- installs the Modern Web Guidance plugin if it's missing. Without a network or the `claude` CLI it prints the command and carries on.
- leaves hooks alone. They are opt-in: see [hooks/README.md](hooks/README.md) for each one and the settings snippet that turns it on.

## First run

1. Copy [profiles/TEMPLATE.md](profiles/TEMPLATE.md) to `~/.claude/profiles/<project>.md` and fill in what applies: environments, prod data access, base branch, commit format, sibling repos, risky areas. The skills read project facts from there, never from their own text.
2. In a project, run `/ckore-guide` to see what each skill is for, or describe the task and let `CLAUDE.md`'s routing pick one.
3. Besides the root `CLAUDE.md`, the skills read one `CLAUDE.md` per domain area, in the folder that holds that area's code. It lists the area's gotchas and its name pairs, each pairing the product's word with the word the code uses. You don't need to write these files up front, because `ckore-design` and `ckore-diagnose` add lines as you work. The area files replace a separate glossary file.

## Codex

```bash
ckore-workflow/install.sh --codex
```

This does the normal install, then sets up the same skills for OpenAI Codex. Both tools share the skill files, profiles and handoffs, so you can write a handoff in one and pick it up in the other. In Codex, start a skill with `$ckore-<name>`.

- **Models.** The skills name Claude models. `~/.codex/ckore-models.conf` says which Codex model stands in for each: `strong` for planning and review, `worker` for building and searches. On first use Codex shows you the mapping. To change it, ask, or run `$ckore-codex-setup`. The installer creates this file once and never overwrites it.
- **`~/.codex/AGENTS.md`.** Codex can't import a file, so the installer copies this repo's `CLAUDE.md` and a [Claude-to-Codex table](codex/TOOLS.md) into a marked block. Your own text around the block stays. Re-run the installer after a pull to refresh it.
- **`~/.codex/agents/`.** Three custom agents: `helper`, `ckore-builder` and `ckore-reviewer`. An agent of yours with the same name is kept.
- **`~/.codex/config.toml`.** Never edited. The installer prints the lines to add.
- **Not in Codex:** `ckore-retro`, `ckore-context-trim`, `ckore-nightwatch` and `ckore-night-council`, which are built on Claude Code's transcripts and agents. Hooks are opt-in, and only [`git_guard`](hooks/README.md) is written up for Codex.

The Codex setup follows OpenAI's docs as of 2026-12-22 and hasn't been run in a live Codex session yet.

## Modern Web Guidance

[Modern Web Guidance](https://developer.chrome.com/docs/modern-web-guidance) is Chrome's agent skill (npm `modern-web-guidance`, Apache-2.0, maintained with Edge, Firefox and MDN): current, compat-annotated guides for HTML, CSS and client JS. For frontend work `ckore-design` searches it before proposing approaches and records the guide ids in the spec, `ckore-tdd` and every `ckore-build` worker retrieve those guides before coding, and `ckore-review` checks the diff against them. The browser policy is Baseline Widely available unless the profile's "Browser support" says otherwise. It isn't used for SQL, API handlers, CI or config.

The skills call the CLI through `npx`, so they work without the plugin too. To stop the permission prompts, allow exactly that command in `~/.claude/settings.json`:

```json
{ "permissions": { "allow": [
  "Bash(npx -y modern-web-guidance@latest *)",
  "PowerShell(npx -y modern-web-guidance@latest *)"
] } }
```

Never allow a bare `npx *`: it would run any package from the registry without asking.

## Your private overlay

Profiles for real projects, your lessons ledger and any skills you don't want to share belong in a private repo of your own, not in a fork of this one:

```
my-overlay/
  profiles/<project>.md
  ledger/LESSONS.md       # your ckore-retro ledger
  skills/ckore-<name>/    # private skills
```

`install.sh --overlay ~/my-overlay` links those too. The ledger is linked to `~/.claude/retro/LESSONS.md`. Without an overlay, `ckore-retro` starts a ledger from `skills/ckore-retro/LESSONS.template.md`.

A real file already in `~/.claude/profiles/` or at `~/.claude/retro/LESSONS.md` is replaced by a link only when it is identical to the overlay's copy. To switch existing files over, copy each one into the overlay, commit there, then re-run the install. Any file that still differs is kept and named in the output, so a newer local edit is never lost.

`install.sh --overlay` also records the overlay path in `~/.claude/claude-workflow-overlay`. If the overlay holds a `leak-denylist.txt` (one regex per line) and optionally a `leak-allowlist.txt` (`<file>:<text>` per line), `tests/test_leak_denylist.py` fails when a denied name appears in this repo. Use it before every push of a fork.

## Numbers and `(Ln)` tags

Costs and counts in the skills, `CLAUDE.md` and the hooks README were measured on my own sessions, with the date they were taken. Treat them as an order of magnitude, not a promise. An `(Ln)` tag cites a lesson in my private ledger; the rule next to it is the part that matters.

## Tests

```bash
python -I tests/run_all.py                   # every test file, several at a time (~1.5 min on Windows)
python -I -m unittest discover hooks         # one folder
node --test skills/ckore-night-council/test_batch.mjs
```

To run them before every push, turn the hook on once per clone. It covers the clone's worktrees too, once their branch contains `.githooks/`:

```bash
git config core.hooksPath .githooks
```

A failing test stops the push. The slow installer tests run only when the push changes `install.sh`, `codex/`, those tests or the runner. `git push --no-verify` skips the hook once. GitHub runs every test file on Linux for each PR and each push to `main` (`.github/workflows/tests.yml`), except the leak check, which needs the private overlay and so runs only locally.

## Credits and licence

Adapted from [poteto's pstack](https://github.com/cursor/plugins/tree/main/pstack), [Matt Pocock's skills](https://github.com/mattpocock/skills), [superpowers](https://github.com/obra/superpowers), [DietrichGebert's ponytail](https://github.com/dietrichgebert/ponytail), [Garry Tan's gstack](https://github.com/garrytan/gstack), [the Karpathy guidelines](https://github.com/multica-ai/andrej-karpathy-skills) and [mankidev's antialgorithm](https://github.com/mankidev/antialgorithm); each skill names what it is built on. Their notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MIT, see [LICENSE](LICENSE).
