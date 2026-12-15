# Interactive Theme Regression Report — 2026-12-15

Commit: `2f8a60d` (+ this report) on `ui/ux-premium-polish`. Zero Groq/AI
calls (local seeded copies + read-only production inspection).

## Exact root cause

Interaction-state backgrounds were hardcoded light hexes in later,
higher-cascade rules, while foreground text follows the (dark) theme
tokens. The responsible selectors (all `background:#f8faff/#eef3ff/
#eef1ff/#eef2fa/#f7f8fd` on `:hover`, plus light `:selected` fills):

- `.note-row:hover,.concept-list article:hover{background:#f8faff}` —
  **the production defect**: Course Summary section cards and DNA concept
  cards. Reproduced locally before the fix: computed bg
  `rgb(248,250,255)` with text `#dbe7ff` = **1.19:1**. On iOS Safari a
  tap leaves `:hover` stuck until the next tap elsewhere, so the card
  stays white-on-pale after interaction (normal state was correct).
- `.button.outline:hover` (#eef1ff/#eef3ff), `.icon-button:hover`
  (#eff2f9/#eef2fa), `.rail-prompt:hover`, `.task-row:hover`,
  `.code-copy:hover`, `.search-chip:hover`, `.file-drop` (base + hover),
  `.course-row:hover`, `.option.chosen` (#eef4ff), `.upload-loading`
  surfaces — same defect class, found by the audit sweep.
- `.button:hover/.tool-card:hover/.library-card:hover/.dash-action:hover`
  transforms (translateY lifts) also stick after taps on touch devices.

`selected` states that were already token-safe (verified): DNA node/card
selection (`var(--dna-chip)` + outline), tabs active (`var(--surface)`),
search-chip selected (blue gradient + white text), quiz chosen ring
(box-shadow only). No React state bug was involved — selection logic was
correct; only its paint was wrong in the cases above.

## Fix (central, `frontend/src/styles.css`)

1. Every light hover/selected fill above now uses theme tokens
   (`var(--surface-2)` / `var(--chip)` / `var(--surface)`), so hover and
   selected states are slightly-lighter dark surfaces in dark themes and
   the usual light tints in light themes. Light-mode appearance is
   unchanged (token values equal the previous hexes).
2. Decorative hover transforms are disabled on coarse pointers:
   `@media (hover:none), (pointer:coarse)` resets the lift transforms,
   so nothing sticks after a tap; hover-capable devices keep the effect
   (`@media (hover:hover) and (pointer:fine)` briefing rule retained).
3. Focus outline now uses `var(--focus)` (visible in both schemes).

## Before/after measurements (Chrome, computed styles)

Course Summary / concept card, dark scheme, mobile viewport:

| State | Before | After |
|---|---|---|
| Normal | section surface, readable | unchanged |
| After tap (sticky `:hover`) | bg `#f8faff`, text `#dbe7ff` = **1.19:1 FAIL** | bg `#0d2350`, text `#dbe7ff` = **12.3:1 PASS** |

Knowledge DNA selected concept (production, mobile dark):
detail panel `#0b1e45` with `#dbe7ff` text; selected card outline +
surface — PASS. Overview note-row on production after deploy:
hover bg `rgb(13,35,80)`, ratio **12.3:1** — PASS (same scenario as the
owner's repro, now correct).

## Application-wide interaction audit

Swept every `:hover` rule in the stylesheet (40+ rules): gradients and
rgba-on-navy hovers (nav items, course-band buttons) were already safe;
all light-hex fills are tokenized above. `:active` exists only on the
DNA graph cursor. Focus-visible outlines verified present globally.
Light-mode equivalents: token values are the previous light hexes, so
light appearance is unchanged (spot-checked via token equality + suite).

## Automated regression tests

- New static guard in `App.test.jsx`: asserts the specific light hover
  hexes are gone from hover rules, the tokenized rule is present, and
  the coarse-pointer gate exists.
- Suites: frontend **78/78**, backend **305/305** (unchanged code),
  production build OK. (jsdom cannot apply `:hover`; the live-state
  proof is the Chrome measured-style reproduction above, before/after.)

## Production verification

Deployed `2f8a60d`: Vercel domain serves the new CSS asset (token rule
present in the served stylesheet, old `#f8faff` hover absent); Render
live, health 200. On the real site (owner session, mobile dark): tapping
the Course Summary section card and selecting a DNA concept both keep
readable contrast (12.3:1 measured). Service worker is network-first —
no stale-asset issue observed. Production data untouched; no generation
buttons were clicked.

## Remaining limitations

- Physical iPhone/Safari verification remains with the owner (sticky
  hover behaviour is now harmless by construction: even a stuck hover
  paints a theme surface, and lift transforms are disabled on coarse
  pointers).
- Gradient-band text (course header) ratios are stop-dependent; band
  stops were darkened last round and remain ≥4.9:1 worst-case by
  computation.
