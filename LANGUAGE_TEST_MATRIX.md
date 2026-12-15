# Language Test Matrix — 2026-12-15

Legend: PASS = opened/inspected in Chrome (or automated equivalent where
noted), FAIL = defect found (fixed ones noted), NOT VERIFIED = not opened
in that configuration. Local = seeded local account + production c2 copy;
Prod = production site with owner's existing session (read-only unless noted).

| Page | EN | FR | AR | RTL | Desktop | Mobile | Functional | Local | Prod |
|---|---|---|---|---|---|---|---|---|---|
| Login/Register | PASS | PASS (auth tr3 + suite) | PASS (suite) | PASS suite | PASS | PASS | PASS | PASS | PASS (load) |
| Onboarding (4 steps) | PASS | PASS (code+suite) | PASS (code+suite) | NOT VERIFIED visual | PASS | NOT VERIFIED | PASS (suite) | PASS | NOT VERIFIED |
| Dashboard | PASS | PASS sweep | PASS sweep | PASS | PASS | PASS (prior round) | PASS | PASS | PASS (sidebar FR/AR) |
| Course library + upload | PASS | PASS sweep | PASS sweep | PASS | PASS | PASS (prior round) | PASS | PASS | PASS |
| Course Overview | PASS | PASS tabs sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS (DNA round) | PASS | PASS | PASS (DNA round) |
| Revision notes | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS prior | PASS | PASS | NOT VERIFIED |
| Practice quiz (fixture) | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS prior | PASS (suite) | PASS | NOT VERIFIED |
| Course AI Tutor | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS prior | PASS | PASS + AI calls | FAIL once (see AI report) |
| Knowledge DNA | PASS | PASS | PASS (nodes+click) | PASS | PASS | PASS | PASS | PASS | PASS (nodes/click/zoom, mobile) |
| Mistake Detective (tab) | PASS (suite) | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS (suite) | PASS prior | PASS (suite) | PASS | NOT VERIFIED |
| Global AI Tutor | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS prior | PASS | PASS + AI calls | NOT VERIFIED |
| Teach Back AI | PASS (suite) | PASS (suite) | PASS (suite) | NOT VERIFIED | PASS | NOT VERIFIED | PASS (suite) | PASS (suite) | NOT VERIFIED |
| Study Plan & Exam Rescue | PASS | PASS sweep | PASS sidebar | PASS | PASS | PASS prior | PASS (toggle verified prod) | PASS | PASS (FR+toggle) |
| Search | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS prior | PASS | PASS | NOT VERIFIED |
| Progress | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | PASS prior | PASS (suite) | PASS | NOT VERIFIED |
| Export Center & Offline Pack | PASS | PASS sweep | PASS sidebar | PASS | PASS | PASS prior | PASS (suite) | PASS | PASS (FR) |
| Preferences | PASS | PASS sweep | NOT VERIFIED | NOT VERIFIED | PASS | NOT VERIFIED | PASS | PASS | NOT VERIFIED |
| Sidebar/drawer/bottom nav | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS | PASS |

Notes:
- "PASS (suite)" = covered by automated frontend tests (mocked API) in
  that language configuration, not a live Chrome language pass.
- Mobile rows rely on the previous round's 320-414px sweeps for layout;
  language sweeps this round were desktop-width except DNA (390px).
- The one FAIL: production AI Tutor stream returned "temporarily
  unavailable" at verification time (provider chain cooldown, 0 assistant
  messages persisted). Local real calls in EN/FR/AR all passed.
