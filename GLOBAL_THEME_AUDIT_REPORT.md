# Global Theme Audit Report — 2026-12-15

Commit: `b16f0c5` (+ reports) on `ui/ux-premium-polish`. No dependencies
added. **Zero Groq/AI calls** for this entire task (read-only inspection
of existing conversations/content only).

## Original reported problems

On a real iPhone: AI Tutor showed a dark navy page with white response
cards and extremely pale blue text; white composer inconsistent with the
surroundings; Knowledge DNA selected-concept card showed pale text on
white. (These are real defects, reproduced by causal analysis below.)

## Root cause (structural, not two isolated pages)

1. **The app has an intentional always-dark mobile theme.** At ≤690px, a
   CSS block (former lines ~1788-1830) paints the page navy
   (`body #050e26`, text `#dbe7ff/#c7d7f2`, surfaces `#0b1e45`) as the
   mobile design.
2. **Later CSS re-hardcodes white surfaces.** The "premium layer" and
   many component rules further down the cascade set
   `background:#fff` on `.ai-bubble`, `.chat-form`, `.option`,
   `.search-box`, `.stat-card`, `.library-card`, topbar, etc. Equal
   specificity + later order beat the mobile dark block, while text
   color inheritance still came from the navy theme — precisely
   light-text-on-white.
3. **Dozens of hardcoded ink colors** (`color:#182842`, `#253653`,
   `#223451`, heading/strong rules in tutor rail, quiz legend, profile,
   mistake cards…) made dark-theme text dark-on-dark wherever surfaces
   *did* adapt (26 occurrences swept).
4. **No OS dark-scheme support at all** on desktop/tablet: the app was
   light-only there, so OS-dark phones in a desktop-width context (or
   forced-dark browser features) produced the same class of mismatch.
5. DNA detail card (previous round) used fixed `#fff`; its text inherited
   the mobile-navy paragraph color (#c7d7f2) → pale on white.

The defect class is therefore: *foreground and background chosen in
different places/under different assumptions*. The fix is architectural:
single semantic token layer (below), components consume tokens only.

## Shared theme architecture implemented

`frontend/src/styles.css` `:root`:

```css
--bg:#f5f7fc; --surface:#fff; --surface-2:#eef3ff; --ink:#182842;
--ink-2:#3848c9; --muted:#596b83; --line:#dbe3ef; --input-bg:#fff;
--bubble-ai:#fff; --bubble-ai-ink:#182842; --chip:#eef3ff;
--code-bg:#0b1e45; --code-ink:#dbe7ff; --link:#2f6bff; --focus:#3b62f3;
color-scheme: light;
```

Dark values (same navy family as the app's existing dark surfaces)
activate via three triggers, all writing the same tokens:
`@media (prefers-color-scheme: dark)` (unless forced light),
`:root[data-theme="dark"]`, and `@media (max-width:690px)` (the existing
mobile navy theme — now token-driven instead of hardcoded hexes).
`color-scheme: light dark` meta + CSS prevents UA algorithmic
forced-darkening from mangling author colors.

Rewired to tokens (light-mode rendering unchanged — token values equal
the previous hexes): `:root`/`body`, shared inputs + placeholders,
`.surface`/`.inner-card`, mobile navy block colors, `.ai-bubble`
(all three rules), `.chat-form` (all), `.option`, `.search-box`,
`.course-row`, topbar + language select, `.stat-card`, `.library-card`,
`.task-row`, `.segmented`, `.tabs` track/active, `.search-chip`,
`.mistake-answers`, `.mistake-donut`, `.code-copy`, `.task-box`,
skip-link, notice bar, onboarding card, code blocks + inline code,
source-pill, upload-steps, and a global ink sweep
(`#182842`×14, `#253653`×10, `#223451`, `#33507e`, `#455572`… →
`var(--ink)`/`var(--muted)`/`var(--link)`); borders tokenized to
`var(--line)`. DNA tokens now alias the globals
(`--dna-surface:var(--surface)` etc.), retaining only DNA-specific
edge/mastery hues.

Tinted alert backgrounds (amber/red tints with dark text) deliberately
kept: they are readable in both schemes by construction.

## Theme toggle + persistence + flash prevention

- Topbar toggle button (Sun/Moon) cycles System → Light → Dark;
  explicit choices write `:root[data-theme]` + `localStorage
  (studypilot.theme)`; System removes both (media query governs).
- `frontend/index.html`: inline pre-paint script applies the stored
  choice before first render (no theme flash); `color-scheme` meta set.
- Switching is pure CSS-token driven: instant, route/course/conversation/
  selection preserved, zero network/AI requests (verified in network log).
- Mobile ≤690px follows the same rule: forced Light overrides the navy
  mobile theme via tokens (the mobile block now consumes tokens).

## Mobile AI Tutor layoutfixes

- Composer (sticky) sits exactly above the fixed bottom nav
  (measured bottom == nav top at 390×844, 0px overlap) in both schemes.
- Chat feed bottom clearance via main-content padding
  (73px nav + safe-area) — final message scrolls fully into view.
- AI bubbles: dark surface `#0d2350` with `#dbe7ff` text on mobile/navy
  and dark-scheme contexts (measured ratio 12.3:1 on production);
  user bubbles keep the brand gradient with white text.
- Placeholder uses `--muted` token (readable in both schemes);
  input is `flex:1; min-width:0` so long placeholder text truncates
  inside the pill instead of overflowing.

## Affected pages discovered & repaired

Confirmed defects fixed beyond the two reported pages (all from the same
split fg/bg cause): quiz options + question legend, tutor rail headings
and prompt buttons, segmented controls (Custom/Teach Back/Exam Rescue),
library cards + meta, stat cards/labels, search box, topbar language
select, skip-link, notice bar, onboarding card, mistake answers/donut,
profile strip, task rows, perf/activity text, course-band tab pills
(darkened backing), footer, page-heading intros, eyebrows, source
lines. Sweeps continued until remaining flags were only gradient-band
measurements (see Limitations).

## Actual contrast measurements (Chrome, alpha-composited effective bg)

Light desktop (spot pairs): detail/body 14.78:1, muted 6.51:1,
pills/chips 13.3:1, node labels 11.6:1, inputs 14.78:1.
Dark desktop: body/headings 13.13:1, muted 8.63:1, pill/chip 12.28:1,
quote 14.24:1, node labels 14.24:1.
Production mobile dark: AI bubble text **12.3:1**, composer flush above
nav (771/771), DNA detail 13.13:1 (local), no page overflow.
Automated sweep (direct-text elements, 4.5:1 normal / 3:1 large):
after fixes, remaining flags are only elements on navy gradient bands
where the script's first-stop heuristic misestimates (see Limitations);
non-gradient pages sweep clean in both schemes.

## Automated tests

- New regression tests: theme toggle cycle + persistence + data-theme;
  static token guard (no hardcoded `#fff` on `.ai-bubble`/`.chat-form`,
  dark token blocks present).
- Suites: frontend **77/77**, backend **305/305** (unchanged code),
  `manage.py check` clean, production build OK.

## Production verification

Deployed `b16f0c5` (Vercel domain asset verified; Render live, health
200). On the real site with the owner's existing session: mobile dark
AI Tutor history readable (12.3:1), composer above bottom nav, DNA
graph/detail themed correctly, no console errors, only GET network
requests during theme/layout inspection. Service worker is
network-first with `skipWaiting` (no stale-shell risk; update() called
on register) — no SW change needed.

## Browser compatibility

Verified: Chromium desktop/tablet/phone emulation in light + dark
schemes, EN/FR/AR (previous rounds), RTL. **Not verified**: physical
iPhone/Safari (no device available) — see manual checklist in
THEME_VERIFICATION_MATRIX.md. Declaring `color-scheme: light dark` plus
authored dark tokens is the standards-based defense against iOS forced
darkening; residual risk is limited to UA quirks that emulation cannot
reproduce.

## Remaining limitations

- Gradient-band text (course header, welcome banner) is measured by
  first-stop heuristic; worst-case stops were darkened (band gradient
  end `#0e9fd8`, pill backings deepened) and left-side text sits on
  `#0a2fa3` (≥6:1 by stop math), but a pixel-sampled audit was not done.
- Desktop dark scheme is new (previously light-only >690px): surfaces
  not yet tokenized (tinted alerts, decorative gradients, brand
  gradients) intentionally keep their colors; all were contrast-checked
  readable in the sweep.
- The toggle's icon state derives from the stored mode + media query at
  render time; flipping the OS theme while the app stays open recolors
  instantly via CSS but the icon may lag until next render.
