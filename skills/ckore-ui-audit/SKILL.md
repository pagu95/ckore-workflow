---
name: ckore-ui-audit
description: 'Audit the rendered UI of a project with Hallmark''s linter (read-only), sort the findings into real bugs and house-rule noise, and write a short report. Also says when to use the full Hallmark skill to build a new page. Use for "audit the UI", "check this site for AI slop / contrast / a11y", "run hallmark on X", or before building a new marketing or landing page. Never restyles an existing design. Changes go to `ckore-design` or `ckore-diagnose` afterwards.'
argument-hint: "<one project path or URL> | build <prompt>"
---

# UI audit (Hallmark)

One project per run. To cover several, start one session per project and keep each report short; don't audit them all in one context.

Trial result (2026-12-20): Hallmark (`nutlope/hallmark`, MIT, 50 themes) makes new pages look designed, but its linter's rules are partly house taste. Use the linter as a read-only audit on existing projects, and the full skill only for new pages. Never run `redesign` on a project that has its own design system, themes or tokens.

**Profile.** Read the active profile in `~/.claude/profiles/`; its stack and design-system notes decide what counts as a real finding.

## 1. Get the linter once, outside the project

Don't install Hallmark into the project: it adds 7 MB and a `skills-lock.json`. Keep one copy for all projects:

`git clone --depth 1 https://github.com/nutlope/hallmark ~/.claude/cache/hallmark` (if it exists, don't blind-pull: skim `git diff HEAD origin/main -- skills/hallmark/scripts` first, then `git pull`). It is downloaded code that you will run: skim `skills/hallmark/scripts/sloplint.mjs` and `sloplint-render.mjs` before the first run, and say in the report which commit you ran (`git rev-parse --short HEAD`). Needs Node 18+. The browser tier (`--render`) also needs `npm i -g puppeteer-core` and Chrome; without them the static checks still run.

## 2. Audit existing UI (default)

1. Lint the **rendered page**, not component templates: a template alone can't see global styles and gives false failures. Use the build's static HTML and CSS (`dist`, `out` or whichever folder it writes; build first if missing). If the app renders on the client or server and writes no HTML, start the dev server with run_in_background, use `--url http://localhost:<port>/<route> --render` (needs puppeteer-core), and stop the server when done.
2. Run `node ~/.claude/cache/hallmark/skills/hallmark/scripts/sloplint.mjs <built-file> --genre <genre> < /dev/null`. Genre: playful, modern-minimal, atmospheric or editorial; default `modern-minimal` for apps and SaaS, `editorial` for consumer and content sites. Add `--scope app` for dashboards, admin and tool screens, `--scope page` otherwise.
3. Change nothing in the project. Make no commit and no PR from this skill.

## 3. Sort the findings

- **Real, report first:** contrast under 4.5:1 (gate 40), bare `1fr` tracks that hold images (50), missing `:focus-visible` (26a), invented facts, broken phone layout, an `<img>` with no source.
- **Judgement:** `overflow-x: clip` missing (34; real only when it names `overflow-x: hidden` breaking sticky, or the page scrolls sideways at 375 px), pure `#fff` (7), literal colours outside tokens (48), middle-dot strings (63), glass panels (29). Real only if the project's own rules agree.
- **Noise, drop unless the user asks:** the 4px spacing scale (24a/24b), "no Hallmark stamp" (20), one container width (F15), `text-wrap: balance`, anything Hallmark-specific. A project's own design system beats these.
- A finding is only real after you check it in the source or the browser. Label each one **measured** or **read**.

## 4. Report (≤30 lines, in chat, and as a file in the session's handoff dir (`~/.claude/handoffs/`) if the user wants it kept)

Per project: what was linted and how, the real findings with `file:line` and a one-line fix each, the judgement calls, and one verdict: *fix now / fix when passing / nothing*. Offer the fixes as their own `ckore-design` or `ckore-diagnose` session; don't fix here.

## 5. Building a new page (only when asked)

Run the full skill, project-local: `npx skills add nutlope/hallmark --agent claude-code -y` in the worktree (it runs downloaded code: skim `.claude/skills/hallmark/scripts` first), then `/hallmark <prompt>`. Delete the stray `skills-lock.json` unless the repo already keeps one, and don't commit `.claude/skills/hallmark`. Say the vibe, audience and the one action; it deals three themes, so pick one whose material fits. Skip it for app screens, admin or dashboards, and for anything with a locked `design.md`. Finish with its own sweep (`node .claude/skills/hallmark/scripts/sloplint.mjs <file> --render`) and a `ckore-review`.
