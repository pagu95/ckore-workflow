---
name: ckore-motion
description: Rules, gotchas and a pattern catalogue for UI motion, so menus, drawers and overlays feel designed and not like AI slop. Covers navigation menus (morphing, drawers, full-screen, push-down), dialogs and popovers that open and close, entry and exit transitions, staggered lists and hover micro-interactions, all in platform CSS. Used from `ckore-design` (pick a pattern), `ckore-build` and `ckore-tdd` (build it) and `ckore-review` (check it); use directly when the user says "animate", "transition", "make the menu nicer" or "motion". Not for layout, colour or typography.
argument-hint: "the menu, overlay or transition being built"
---

# Motion

Platform-CSS motion that stays fast, accessible and one system per site. [catalogue.md](catalogue.md) holds the patterns; this file holds what applies to all of them. Entries marked **Built** have shipped; the rest are recipes, so treat their first build as the place to find new gotchas.

**Profile.** "Browser support" sets the policy (default: Baseline Widely available for anything the feature depends on).

## 1. Pick (in `ckore-design`)

- **Reuse first.** Grep the repo for `transition`, `@keyframes`, `cubic-bezier` and `prefers-reduced-motion`. If the site already has durations, easings or a menu pattern, match them: one motion system per site.
- **Choose from the catalogue** by what the site is:
  - Product UI used daily: 4, 5, 8, 10. Fast, keep the user's place.
  - Marketing and brand pages: 1, 2, 3, 6, 7. Memorable, slower to use.
  - Few large visual sections: 9, only after a `ckore-prototype`.
  - Medium or high risk, or two patterns the user can't choose between: prototype both behind one switcher.
- **Record in the spec** one line: `Motion: <pattern #, name>; origin <transform-origin>; open <ms, easing> / close <ms, easing>; reduced motion <what remains>`. `ckore-build` pastes it into the worker brief.

## 2. Rules for every entry

1. **Animate `transform` and `opacity` only.** Never `height`, `width`, `top`, `left`, `margin` or `padding`: they re-run layout every frame and stutter on long pages. Grow by scaling from an origin, slide by translating. `clip-path` is the one exception, for reveals (catalogue 7).
2. **Entry and exit without JS timers.** Toggle `display` (or `hidden`) and let CSS animate it:
   ```css
   .menu {
     opacity: 0; scale: 0.3 0.15; display: none;
     transition: opacity .2s ease, scale .25s cubic-bezier(.22,1,.36,1),
                 display .25s allow-discrete, overlay .25s allow-discrete;
   }
   .menu.open { display: block; opacity: 1; scale: 1; }
   @starting-style { .menu.open { opacity: 0; scale: 0.3 0.15; } }
   ```
   `@starting-style` gives the "before" state on entry; `transition-behavior: allow-discrete` keeps the element displayed until the exit ends. Both are Baseline **Newly** available (Aug 2024; Widely from about Feb 2027), so this is progressive enhancement: the menu must work with no animation. Without support it opens and closes instantly; Firefox animates the entry but not the exit.
3. **`transform-origin` is the morph.** The menu grows out of what opened it: bottom centre for a bottom pill, top right for a top-right button. The origin may sit outside the element: for a card 10px below a 44px button at the right, `transform-origin: calc(100% - 22px) -32px`.
4. **Reduced motion: keep the fade, drop the movement.**
   ```css
   @media (prefers-reduced-motion: reduce) { .menu { scale: 1; transition-property: opacity, display; } }
   ```
5. **Durations and easing.** Values are in "Defaults and don'ts" below; full-screen overlays 350–600ms. Close faster than open (e.g. 220ms open, 160ms close). Ease-out (the default curve below) arriving, `ease-in` leaving.
6. **Behaviour every menu needs, animation or not:** a real `<button>` with `aria-expanded` and `aria-controls`; real `<a>` links with `aria-current` (`"page"`, or `"location"` for sections of one page); close on Escape (return focus to the trigger only if focus was inside the menu), on a tap outside, and after choosing a link. A modal panel is a `<dialog>` opened with `showModal()`, which gives focus trapping and Escape.
7. **Browser policy.** Anything the feature depends on is Widely available. Animation may use Newly available features because losing it loses nothing. The popover API and same-document View Transitions are progressive enhancement only, never the only way the menu opens.

### Defaults and don'ts

For a site with no motion system yet. A site that already has one keeps its own (step 1). Adapted from unslop by Damir Sokolovsky (@heydamir), CC BY 4.0, https://github.com/heydamir/unslop.

- **One ease-out curve** for everything that enters: `cubic-bezier(0.22, 1, 0.36, 1)`.
- **Durations.** Hover, press, toggles 120–180ms. Menus, popovers, tooltips 160–220ms. Entrances, sheets, layout changes 300–500ms. Stagger 40–60ms between items, at most six.
- **Press.** Scale down to 0.97–0.98. A hover is a quick colour or surface change, not `hover:scale` and not more than a few pixels of movement.
- **Never `transition-all`.** Name the properties: `transition-colors`, `transition-[transform,opacity]` (Tailwind) or `transition-property: color, background-color, border-color, opacity, transform`. Large blurs are not animated either (width, height and offsets are rule 1).
- **No looping motion on things that are not live:** `animate-pulse`, `animate-ping`, shimmer on headings, breathing glows, floating elements, parallax. No bouncy springs or overshoot on simple UI.

## 3. Gotchas found while building

- **`backdrop-filter`, `filter` or `transform` on an ancestor becomes the containing block for `position: fixed` children.** A fixed pill inside a frosted header stuck to the header. Put the frosted fill on the header's `::before`.
- **A fixed bottom element covers the end of the page and other bottom UI.** Publish its height only while it shows (`:root:has(.with-nav) { --nav-space: 76px }`), pad the page by it, and lift toasts by it (`bottom: calc(28px + var(--nav-space, 0px))`).
- **The `transition` shorthand resets `transition-behavior`.** Every `transition` shorthand, the open-state rule's included, needs `allow-discrete` on its `display` (and `overlay`) item, as in rule 2, or `transition-behavior: allow-discrete` on its own line after it. Without either, the exit snaps shut.
- **A global reduced-motion reset beats your fade.** With `* { transition: none !important }` in the site, the menu's fade-only rule needs `!important` too.
- **Two triggers, one state.** A desktop button and a mobile pill opening the same menu share one `open` state and remember which one opened it, so Escape returns focus to the right one.
- **DOM order is Tab order.** Put the menu card right after its button in the markup, wherever CSS places it.
- **Icons drawn with `background` vanish in forced-colors mode.** Draw hamburger bars with `border-top: 2px solid currentColor`.
- **Images in a menu pop in late.** Preload them, or load on hover of the trigger (`fetchpriority`).
- **Screenshots and headless tests catch transitions mid-way.** See step 4.

## 4. Build and test (in `ckore-build` / `ckore-tdd`)

- Read the chosen catalogue entry and the rules above before coding; copy the **Built** code when the pattern has one.
- Test behaviour, not motion: `aria-expanded` toggles, Escape and outside-tap close, focus returns, links close the menu. Assert the open state through computed style after `transitionend`, never timings or mid-transition frames.
- Check by eye in a browser at the mobile and desktop widths the pattern targets, once with reduced motion emulated, and Tab through the open menu.

## 5. Review checks (in `ckore-review`)

Only when the diff animates something. Label these `ui-motion`, "possible" unless a rule is plainly broken:
- a layout property animated (rule 1), or a JS timer driving entry or exit (rule 2)
- `transform-origin` missing or not at the trigger (rule 3)
- no reduced-motion rule, or one a global reset overrides (rule 4, gotchas)
- a `transition` shorthand with neither `allow-discrete` on its `display` item nor a `transition-behavior: allow-discrete` line after it
- close slower than open, or durations outside rule 5 and these defaults without a reason
- missing `aria-expanded`, Escape, outside-tap or focus return; menu card not right after its button
- the menu unusable without `@starting-style`, popover or View Transitions (rule 7)
- `transition-all`, a looping animation on a static element, a spring or overshoot curve, or a stagger over six items (Defaults and don'ts)
- a second motion system: new durations or easings where the site already has some

## 6. Feed back

When a pattern ships, mark its catalogue entry **Built** with the month and a generic description of the site ("mobile header of a marketing site"), paste the shipped CSS if it differs from the recipe, and add any new gotcha to step 3. This repo is public: no client, product or project names.
