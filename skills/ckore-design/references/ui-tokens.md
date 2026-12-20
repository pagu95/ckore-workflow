# UI tokens

Starting values for a new or restyled screen. When the repo already has tokens, keep them and fix only how they are used; a brand rule or the spec overrides this file. Motion values live in `ckore-motion`.

Adapted from unslop by Damir Sokolovsky (@heydamir), CC BY 4.0, https://github.com/heydamir/unslop

## Spacing (px, multiples of 4)

4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128

- Inside a control 4–12. Between rows of a list 4–8. Between groups (label and list, two cards) 12–24. Between sections 32–64, landing sections 80–128.
- Row heights: 32 compact, 36 default, 40–44 touch.

## Neutral ramp

Every surface comes from one low-saturation ramp, never a coloured fill. Graphite for apps and dashboards; tint warm (paper, craft, food) or cool (night, water, technical) for landing pages, keeping saturation very low.

| Role (dark, graphite) | Value |
| --- | --- |
| Deepest surface (sidebar) | #0f0f10 |
| Page | #141415 |
| Card | #19191b |
| Raised (active row, input) | #232325 |
| Hairline | primary text at 8% |
| Text primary / secondary / muted | #ededed / #a1a1a6 / #85858b |

| Role (light, graphite) | Value |
| --- | --- |
| Page / card / raised | #fafafa / #ffffff / #f4f4f5 |
| Text primary / secondary / muted | #171717 / #525252 / #737373 |

Muted text is for meta and captions only and must still reach 4.5:1 on the surface it sits on, raised surfaces included; darken or lighten the step if it doesn't.

## Type

| Use | Size / line height | Weight |
| --- | --- | --- |
| Labels, meta, counts | 12 / 16 | 400 |
| Captions, secondary | 13–14 / 20 | 400 |
| Body, nav | 14–15 / 20–22 | 400–500 |
| Hero subhead | 18–20 / 28–30, max 36rem wide | 400 |
| Card figures | 28–32 / 1, tabular | 500 |
| Page title | 28–36 / 1.15 | 400–500 |
| Hero headline | 56–72 desktop, 36–44 mobile / 1.02–1.08 | 400–500 |

Letter spacing 0 under 16px; -0.02em from 40px, -0.03em from 56px. A display serif is for large headlines only. These are Latin values; Arabic, Hebrew and CJK need their own families and line heights.

## Radius

Tag or small button 4–6. Row, input, button 8–10. Card 12–16. Panel or window 14–20.

**Nesting:** inner radius = outer radius − padding, never below 4. A 16px card with 8px padding holds 8px-radius items.

## Buttons

Hero 44–48 tall, navigation 32–36, side padding 16–20. Primary: the accent, or primary text colour as a fill with the surface colour as text. Secondary: the raised surface with a hairline.

