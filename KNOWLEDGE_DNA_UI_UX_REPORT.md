# Knowledge DNA UI/UX Redesign Report — 2026-12-15

Commit: `8fa6f86` (+ this report) on `ui/ux-premium-polish`. No new
dependencies. No backend/API/schema/AI changes. **Zero Groq calls** made
for this task (local seeded copies of existing production DNA data only;
production interactions were read-only clicks).

## Original problems (confirmed by inspection + measurement)

1. Detail panel and graph surfaces were hardcoded white (`#fff`,
   `#f8faff`) regardless of theme, clashing with the app's navy identity
   and failing in OS dark mode (elements stayed white while surrounding
   chrome is dark navy). No theme tokens were used by DNA components.
2. Detail card was one unstructured block (title, paragraph, mastery
   sentence, chips, quote all at similar weight), large on mobile.
3. Mobile: detail panel stacked below the graph in normal flow (far from
   the tapped node); graph controls were icon-only without a zoom readout.
4. No expanded/fullscreen workspace; Escape did nothing; zoom buttons
   jumped instantly (no tween); yellow mastery node initial was
   unreadable white-on-yellow.
5. Edge colors were chosen without contrast checks (#7dd3fc and #a78bfa
   are <3:1 on the light graph surface).

Note on diagnosis honesty: in the default light theme, measured contrast
was already AA (detail text 14.8:1). The owner's phone defects came from
the fixed-white surfaces in a dark-OS / navy-app context and from layout —
both fixed below and re-measured in both schemes.

## Root causes

- DNA CSS (previous round) hardcoded `#fff/#f8faff/#eef3ff` surfaces and
  `#253653` label fill instead of the app's semantic tokens; the
  `dashboard-dark` overrides added then only covered the detail card.
- No `prefers-color-scheme` handling existed anywhere in the app, so DNA
  surfaces could never adapt.
- Layout was a generic grid with the detail panel in flow; no expanded
  mode, no zoom indicator, instant (non-tweened) zoom jumps.

## Implemented improvements

### Theming (light / OS dark / dashboard-dark)
- Scoped tokens on `.dna-layout`: `--dna-surface`, `--dna-surface-2`,
  `--dna-ink`, `--dna-muted`, `--dna-line`, `--dna-chip(-hover)`,
  `--dna-node-text`, edge/ring colors. Applied to graph surface, detail
  panel, quote, chips, search dropdown, zoom buttons, legend.
- `@media (prefers-color-scheme: dark)` and `.dashboard-dark` scopes map
  to the app's navy palette (#0b1e45 surfaces, #dbe7ff text, #1e3a6e lines).
- Edge colors darkened for light mode (#0284c7 base, #2f6bff prereq,
  #7c3aed dependent) and brightened in dark scopes.

### Measured contrast (Chrome computed styles, alpha-resolved backgrounds)

| Pair | Light | Dark (color-scheme) |
|---|---|---|
| Detail heading/body on card | 14.78:1 | 13.13:1 |
| Muted/mastery secondary text | 6.51:1 | 8.63:1 |
| Chips / mastery pill | 13.3:1 | 12.28:1 |
| Node labels on graph surface | 11.62:1 | 14.24:1 |
| Search input / zoom buttons | 14.78:1 | 13.13:1 |

All normal-text pairs ≥4.5:1 (WCAG 2.2 AA) in both schemes. The
developing-mastery node initial now uses dark brown text (white on
#eab308 was ~2.2:1).

### Desktop workspace
- Toolbar row (search + controls + zoom % readout), large graph
  (`clamp(360px, 58vh, 560px)`), sticky detail panel beside it with its
  own scroll (`max-height: calc(100dvh - 140px)`), compact legend.
- Detail sections: title + collapse/clear actions, rendered definition,
  mastery pill (colored dot + label, not color alone) with evidence
  counts, prerequisite chips, dependent chips, linked concepts
  (selectable, focus the graph), collapsible `<details>` source evidence,
  contextual Practice action.

### Mobile experience (≤900px)
- Detail panel becomes a **bottom sheet** fixed above the bottom
  navigation (bottom = 73px + safe-area + 10px; measured bottom 761px at
  vh 844, nav top 771px), max-height 52dvh with internal scroll.
- Collapse toggle in the sheet header (selection preserved while
  collapsed); empty state hidden on mobile so the graph stays usable.
- Graph height `44dvh` (min 300px); 44px touch targets retained.

### Graph interaction polish
- Tweened zoom/fit/reset/center (220 ms ease-out; instant under
  `prefers-reduced-motion`); wheel zoom cancels tween and keeps the
  cursor focal point; pinch keeps the gesture midpoint focal point.
- Zoom percentage indicator (aria-hidden visual twin of the transform).
- Hover/focus ring strengthening; keyboard nodes unchanged
  (Tab + Enter/Space, arrows pan, +/- zoom).
- Node drag vs click separation retained (5px threshold; pan starts only
  on background, so node taps never pan accidentally).

### Expanded / fullscreen mode
- Expand button in the graph toolbar; section becomes a fixed
  viewport-filling workspace (graph + side detail on desktop, sheet on
  mobile) and also requests native fullscreen when available (class
  fallback covers iOS Safari, which lacks element fullscreen).
- Escape exits (also synced via `fullscreenchange`); body scroll locked
  while expanded; graph state (selection/search/zoom) is preserved
  because the same component instance stays mounted.

## Browser compatibility

- Verified in Chromium (desktop 1440px, tablet 1024/768px via earlier
  layout sweeps, mobile 320-414px emulations) in EN/FR/AR, light and
  dark color schemes. **Not verified on a physical iPhone/Android**
  (no device available; iOS Safari fullscreen falls back to the
  fixed-position workspace by design). Touch pinch verified with
  synthetic two-pointer events in Chromium.

## Automated tests

- `DnaGraph.test.jsx`: +async tween-aware zoom/reset/fit and expand
  button callback tests (8 tests in file).
- Full suites: frontend **75/75**, backend **305/305** (unchanged code),
  production build OK. No network/AI calls in graph tests (mocked props).

## Production verification (real site, existing session, read-only)

- Desktop: 8 nodes / 7 edges on `c2`; click selects + highlights;
  zoom % 83% -> 103% after Zoom-in; Expand enters `.dna-expanded`,
  Escape exits; source-evidence `<details>` present.
- Mobile 390px: 8 nodes; sheet bottom 761px vs nav top 771px (no overlap,
  no page overflow, scrollW == vw).
- Dark scheme: detail surface `#0b1e45` with `#dbe7ff` text; graph
  surface `#081736` — measured live.
- Console: no errors. Network: only the initial read GET
  `knowledge-dna`; interactions made **zero** AI/generation requests.
- Deployment: Vercel READY `8fa6f86`, production domain asset equals the
  local build of that commit; Render live `8fa6f86`, health 200
  (backend code unchanged by this commit).

## Remaining limitations

- Physical-device pinch/scroll behaviour unverified (synthetic events only).
- iOS Safari has no element fullscreen API: expanded mode there is the
  fixed-position workspace (functionally equivalent, no browser chrome hiding).
- Mastery colors remain the discriminating signal for node fill, always
  paired with text labels/legend (not color-only communication).
