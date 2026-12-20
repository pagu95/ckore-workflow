# Motion catalogue

The patterns `ckore-motion` picks from. Read the rules and gotchas in [SKILL.md](SKILL.md) first: every entry
assumes them. Each entry says what the pattern is, when it fits, how to build it with platform CSS, and what goes
wrong. Source of the navigation patterns: the li.on.ai reel "10 navigations that don't feel like AI slop"
(Dec 2026), read frame by frame. Entries marked **Built** have shipped code behind them; the rest are recipes
not yet tried in a real app, so the first build of one is where its gotchas get found.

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
blue); the last one is the full-screen menu with big centred links. **Fits:** brand and events
"chic"-style themes. **Build:** stacked fixed panels, each `translate: 0 -100%` → `0`, with
`transition-delay` 0 / 80 / 160ms; links fade and rise (`translate: 0 12px` → `0`) after the last layer.
Close in reverse order. **Risk:** medium: three full-screen layers are heavy on low-end phones; keep them
plain colours, no blur.

### 4. Right side drawer
**What:** a dark panel slides in from the right over a dimmed page; large links; the hovered link turns a
bright accent (lime in the reel). **Fits:** product UI, filters, carts, detail panels. **Build:** `<dialog>`
opened with `showModal()` (Widely available) for focus trapping and Escape for free; panel `translate: 100%
0` → `0`, `::backdrop` opacity 0 → .5; hover colour via `transition: color .15s`. **Risk:** low.

### 5. Bottom morphing navigation — **Built** (guest site of an events app, Dec 2026)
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
  transition: opacity 180ms ease-out, transform 260ms cubic-bezier(.22,1,.36,1), display 260ms;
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
