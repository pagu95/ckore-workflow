# UI audit

Part of `ckore-review` step 6, from a trial of pbakaus's impeccable, rewritten here.

Open the page in the browser pane at 375 px and 1440 px wide and look at every screenshot.

Score five dimensions from 0 (broken) to 4 (nothing to fix):

1. Accessibility: the `ui-craft` checks in [UI-CHECKLIST.md](UI-CHECKLIST.md), plus keyboard focus you can see and touch targets of at least 24 px.
2. Performance: font weights and files loaded, image sizes, effects that repaint the whole page on scroll.
3. Theming: colours and spacing come from tokens, not hard-coded values.
4. Responsive: no sideways scroll at 375 px, and nothing fixed-size pushes the content below the first screen.
5. Integrity: remove the product name and copy. Could the page belong to any product in its category? If yes, the integrity verdict is fail and the dimension scores 1 or less.

Also scan for AI slop. Each line lists the signs of one group, with the fix where it isn't obvious; report hits as P2. Adapted from unslop by Damir Sokolovsky (@heydamir), CC BY 4.0, https://github.com/heydamir/unslop.

- Surfaces and colour: gradient backgrounds, buttons or text; coloured glows; blurred blobs; neon borders; five tints of one hue for text; everything highlighted. Fix: one neutral surface, hairline at 6–10% opacity, one accent used once or twice.
- Type: weight 800–900 headings; uppercase tracked labels; many sizes and weights; mixed number formats; negative tracking on small text; italic for emphasis. Fix: weight 400–500, sentence case, tabular figures.
- Icons: emoji as icons, status or pill decoration; a ✨ for AI; icons in mixed sizes and strokes. Fix: one line-icon set, one size and stroke, or nothing.
- Spacing: values off the 4px scale; rows of unequal height; groups closer to neighbours than to their own items; uneven padding in sibling cards.
- Copy: greeting headlines ("Welcome back! 👋"); exclamation marks; a change with no reference ("+12%!!"); hype words (supercharge, seamless, unlock); fake data (a revenue of "123,456 USD"). Fix: say what it does, "+12% vs last month".
- Components: glowing pills and "New ✨" badges; every element a full pill; rainbow or glowing chart bars; sparklines on every stat card; equal cards with the same chart; a gradient logo tile. Fix: radius by size, one main chart, compact stats.
- Motion: pulse or ping on static things, `transition-all`, bouncy springs, cards flying in on load, parallax, animated width or height (`ckore-motion` has the values).

Rank each finding by what it costs a user. P0 means someone can't complete the page's main task. P1 is a WCAG A or AA failure, or a broken flow. P2 is a template pattern or a degraded experience. P3 is polish.

```
UI audit — NN/20 (integrity: pass|fail)
| Dimension | Score | Worst finding |
- [P1] file:line — what fails, with the measured value — fix
```

Fix P0 and P1 on this branch. List P2 and P3 for the user to choose.
