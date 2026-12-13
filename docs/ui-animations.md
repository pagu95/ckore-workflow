# UI animation catalogue

Raw material for a future UI skill. Each entry says what the pattern is, when it fits, how to build it with
platform CSS, and what goes wrong. Source of the navigation patterns: the li.on.ai reel "10 navigations that
don't feel like AI slop" (Dec 2026), read frame by frame. Entries marked **Built** have shipped code behind them;
the rest are recipes not yet tried in a real app.

## Rules that apply to every entry

1. **Animate `transform` and `opacity` only.** Never `height`, `width`, `top`, `left`, `margin` or `padding`:
   they re-run layout every frame and stutter on long pages. To "grow" something, scale it from an origin;
   to "slide" it, translate it. `clip-path` is the one exception allowed for reveals (see Diagonal full screen).
2. **Entry and exit without JS timers.** Toggle `display` (or `hidden`) and let CSS animate it:
   ```css
   .menu {
     opacity: 0; scale: 0.3 0.15; display: none;
     transition: opacity .2s ease, scale .25s cubic-bezier(.2,.8,.2,1),
                 display .25s allow-discrete, overlay .25s allow-discrete;
   }
   .menu.open { display: block; opacity: 1; scale: 1; }
   @starting-style { .menu.open { opacity: 0; scale: 0.3 0.15; } }
   ```
   `@starting-style` gives the "before" state on entry; `transition-behavior: allow-discrete` keeps the
   element displayed until the exit transition ends. Without support, it opens and closes instantly, which
   is an acceptable fallback. Firefox animates the entry but not the exit (the element disappears at once).
   Both features are Baseline **Newly** available (since Aug 2024; Widely available from about Feb 2027),
   so this whole technique is progressive enhancement: the menu must work with no animation at all.
   Make the close faster than the open (e.g. 160ms in, 260ms out is backwards; 260ms open, 160ms close).
3. **`transform-origin` is the morph.** The menu should grow out of the thing that opened it: bottom centre
   for a bottom pill, top right for a top-right button. That single line is what makes it read as a morph
   instead of a pop-up.
4. **Reduced motion: keep the fade, drop the movement.**
   ```css
   @media (prefers-reduced-motion: reduce) { .menu { scale: 1; transition-property: opacity, display; } }
   ```
5. **Durations.** Small menus 180–250ms; full-screen overlays 350–600ms; staggered items 30–60ms apart.
   Ease-out curves (`cubic-bezier(.2,.8,.2,1)`) for things arriving, ease-in for leaving.
6. **Behaviour every menu needs, animation or not:** a real `<button>` with `aria-expanded` and
   `aria-controls`; real `<a>` links with `aria-current` on the current page; close on Escape (return focus
   to the trigger only if focus was inside the menu), on a tap outside, and after choosing a link.
7. **Browser policy:** Baseline Widely available for anything the feature depends on. Animation may use
   Newly available features (rule 2) because losing it loses nothing. The native popover API and
   same-document View Transitions: progressive enhancement only, never the only way the menu opens.

## Gotchas found while building

- **`backdrop-filter` (and `filter`, `transform`) on an ancestor becomes the containing block for
  `position: fixed` children.** A "fixed to the viewport" pill inside a frosted header stuck to the header
  instead. Fix: move the frosted fill to the header's `::before` and keep the header itself filter-free.
- **A fixed bottom element covers the end of the page and other bottom UI.** Publish its height as a CSS
  variable only while it shows (`:root:has(.with-nav) { --nav-space: 76px }`), pad the page by it, and move
  toasts up by it (`bottom: calc(28px + var(--nav-space, 0px))`).
- **Screenshots and headless tests catch transitions mid-way.** Assert the open state through computed
  style after `transitionend`, or check by eye; don't assert timings in unit tests.
- **Two triggers, one state.** If a desktop button and a mobile pill open the same menu, share one
  `open` state and remember which one opened it, so Escape returns focus to the right one.
- **The `transition` shorthand resets `transition-behavior`.** Write `transition-behavior: allow-discrete`
  on its own line after every `transition` shorthand, including the one in the open-state rule, or the
  exit snaps shut.
- **A global reduced-motion reset beats your fade.** Sites often have
  `@media (prefers-reduced-motion: reduce) { * { transition: none !important } }`; the menu's fade-only
  rule then needs `!important` too.
- **DOM order is Tab order.** If the menu card sits before its button in the markup (easy when you place it
  with CSS), Tab after opening skips the links. Put the card right after the button.
- **Icons drawn with `background` vanish in Windows high-contrast mode** (`forced-colors` repaints
  backgrounds). Draw hamburger bars with `border-top: 2px solid currentColor`.
- **`transform-origin` can sit outside the element.** For a card that opens 10px below a 44px button at
  the right, `transform-origin: calc(100% - 22px) -32px` puts the origin at the button's centre.

---

## Navigation patterns

### 1. Morphing navigation
**What:** a single trigger in the header changes shape into the open menu: the button's box becomes the
menu's box. **Fits:** brand and marketing sites with few links. **Build:** the menu card sits where the
button is, `transform-origin` at the button, entry from `scale` roughly equal to the button's size ratio
(e.g. `scale: .15 .1`) and `opacity: 0`; the button fades out as the card arrives. Morphing the hamburger
lines into an X: three spans, rotate the outer two ±45° and fade the middle one. **Risk:** low.

### 2. Top morphing navigation
**What:** the header bar grows downward into a wide card: links on the left, a featured image on the right.
**Fits:** marketing sites with a showroom or portfolio. **Build:** card below the bar, `transform-origin: top
center`, entry `scale: 1 .2` + fade; the image fades in 60–80ms after the card (`transition-delay`).
Load the image ahead (`fetchpriority`/preload on hover) or it pops in late. **Risk:** low.

### 3. Layered drawer
**What:** two or three coloured layers drop from the top one after another (e.g. peach, dark blue, bright
blue); the last one is the full-screen menu with big centred links. **Fits:** brand, events, wedding
"chic"-style themes. **Build:** stacked fixed panels, each `translate: 0 -100%` → `0`, with
`transition-delay` 0 / 80 / 160ms; links fade and rise (`translate: 0 12px` → `0`) after the last layer.
Close in reverse order. **Risk:** medium: three full-screen layers are heavy on low-end phones; keep them
plain colours, no blur.

### 4. Right side drawer
**What:** a dark panel slides in from the right over a dimmed page; large links; the hovered link turns a
bright accent (lime in the reel). **Fits:** product UI, filters, carts, detail panels. **Build:** `<dialog>`
opened with `showModal()` (Widely available) for focus trapping and Escape for free; panel `translate: 100%
0` → `0`, `::backdrop` opacity 0 → .5; hover colour via `transition: color .15s`. **Risk:** low.

### 5. Bottom morphing navigation — **Built** (guest site of a per-couple wedding app, Dec 2026)
**What:** a pill fixed at bottom centre grows upward into a small card with the links. **Fits:** mobile-first
sites used one-handed; show it only below the breakpoint where desktop links collapse (1100px there).
**Build:** pill `position: fixed; bottom: 16px; left: 50%; translate: -50% 0; height: 44px`. Card fixed just
above it, `width: min(92vw, 360px)`, `transform-origin: bottom center`, entry `opacity: 0; scale: .3 .15`,
transitions as in rule 2. Desktop keeps its top-right hamburger, same menu element, same state. See the
gotchas: `backdrop-filter` containing block, page and toast spacing. **Risk:** low.

### 6. Serif side drawer
**What:** a plain white panel slides from the left with large serif links, over a dark moody hero.
**Fits:** luxury, editorial, restaurant and venue sites. The effect is mostly typography; the motion is a
plain slide (`translate: -100% 0` → `0`, 350ms) with links fading in staggered 40ms apart. **Risk:** low.

### 7. Diagonal full screen
**What:** a dark full-screen menu sweeps down with a slanted leading edge; links fade in beside a photo that
changes with the hovered link. **Fits:** studios, portfolios. **Build:** animate `clip-path: polygon(...)`
from a slanted strip above the viewport to the full rectangle (500–600ms, ease-out). Photo swap: stack one
`<img>` per link, show the hovered one with an opacity crossfade; on touch, show the first link's photo.
**Risk:** medium: `clip-path` animation runs on the main thread in some browsers; keep the layer simple.

### 8. Minimal top morph — **Built** (marketing site mobile header, Dec 2026)
**What:** a tiny pill or button at the top grows into a narrow dropdown of links. **Fits:** sites with 3–5
links, the mobile header of a marketing site. **Build (as shipped, below 720px):**
```scss
.menu {                         // closed, and the exit target
  display: none; opacity: 0; transform: scale(.4);
  transform-origin: calc(100% - 22px) -32px;   // centre of the 44px button above-right
  transition: opacity 140ms ease-in, transform 160ms ease-in, display 160ms;
  transition-behavior: allow-discrete;
}
.menu.is-open {
  display: flex; opacity: 1; transform: none;
  transition: opacity 180ms ease-out, transform 260ms cubic-bezier(.2,.8,.2,1), display 260ms;
  transition-behavior: allow-discrete;          // the shorthand above reset it
}
@starting-style { .menu.is-open { opacity: 0; transform: scale(.4); } }
@media (prefers-reduced-motion: reduce) {
  .menu, .menu.is-open { transform: none;
    transition: opacity 120ms linear, display 120ms !important;
    transition-behavior: allow-discrete !important; }
}
```
The button's two bars turn into an X: `translateY(±4px) rotate(±45deg)`, 240ms, same easing. Links use
`aria-current="location"` because they point at sections of one page. When the header was too tight at
375px, the language switch moved into the card (showing the language's own name) and the CTA stayed in the
bar. The desktop and mobile layouts share one list of links (`display: contents` on desktop), so nothing is
duplicated.

### 9. Page drop navigation
**What:** the whole page slides down until only a strip remains at the bottom; behind it are tall image cards
with vertical titles, one per section. **Fits:** sites with a few big visual sections (venues, collections).
**Build:** page wrapper `translate: 0 calc(100dvh - 64px)` (600ms), with `overflow: clip` on the body while
open; the cards behind are a fixed layer revealed, not animated in. Vertical titles: `writing-mode:
vertical-rl`. Tapping the strip closes it. **Risk:** high: moving the whole page breaks `position: sticky`
and fixed elements inside it, and is disorienting; prototype before committing.

### 10. Push-down drawer
**What:** a dark band opens at the top with links in three columns and pushes the page down instead of
covering it. **Fits:** sites with many links (docs, shops). **Build:** the pushing is a layout change, so
don't animate height: translate the page wrapper and the band together by the band's measured height
(`translate: 0 var(--band-h)`), then commit the layout once the transition ends; or accept an overlay that
only looks like a push. **Risk:** medium (the layout handover is fiddly).

---

## Micro-interactions seen alongside

- **Hover accent on links:** colour change to one bright accent, 150ms. Pair with an underline that grows
  from the left (`scale: 0 1` → `1 1`, `transform-origin: left`).
- **Staggered link entrance:** each link `opacity: 0; translate: 0 12px` → visible, delay `calc(var(--i) *
  40ms)` with `--i` set per item.
- **Image follows hovered link:** stacked images, opacity crossfade 250ms.
- **Hamburger → X:** described under Morphing navigation.

## How to pick (for the skill)

- Product UI used daily: 4, 5, 8, 10. Fast, keep the user's place.
- Marketing and brand pages: 1, 2, 3, 6, 7. Memorable, slower to use.
- Few large visual sections: 9, only after a prototype.
- One pattern per site; reuse the same `transform-origin` logic and durations everywhere so the motion
  feels like one system.
