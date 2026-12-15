# Dark Mode Contrast Fix Report — 2026-12-15

Commit: `f2fc126` (+ this report) on `ui/ux-premium-polish`.
**Groq API consumption this task: 0 requests** (existing saved
conversations/plans/diagnoses inspected read-only; no generation buttons
clicked; local tests used mocks + seeded fixtures, deleted afterwards).

## Root causes (all confirmed by computed-style measurement on production)

1. **Mistake Detective stats/diagnosis cards**: `.mistake-summary>div`
   and `.mistake-diagnosis/.mistake-recommendations` hardcoded
   `background:#f8fafd` (only the ≤690px mobile block overrode them to
   dark, so desktop dark scheme kept white cards under light text:
   measured **1.19:1**).
2. **Course Source accordions everywhere** (Detective, Study Plan,
   recommendations, tutor sources): `.source-ref{background:#f8fafd}`
   — same 1.19:1 on the summary line in desktop dark.
3. **Answer colors**: `.mistake-wrong #b91c1c` = 2.52:1 and
   `.mistake-right #15803d` = 3.26:1 on the dark surface — both below
   4.5:1 for normal text.
4. Residuals from the same class: `.plan-list` step numbers,
   `.answer-explanation.exp-ok/exp-bad` light tints, `.source-pill`
   icon color, `.file-drop`/`.code-block-wrap` light surfaces, plus the
   previous round's muted/eyebrow/label hexes swept to tokens.

## Fixes (central, token-based — `frontend/src/styles.css`)

- New semantic tokens `--answer-wrong` / `--answer-right`
  (light: `#b91c1c`/`#15803d` = previous colors; dark: `#f87171` /
  `#4ade80`) applied to mistake right/wrong text and quiz explanations.
- `.mistake-summary>div` → `var(--surface-2)`; `.mistake-diagnosis`,
  `.mistake-recommendations` → `var(--surface-2)`; `.source-ref` →
  `var(--surface-2)` with quote text `var(--muted)` and `+` marker
  `var(--link)`; `.answer-explanation.exp-ok/exp-bad`, `.source-pill`,
  `.file-drop`, `.code-block-wrap`, `.plan-list` step numbers tokenized.
- Light mode is pixel-identical for all replaced rules (token values
  equal the previous hexes; answer tints become surface-2 with the same
  text colors).

## Before → after contrast (production, desktop dark, measured)

| Component | Before | After |
|---|---|---|
| Mistake stats cards (text/strong) | 1.19:1 | **12.3:1** |
| Possible misconception / Targeted Review card | 1.19:1 | **12.3:1** |
| Course Source summary line | 1.19:1 | **12.3:1** |
| Wrong answer text | 2.52:1 | **5.9:1** |
| Correct answer text | 3.26:1 | **9.37:1** |
| Study Plan article + step number | (dark-on-light card family) | **13.13:1 / 8.38:1** |
| Plan source quote | — | **7.25:1** |

## Verification

- Production (owner session, read-only): Mistake Detective on
  *python chap 2* attempt and Study Plan with saved areas-to-revisit —
  all components above measured PASS in dark; no console errors.
- Application-wide contrast sweeps (local, light + dark): remaining
  flags are gradient-band elements (measurement heuristic) and two
  secondary `<small>` texts at ~3.4:1, documented in
  THEME_VERIFICATION_MATRIX.md — not the reported card defects.
- Automated: new static guards (no `#f8fafd` surfaces on mistake/source
  rules; answer tokens present in both schemes). Frontend **78/78**,
  backend **305/305** (unchanged), build OK. Live-state contrast proof
  is the Chrome measured-style checks above (jsdom cannot apply
  `:hover`/media schemes).
- Deployed: Vercel domain serves the `f2fc126` asset; Render live on
  the same commit (backend unchanged), health 200.

## Remaining limitations

- Physical iPhone/Safari verification still belongs to the owner
  (emulation covered dark scheme + touch geometry; the substantive
  defect here was desktop-visible and is fixed at the CSS level).
- Two secondary `<small>` texts remain ~3.4:1 in dark (profile strip
  meta) — below AA for normal text; noted, not hidden.
