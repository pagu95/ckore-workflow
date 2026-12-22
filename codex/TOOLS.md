# Running the ckore skills in Codex

The skills and the rules above were written for Claude Code. In Codex, read them with this table. Where a skill and the table disagree, the table wins.

| The skill says | In Codex |
|---|---|
| Opus, `model: opus` | the strong model, `@STRONG@` |
| Sonnet, `model: sonnet` | the worker model, `@WORKER@` |
| `/ckore-<name>` | `$ckore-<name>` |
| a line with an exclamation mark before a command in backticks, "filled in by Claude Code when this skill loaded", "don't run these again" | nothing was filled in. Run those commands yourself first, then go on |
| `$ARGUMENTS` | what the user or the calling skill passed |
| `context: fork`, "runs in its own subagent" (`ckore-blast-radius`) | spawn `ckore-reviewer` with the skill's file path, the change or its worktree path, and the base branch. Relay its reply |
| Agent tool, subagent, "spawn" | a Codex subagent. A skill that says to spawn one is the request to delegate, so don't ask again |
| `subagent_type: helper`, Explore, `general-purpose` | the `helper` agent (worker model) |
| `helper` with `model: opus` (both `ckore-review` axes) | the `ckore-reviewer` agent (strong model) |
| `subagent_type: ckore-builder` | the `ckore-builder` agent |
| `ckore-builder` with `model: opus` | do that task in the main session on the strong model |
| Edit, Write | `apply_patch` |
| Read, Grep, Glob | shell reads and `rg` |
| `/clear`, "a new session" | `/new` |
| in-app browser, `mcp__Claude_Browser__*` | the browser tool this session has. With none, run the check with Playwright or say it wasn't checked |
| `update-config`, `~/.claude/settings.json` | `@CODEX_DIR@/config.toml` |

- **Shared files stay in `~/.claude/`**: `profiles/`, `handoffs/`, `proofs/`. Claude Code and Codex both use them, so a handoff written in one opens in the other. Skill files under `~/.claude/skills/` are the same files as `~/.agents/skills/`.
- **No transcript fallback.** `ckore-resume` and `ckore-handoff` can read a Claude session transcript when there is no handoff file. Codex's transcripts are different: work from the handoff file, git and the PR, and say so if there is no handoff.
- **Not available in Codex:** `ckore-retro`, `ckore-context-trim`, `ckore-nightwatch`, `ckore-night-council`. If one is asked for, say it runs in Claude Code only.
- **Test first is on you.** Claude Code's red-first guard isn't wired here: write the test and see it fail before the source edit.
- Token and dollar figures in the skills were measured on Claude. Don't quote them as Codex costs.
- Models: `@CODEX_DIR@/ckore-models.conf`. To change them, use `$ckore-codex-setup`. Workflow repo: `@REPO@`.
