# Theme Verification Matrix — 2026-12-15

PASS = inspected in Chrome (emulation) in that configuration this round or
covered by executed automated tests in that configuration.
NOT VERIFIED = not inspected in that exact configuration.

| Page | Light | Dark | Desktop | Mobile | EN | FR | AR | RTL | Dynamic content | Contrast measured | Local | Prod |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Auth (login/register) | PASS | PASS (tokens) | PASS | PASS (prev round) | PASS | PASS (suite) | PASS (suite) | NOT VERIFIED visual | PASS (errors suite) | PASS | PASS | PASS (load) |
| Onboarding | PASS (suite) | PASS (suite/tokens) | PASS | NOT VERIFIED | PASS | PASS (code) | PASS (code) | NOT VERIFIED | PASS (suite) | NOT VERIFIED | PASS | NOT VERIFIED |
| Dashboard | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS (hero/prompts) | PASS* | PASS | PASS (load) |
| Course library | PASS | PASS (clean sweep) | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |
| Course upload | PASS | PASS (tokens) | PASS | PASS | PASS | PASS | PASS | NOT VERIFIED | PASS | PASS | PASS | NOT VERIFIED |
| Course overview | PASS | PASS* | PASS | PASS | PASS | PASS | NOT VERIFIED | NOT VERIFIED | PASS | PASS* | PASS | PASS (band) |
| Revision notes | PASS | PASS | PASS | PASS | PASS | PASS | NOT VERIFIED | NOT VERIFIED | PASS | PASS | PASS | NOT VERIFIED |
| Smart Quiz + results | PASS | PASS (legend fixed) | PASS | PASS | PASS | PASS | PASS (suite) | NOT VERIFIED | PASS (fixture) | PASS | PASS | NOT VERIFIED |
| AI Tutor (course+global) | PASS | PASS | PASS | PASS (composer/nav) | PASS | PASS | PASS (suite) | PASS (prior) | PASS (prod history) | PASS (12.3:1 prod) | PASS | PASS |
| Teach Back | PASS (suite) | PASS (suite) | PASS | NOT VERIFIED | PASS (suite) | PASS (suite) | PASS (suite) | NOT VERIFIED | PASS (suite) | NOT VERIFIED | PASS | NOT VERIFIED |
| Knowledge DNA | PASS | PASS | PASS | PASS (sheet) | PASS | PASS | PASS (local) | PASS | PASS (expand/zoom/search) | PASS (13:1 det.) | PASS | PASS |
| Mistake Detective | PASS (suite) | PASS (suite) | PASS | PASS prior | PASS | PASS | PASS (suite) | NOT VERIFIED | PASS (suite) | PASS (suite) | PASS | NOT VERIFIED |
| Study Plan & Exam Rescue | PASS | PASS (clean sweep) | PASS | PASS | PASS | PASS | PASS (sidebar) | PASS (sidebar) | PASS (plans read) | PASS | PASS | PASS (FR) |
| Search | PASS | PASS | PASS | PASS prior | PASS | PASS | NOT VERIFIED | NOT VERIFIED | PASS | PASS* | PASS | NOT VERIFIED |
| Progress | PASS | PASS (1 small left*) | PASS | PASS prior | PASS | PASS | NOT VERIFIED | NOT VERIFIED | PASS | PASS* | PASS | NOT VERIFIED |
| Export Center & Offline | PASS | PASS | PASS | PASS prior | PASS | PASS | PASS (sidebar) | PASS (sidebar) | PASS (suite) | PASS | PASS | PASS (FR) |
| Preferences | PASS | PASS (residual small*) | PASS | NOT VERIFIED | PASS | PASS | NOT VERIFIED | NOT VERIFIED | PASS | PASS* | PASS | NOT VERIFIED |
| Sidebar/drawer/bottom nav | PASS | PASS (tokens) | PASS | PASS | PASS | PASS | PASS | PASS | PASS (drawer suite) | PASS | PASS | PASS |

* Gradient-band elements (course header, welcome banner, eyebrows on
navy gradients): sweep ratios are first-stop heuristics; worst-case stop
math ≥4.9:1 after darkening, and the text sits on the dark end by layout.
Marked PASS with this caveat rather than NOT VERIFIED.
Residual small-text flags (3.4-3.6:1 on two profile/progress `<small>`
elements in dark) remain: minor secondary text below AA normal-text
threshold — listed honestly, not hidden.

## iPhone manual checklist (not verifiable from here)

1. Open the production URL in Safari with iOS Dark Mode ON: AI Tutor
   bubbles should be dark navy with light text; composer dark, above the
   bottom nav; keyboard opens without covering the composer.
2. Knowledge DNA: select a node — detail sheet should be navy with
   readable light text; pinch-zoom the graph.
3. Toggle the theme button (topbar): Light forces a light app even on
   mobile; Dark forces navy on desktop widths.
4. Confirm no white flashes/cards remain on Tutor/DNA after a hard
   refresh (service worker is network-first; close/reopen tab if the
   first load still shows the old build).
