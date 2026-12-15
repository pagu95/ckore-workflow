---
name: ckore-blast-radius
description: Find what a change could break outside the diff (other services, apps, jobs and dashboards reading the same data or payloads) and prove the one fact that makes it safe by running real code. Use for "what could this break", before changing a shared lib, schema field, status value or API response, or for a small diff you don't trust.
argument-hint: "the change if it isn't written yet, its worktree path if not this checkout, a base branch or a focus (optional)"
disable-model-invocation: true
context: fork
background: false
shell: bash
allowed-tools: Bash(git branch --show-current*) Bash(git symbolic-ref --short refs/remotes/origin/HEAD*) Bash(git diff --stat=200 origin/HEAD...HEAD*) Bash(git status --short*)
---

# Blast radius

Built on poteto's `blast-radius`, with the merge-danger section of Matt Pocock's `pr` and pstack's idempotency and explain-the-number principles. Listing callers isn't the job, since grep does that. The job is finding the breakage grep doesn't show.

**Runs in its own subagent** (`context: fork`): you can't see the conversation that started you, and only your final reply goes back. What the caller passed: "$ARGUMENTS".

The change is, in this order:
1. A planned change the caller described above (nothing written yet): analyse that, with the code as it is now.
2. A worktree path the caller gave: run `git -C <path> diff --stat <base>...HEAD` for what's committed and `git -C <path> status --short` for the rest, and ignore the state below.
3. Otherwise the branch's diff plus uncommitted work in the folder the session started in:

- Branch: !`git branch --show-current 2>/dev/null || true`
- Remote default: !`git symbolic-ref --short refs/remotes/origin/HEAD 2>/dev/null || true`
- Committed on this branch:
!`git diff --stat=200 origin/HEAD...HEAD 2>/dev/null || true`
- Uncommitted:
!`git status --short 2>/dev/null || true`

If the profile names a different base than the remote default, or the caller gave one, diff against that instead. If none of the three gives you a change, reply with one line asking the caller to describe the change or pass its worktree path, and stop.

**Profile.** Read the active profile in `~/.claude/profiles/`. Its "Repos and readers" section lists where grep stops for this project, and "Prod data access" says how to check real data. If no profile matches, you can't ask: say in the reply which other repos might read this data and that you didn't check them.

## Where grep stops

For every field, status, table or collection, and payload the diff touches, check its readers:

- **The profile's "Repos and readers" list.** Sibling services, mobile or web apps, dashboards, and dependency maps.
- **Work that runs later or elsewhere:** cron jobs, queue consumers and webhook handlers.
- **Values and shapes:** enum and status values compared as strings; field renames or removals (old records still exist in prod); defaults on records written before the change; the indexes the new query depends on.
- **Reruns:** for every handler, job or webhook the diff touches, ask what happens if it runs twice, and what happens if the previous run crashed halfway. If the answer depends on what was left behind, flag it.

## One-way or two-way door

State which this change is:

- **Two-way:** a revert restores the old behaviour.
- **One-way:** a data migration, a deleted field, a message already sent, or a state the old code can't read.

A one-way change needs the "old records" check proven at level 5 and a stated rollback plan.

## How sure are you

Take each safety fact as far down this list as is cheap, and say where it stopped:

1. Asserted. Worthless on its own.
2. Pointed at: a real `file:line`.
3. Walked: you traced the failure case and showed it can't be reached.
4. Ran: a script or test that calls the real code and fails loudly if you're wrong.
5. Observed in data: the profile's prod data access shows prod records have the shape you assume, for example a count of records missing the field. Give the count with its window and filter, and rule out the other things it could be counting (the wrong env, an old format, a window that's too narrow).

## Steps

1. Read the diff, including what it now does differently that the diff doesn't spell out.
2. Find the **one fact** the change is safe because of, for example: "every reader of `status` treats unknown values as pending".
3. Check the readers. A search that finds nothing is still an answer, so give the query you ran.
4. Prove the fact to level 4 or 5.

## Reply (≤250 words)

- **What it does**, including the non-obvious part
- **Door**: one-way or two-way, plus the rollback if one-way
- **The one safety fact**, the level it reached, and the proof (or "unproven")
- **Risks**: how it breaks, `file:line`, how likely and how bad, how to check
- **Cleared**: what you checked and why it's fine, one line each
- **Before merge**: the cheapest test or prod query that would catch the real bug
- **Readers checked**: each reader and the query that found it, one line each, ready for the caller to paste into the PR description

The door and readers feed `ckore-review`'s `Merge danger:` line, which goes first in the PR body.
