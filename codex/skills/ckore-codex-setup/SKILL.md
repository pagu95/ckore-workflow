---
name: ckore-codex-setup
description: Show which Codex models the ckore workflow skills expect, and change that mapping when the user wants different ones. Use on first use in Codex (when AGENTS.md says the model mapping isn't confirmed), for "$ckore-codex-setup", "which models do the skills use", "use a different model for the workers", or when a spawned agent fails because its model isn't available.
---

# Codex setup

The skills were written for two Claude models. In Codex those names mean two roles, and the user decides which model fills each. The mapping is `ckore-models.conf` in Codex's home folder, normally `~/.codex`; the claude-workflow block in the global `AGENTS.md` gives its full path. The installer never overwrites it.

## Show the mapping

Read the file and show this, with the values it holds:

```
The ckore skills expect these models:
- strong (planning, review): <strong>
- worker (building one task, searches): <worker>
Want something different? Tell me which, and I'll change the mapping.
```

Then carry on with what the user asked for. Don't wait for an answer.

## Change or confirm it

1. When the user names a model, check it against the ones Codex offers here (`/model` lists them). If it isn't there, say so and ask; don't guess an id.
2. Edit only the `strong=` or `worker=` line. Set `confirmed=yes`, also when the user says the mapping is fine as it is.
3. Apply it by re-running the installer from the workflow repo that the same block names: `bash "<repo>/install.sh" --codex`. It rewrites the custom agents and the marked block in `AGENTS.md`. On Windows use Git Bash, not WSL's `bash`; from PowerShell: `& "C:\Program Files\Git\bin\bash.exe" "<repo>/install.sh" --codex`. It writes outside the project, so Codex may ask the user for approval. If it can't run here, give the user the command.
4. Say what changed, and that a new Codex session picks it up.

The main session's own model is not part of the mapping: the user picks that with `/model`. For `ckore-design`, `ckore-build` and `ckore-review`, suggest the strong one.
