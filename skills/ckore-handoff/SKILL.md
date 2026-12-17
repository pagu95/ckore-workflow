---
name: ckore-handoff
description: Decide what to do at a phase boundary (continue, /clear, handoff, subagent or /compact), and when a handoff is right, compress the session into a short handoff file so the next phase starts fresh. With `--from <transcript or session id>`, a new session writes the handoff from an idle session's transcript, so its expired cache is never re-written. Use for /ckore-handoff, when the user says "we're done with that", at the end of design or a long investigation, once the session has compacted, or when the context guard says the cache has expired.
argument-hint: "What will the next session do? | --from <transcript.jsonl or session id>"
disable-model-invocation: true
---

# Handoff

Built on Matt Pocock's `handoff` and the phase-boundary tree in his `ask-matt`, with pstack's `show-me-your-work` and context-window principles. Long sessions compact several times, and every later call re-reads all of it.

## 0. Warm or cold

The prompt cache lives 1 hour, per exact prefix, not per session. Any turn after an hour idle (this skill included) re-writes the whole context at the cache-write price, about 20× what a warm turn reads it for (L7).

- **The argument starts with `--from`:** you are a new session handing off an idle one. Go to §3.
- **Otherwise** run here, from §1. Handing off at the phase end, before a break, is the cheap path. The skill can't stop a cold rewrite, since this turn is it: `hooks/context_guard.py` holds a plain `/ckore-handoff` after an hour idle and prints the `--from` command for a new session. If the user sent it again anyway, the rewrite is paid; carry on here.

## 1. Phase-boundary check (first yes wins)

1. **Continue here** if the next phase needs this one's reasoning as its main source (`ckore-design` → `ckore-build` usually does) **and** the context is under ~250k tokens.
2. **/clear** if nothing from this session is needed later.
3. **Handoff file** if the work moves to another repo, worktree or person, if a side task forks off mid-phase, or if the context is past ~250k tokens. Every session starts near 100k of fixed context, so 250k is about 150k of real work.
4. **Subagent** if the next piece can run unattended and only its conclusion matters, such as `ckore-review` or a prod lookup.
5. **/compact** with an explicit instruction about what to keep, as a last resort. Never compact mid-phase.

Tell the user which one applies in one line. Write the file only for case 3, or when the user asks.

## 2. The file

Write `~/.claude/handoffs/<TICKET-or-topic>-<YYYY-MM-DD>.md`, **≤60 lines**:

```
# <ticket> — <one-line goal>
Next session: <one phase, one concern — from the argument>
Repo / worktree / branch: <absolute path, branch, base>
Profile: <name of the active profile, or none>
Environment + ids pinned: <env, DB, ids with their kind — verified? y/n>
Expected end state / done when: <verbatim from the user>
Decisions (settled): <≤8 bullets, each ending with its evidence: commit, file:line or query>
Rejected (and why): <≤4 bullets — so they aren't re-proposed>
Motion: <the design's `Motion:` line from `ckore-motion` step 1, copied verbatim; "none" when nothing animates>
## Scenarios (optional)
<Given/When/Then list for `ckore-prove`, or "none">
Verified: <command run → result quoted>
Not verified / open: <…>
Next step: <the first concrete action>
Artifacts: <plan/spec paths, PR URLs, commits — link, don't copy>
Suggested skills: <e.g. ckore-build, ckore-tdd, ckore-blast-radius, ckore-review>
```

Rules:
- **One phase, one concern.** If "Next step" touches more than about 8 files or two concerns, write two handoffs.
- **Verified means run.** Only "Verified" may hold claims backed by a command, and each one quotes the result. Everything else goes under "Not verified".
- **Append corrections.** When something changes later, add a line that supersedes the old one instead of rewriting history.
- **Link, don't copy.** Point to plans, PRs and diffs instead of pasting them. Redact tokens and customer PII.
- **End your reply** with the one-line prompt for the next session: `/ckore-resume ~/.claude/handoffs/<file>` (or `/ckore-build <file>` when the size gate said big). `ckore-resume` re-checks the file against live state before continuing.

## 3. From a transcript (`--from`)

You are a new session, and the work you are handing off happened in another one whose cache has expired.

1. Run `python -I "$env:USERPROFILE\.claude\skills\ckore-handoff\extract.py" "<path or id>" "<scratchpad>\transcript.md"`; it writes the file as UTF-8 (a `>` redirect in Windows PowerShell garbles non-ASCII text). It keeps the user's and assistant's text, one line per tool call and any compaction summaries, and drops tool output, thinking and reminders: a 4.4 MB transcript came to 49 KB (2026-12-17).
2. Read it here when it is under ~150 KB. Over that, give the file to a **Sonnet subagent** that returns only the handoff fields from §2; the raw text stays in the subagent.
3. Check the claims it makes against live state before writing them as verified: the repo, branch and worktree from its header, `git status -sb`, `git log --oneline -5`, and any PR it names. The transcript says what was run, not what is true now.
4. Write the file as in §2, and add `Source: <transcript path>` under the title.
5. Carry on in this session from "Next step" with the suggested skill. Its context is small, so a separate `/ckore-resume` session would only pay startup again. If the user wants the next phase elsewhere (another repo, a `/ckore-build` session), end with that prompt as in §2.
