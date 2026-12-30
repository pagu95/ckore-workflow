---
name: ckore-tdd
description: 'Test-first rules for writing or changing code: a failing test at the right seam, watched failing for the right reason, then the smallest change that turns it green. Used by `ckore-design`''s inline path, every `ckore-build` worker, `ckore-diagnose` phase 5 and `ckore-refactor`. Use when implementing a task, or when the user says "TDD", "test first" or "red-green".'
---

# TDD

Built on superpowers `test-driven-development`, Matt Pocock's `tdd`, poteto's `test-behavior-not-implementation` principle and the "surgical changes" rule from the Karpathy guidelines. The test is the proof that the behaviour exists. A test written after the code passes by construction and proves nothing.

**Profile.** "Test and build" gives the per-area test command. Run that area's command, not the whole suite, while iterating.

**Frontend code.** Before writing UI, CSS or client JS, run `npx -y modern-web-guidance@latest retrieve "<ids the spec names>"`; with no ids, `search "<2–5 word capability>"` first. Follow the guide and its fallbacks under the profile's "Browser support" (default: Baseline Widely available), and credit the guide id in the commit and the PR body. Not for SQL, API handlers, CI or config. If the change animates a menu, overlay or transition, follow the `ckore-motion` skill (steps 2–4): test the behaviour and the end state, never timings.

**UI self-check.** Before you call a UI task done, check the markup and CSS you wrote:
- Compute the contrast ratio of each text colour on its background from the CSS values: 4.5:1 for body text, 3:1 for large text.
- Every field a user types in or picks from has a visible label tied to it.
- A message that appears after submit, error or success, sits in a `role="status"` or `aria-live` region.
- None of the template patterns in the `ui-craft` list (`~/.claude/skills/ckore-review/UI-CHECKLIST.md`) unless the brief asks for one.

## The loop, per behaviour

1. **Red.** Write one test for one behaviour, through the public interface a caller uses (the component, the service method, the API handler), not a private helper.
2. **Watch it fail, for the right reason.** Run it and read the failure. "Cannot find module" or a typo is not red. The failure must be the missing behaviour. If it passes at once, the test is wrong or the behaviour already exists. Find out which before going on.
3. **Green.** Write the smallest code that passes. No options, branches or parameters the test doesn't need.
4. **Run the area's tests.** Everything that was green stays green. If an existing test now fails, fix the code, not the test. Loosening an assertion, deleting a test or adding a `skip` needs the user's OK. The one exception is a test whose expected behaviour the spec changes.
5. **Clean up your own change while green** (see "Touch only what the task needs"), then re-run. On the inline path (no `ckore-build` orchestrator), if the design wrote a handoff file, append "Behaviour n done (test name, commit if any)" under Verified, so a crashed or compacted session resumes from the file; workers don't touch it. Next behaviour.

Work in vertical slices: one behaviour through all its layers, then the next. Don't write all the tests first, and don't build a layer at a time.

## Touch only what the task needs

From the Karpathy guidelines' "surgical changes". Every changed line traces back to the task.
- Leave nearby code, comments and formatting as they are, and match the file's existing style.
- Remove the imports, variables and functions your change left unused. Dead code that was already there gets a mention in your report, not a delete.
- When the right fix is hard, fix the cause or stop and report it. Don't write a comment, suppression or timer that explains the workaround away: the next agent copies it as the pattern.

## What makes a test worth keeping

- It fails when the behaviour breaks and keeps passing when only the internals change. Assert what a caller can observe: return values, rendered output, rows written, the HTTP response.
- Expected values are literals from the spec or a real (redacted) record, never recomputed the way the code computes them.
- When many inputs to a pure function share one rule (a parser, a price or date calculation, format then parse; not UI or database code), add one property test beside the literal examples: about 50 generated inputs, a fixed seed, and a rule that doesn't repeat the code's own formula ("never throws", "the total is never negative", "parse(format(x)) equals x"). The literal test still goes red first; the property test may pass at once. Use a library the repo already has; ask before adding one.
- Mock only at system boundaries: network, time, the Supabase client, third-party APIs. Not your own modules.
- Every stub (`jest.fn()` and the like) the change relies on gets an assertion that it was called, with what. An unasserted stub passes on the old code too (L22).
- One behaviour per test, named after the behaviour ("rejects a booking outside opening hours"), not the method.

## When there is no good seam

Say so instead of writing a shallow test. Options, in order: test one level up where a seam exists; extract the logic into a pure function the real caller uses; or, for UI and integration paths, a smoke check on the real surface (the dev server in the browser pane, or a deployed endpoint per the profile) with the result quoted.

## Done means

The new tests and the area's suite pass, with the command and result quoted in your message. "Should pass" is not a result.
