# UI checklist for the Standards agent

Part of `ckore-review` step 3, read only when the diff touches markup, templates, CSS or client JS. The rules in your prompt still apply, and repo rules win over these. The front-end craft checks come from a trial of pbakaus's impeccable, rewritten here.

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
