# StudyPilot AI — Final Production Readiness Audit

Date: 2026-12-14. Context: hackathon judging (small judge pool, free tiers).
Evidence types are labelled per claim: **[Chrome]** real browser,
**[API]** real HTTP against the running server, **[auto]** automated suites,
**[mock]** mocked-transport tests.

## 1. Provider verification (all three operational)

- **Groq**: 14/14 per-feature keys present; served most workflow steps.
  Free ceilings observed in headers: 8,000 tok/min, 100 req/min per model;
  daily caps hit 2026-12-13 (resets ≈21:27–21:58 UTC). **[API]**
- **Gemini**: previous key's project was free-tier-ineligible
  (`403 PERMISSION_DENIED` on every generation, `models.list` misleadingly
  200 — Google docs confirm listing only validates key existence).
  The user created a personal-account project/key; verified live:
  direct adapter call `{'status': 'ok'}` and routed call OK. **[API]**
  Cooldowns cleared before testing (2 DB scopes); park after a future
  403 is 1 h.
- **OpenRouter**: key restored by the user after an accidental `.env`
  paste corrupted it (detected during this audit; file cleaned, backup in
  `/tmp/opencode/env-backup-pre-cleanup`). Key valid
  (`is_free_tier: true`, usage 0 via `/auth/key`). Free models
  (`z-ai/glm-5.3:free`, `google/gemma-4-31b-it:free`) returned upstream
  429s at audit time while serving earlier the same day (Exam Rescue
  12.5 s/41.4 s live) — treated as opportunistic capacity; router falls
  back automatically. **[API]**
- Model selection: per-feature provider order (see
  AI_MULTI_PROVIDER_REPORT.md), health-adaptive at runtime (cooldown
  demotion, exhausted-model skip, soonest-retry error selection).

## 2. Real sequential Chrome testing **[Chrome]**

Isolated browser context, dedicated test account (deleted afterwards;
user's own account untouched):
- Login, 4-step onboarding completed in UI (goal, subjects, language/time).
- Dashboard correct; course created via API appeared with real progress
  (XP, accuracy, achievements updated after API workflow).
- Course Overview: 3 section summaries + 12 concepts, verbatim source
  quotes under each — accurate against the uploaded text.
- Knowledge DNA tab and Mistake Detective tab open correctly.
- Language switch EN→FR→EN re-renders UI (nav, tabs, detective copy).
- AI Tutor tab: prior exchanges render with citations ([S2]/[S8],
  "Course-based" badge); a new UI question showed the user bubble
  immediately, "Your tutor is thinking…" status, send disabled while
  streaming, then a correct cited answer (Rubisco → S2).
- Console: **zero errors/warnings**; network: only 200/304 in the session.
- Fixed during audit: `/api/status/` reported `demonstration` (preview
  banner falsely claiming AI unavailable) because it didn't understand
  the multi-provider router. Now reports `live` when any candidate per
  feature is configured; regression test added. Banner verified gone
  after reload.

## 3. Sequential API workflow **[API]** (fresh account, science course 12.5k chars)

All steps consecutively, no resets/restarts between features; UI-style
single retry on temporary 429 used by the script (1 retry total):

| Step | Time | HTTP | Notes |
|---|---|---|---|
| Register / Upload | 0.4 s | 201/202 | background analysis |
| Course Analysis (3 chunks) | 93.4 s | 200 | Gemini→OpenRouter(429)→Groq; TPM-bound |
| Smart Quiz (10 Q) | 75.9 s | 200 | ready; explanations present |
| Quiz Submit (2/10) | 0.1 s | 200 | first-option answers |
| Manual Quiz (5 Q) | 20.2 s | 200 | sync path |
| AI Tutor | 62.8 s | 200 | non-stream API; UI stream is progressive (§2) |
| Tutor greeting (FR) | 0.1 s | 200 | no provider call (social shortcut) |
| Knowledge DNA | 134.1 s | 200 | slowest step; multi-provider fallthrough |
| Follow-ups / Weaknesses / Recommendations / Study Plan | 1.6–9.4 s | 200 | |
| Mistake Detective GET | 0.1 s | 200 | 8 wrong items, statuses intact |
| Mistake Diagnosis | 79.3 s | 200 | OpenRouter primary → fallbacks |
| Corrective Generate | 22.8 s (1 retry) | 200 | linked to original mistake |
| Corrective Submit | 0.1 s | 200 | status → in_progress (correct: <75%) |
| Detective after corrective | 0.1 s | 200 | default still original attempt; other 7 mistakes unresolved |
| Teach Back | 1.6 s | 200 | complete evaluation + follow-up |
| Exam Rescue | 10.9 s | 200 | |
| Offline Study Pack | 8.6 s | 200 | |

Earlier same-day runs (baselines): Groq-only analysis 93–168 s, smart quiz
76–286 s, tutor one 37.7 s failure (script without retry), DNA/diagnosis
429s at 5–10 s waits. Concurrent mini-test: 3 parallel tutor calls all
200 (1.4/13.5/2.3 s). **[API]**

Quality spot-checks on actual outputs: analysis summaries/concepts match
source verbatim quotes; quiz explanations present and correct on sampled
items; tutor answers cite [S2]/[S8] accurately; teach-back feedback
complete; corrective tracking exact. Near-duplicate concepts can appear
when a course itself repeats sections (dedupe is by exact title).

## 4. Document formats & OCR

- All extractors (PDF/DOCX/PPTX/XLSX/ODT/ODS/ODP/TXT/MD/CSV/TSV/images,
  legacy DOC/PPT/XLS) covered by automated suite **[auto]**
  (`test_documents.py`, `test_ocr.py` green in full run).
- Live-verified in earlier sessions: digital PDF, scanned PDF via OCR
  (Tesseract/RapidOCR fallback), mixed thin-page PDF (`c2 - NoSQL.pdf`
  classification regression), DOCX/PPTX/XLSX tutor attachments.
- This audit re-used the TXT path live; no new format-specific live calls
  were burned. Google Drive import: tested path is the not-configured
  localized hint (no service account configured) **[auto]**.

## 5. Bugs found & fixed this audit

1. `/api/status/` false "demonstration" with router services → fixed +
   regression test (`test_status_live_when_any_router_candidate_is_configured`).
2. `.env` corruption from an accidental paste (prose overwrote the
   OpenRouter line): detected via key-length/format checks, file cleaned
   to legitimate assignments only (backup kept), user re-pasted key,
   verified format `sk-or-v1-…` (73 chars) and free-tier status.
3. (Carried from prior work, re-verified here): chain skip of cooled
   models, soonest-retry error selection, per-candidate completion
   budgets, smart-quiz 20-question cap, per-feature token-estimate caps,
   threshold cap at 70% of bucket, daily-limit no-poll frontend policy.

## 6. Test results

- Backend: **270/270 passed** (269 prior + 1 new status regression).
- Frontend: **59/59 passed**. Production build: **pass**.
- Total preserved/grown: **329 passing** (was 328).
- Chrome: §2. API sequential: §3. Everything else labelled **[auto]/[mock]**.

## 7. Remaining limitations (honest)

0. ~~OpenRouter key empty in `.env`~~ **Resolved same day**: user
   re-pasted the key; format and free-tier status re-verified
   (`sk-or-v1-…`, `/auth/key` 200). A format guard now ignores malformed
   keys with a log warning, and AGENTS.md forbids prose pastes into
   `.env`. Remaining OpenRouter failures are upstream free-model 429s,
   absorbed by fallback.

- Groq free TPM (8k/min) still bounds analysis/quiz latency when Gemini
  or OpenRouter are momentarily saturated (analysis 93 s, DNA 134 s in
  the final run). Targets (analysis 10–30 s) need a quiet Groq minute or
  healthy Gemini/OpenRouter capacity at that moment.
- OpenRouter `:free` upstreams return bare 429s under load; capacity is
  opportunistic, never guaranteed.
- Gemini free-tier eligibility is project-level (Google-side); verified
  working with the new personal project key.
- The original incident-day HTTP 400 remains unattributable (terminal
  stdout lost); servers now log to files.
- Document-format/OCR live coverage rests on prior sessions + automated
  suites (§4), not re-burned quota in this audit.

## 8. Personal testing checklist (~15 min)

1. Restart check: app at http://127.0.0.1:5173 should show **no** preview
   banner (mode live). If it does, hard-refresh once.
2. Sign in with your account; open any course → Overview.
3. Upload a small PDF/TXT → watch analysis progress complete.
4. Practice quiz tab → Smart quiz → wait for questions (60 s rule intact)
   → answer & submit → check explanations/citations.
5. AI Tutor tab → ask one question (bubble appears instantly, streamed).
6. Teach Back mode → explain a concept → feedback + follow-up + no
   "(provisoire)".
7. Knowledge DNA tab → Generate if empty.
8. Sidebar Mistake Detective → open a mistake → Corrective practice →
   submit → Back to original quiz shows updated status; original
   mistakes still listed.
9. Sidebar Exam Rescue → generate a plan (120 min → tasks fill the time).
10. Language switcher FR/AR spot-check; refresh page mid-quiz (progress
    survives).

## Addendum — second verification pass (same day)

Root-cause work on the slow steps from §3, then a fresh sequential run
(same script, fresh account, no quota resets between features):

| Step | Before | After | Cause fixed |
|---|---|---|---|
| AI Tutor (API) | 62.8 s | 1.9 s | Non-last chain models no longer sleep-retry 429s in-request (`sleep_on_429` only on last model); cooled models skipped instantly |
| Knowledge DNA | 134.1 s | 2.5 s | Same fail-fast + Gemini healthy |
| Mistake Diagnosis | 79.3 s | 12.7 s | Same |
| Smart Quiz | 75.9 s | 117.3 s | Variance: 14 questions planned (was 10), Groq TPM contention; 60 s rule intact in UI |
| Course Analysis | 93.4 s | 289.1 s step | Step includes queueing behind a resumed prior course after a process restart (worker is sequential); pure Gemini chunk call measured 0.9 s |
| Weaknesses | 6.2 s | 68.3 s | Provider fallthrough waits that run (Groq TPM) |
| Offline Pack | 8.6 s | 85.7 s (1 retry) | 429 retry-after respected, then success |

New defects found & fixed in this pass (real calls):
- **Thin-section analysis rejection**: `c2 - NoSQL.pdf` first chunk
  (title/contents) legitimately has no revision notes → validation
  failed the whole course. Revision notes are now tolerant-empty;
  invalid chunks get a bounded worker retry (3) through the router
  instead of terminal failure. Verified live: NoSQL analysis completes
  (19 concepts, verbatim French quotes, code examples preserved).
- **Tutor meta-question misrouting**: "What is this course about?" on a
  tiny scanned course was deemed unrelated (no lexical overlap) and
  answered with "I don't have access…". Course-self phrases
  (this course / ce cours / المقرر) now stay course-scoped. Verified live
  on the OCR course.
- **`.env` corruption**: a paste overwrote the OpenRouter key line and
  appended ~300 prose lines. File cleaned (backup in
  `/tmp/opencode/env-backup-pre-cleanup`), format guard added (malformed
  keys ignored with a warning, never logged), AGENTS.md hygiene rules
  added. The user re-pasted the key; format re-verified
  (`sk-or-v1-…`, free tier). Remaining OpenRouter 429s are upstream
  free-model saturation, absorbed by fallback.
- **Scanned PDF live**: image-only PDF → OCR extraction (309 chars) →
  analysis ready in 8.2 s. **[API]**

Chrome second pass: login/onboarding (second test account), dashboard,
course overview (NoSQL, Arabic UI), quiz/tutor tabs, FR + AR switches —
zero console errors throughout. Test accounts deleted afterwards.

Suites after all fixes: backend **273/273**, frontend **59/59**, build
pass (332 total; +3 regression tests this pass).

## Addendum — analysis progress synchronization fix (same day)

User-reported: frontend progress frozen at 21–31% after PDF upload while
backend analysis completed; only Ctrl+Shift+R revealed the result.
Reproduced live in Chrome with two accounts (library card stuck at
"Preparing · 50%" while backend was ready; course page frozen at the
extraction percentage).

**Root cause**: the App-level polling effect only ran for statuses
`queued|processing`. PDF courses transition `extracting → processing`,
and the status change to `extracting` killed the poll timer permanently
(unchanged status string afterwards never re-triggered the effect), so
the UI never learned about `ready` until a full reload refetched
courses. Service worker was ruled out (dev actively unregisters it).

**Fix**: include `extracting` in the pollable statuses
(`App.jsx` analysis poll effect) — the only code change; no API,
backend, or design changes.

**Regression test**: `analysis progress keeps polling through
extracting to ready without a refresh` (mocked status sequence
extracting→processing→ready; fails without the fix, passes with it).

**Live verification after fix**: 60-page scanned PDF uploaded via API;
Chrome course page opened during extraction, then tracked
53% (library) → 25% → 50% → ready overview **without any page reload**,
correct OCR-derived summary displayed. Suites: backend **274/274**,
frontend **60/60**, build pass (334 total). AGENTS.md gained a permanent
rule: poll guards must include every non-terminal backend status.

## Addendum — quiz first-response latency (same day)

User report: Smart Quiz sat in background preparation showing
"resumes in about 28 seconds" with no questions ready. The job did
complete (~106 s), but the first batch was waiting behind the scheduler
reserve (background priority) for a bucket refill. Fix: the first
batch of a quiz job now runs at interactive priority
(`get_service("quiz", priority=0)` when no questions are saved yet);
resumed jobs keep background priority. Measured after the fix (real
Smart Quiz, 15 questions): **first questions at 5.5 s, complete ready
in 7.5 s**. Regression test:
`test_first_batch_uses_interactive_priority_resume_uses_background`.

### Quiz first-response latency (user report: ">90 s, no question")

Root causes measured in logs/DB, in order of impact:
1. **Scheduler reserve on batch 1** (background priority): first batch
   waited for a near-full bucket refill. Fixed: first batch interactive
   priority → measured first questions at **5.5 s** (run A) / **9.9 s**
   (run B, 5-question first batch by design now).
2. **In-request 429 sleeps per cooled model**: non-last chain models
   slept up to 90 s on cooldowns/`Retry-After` before failing over.
   Fixed: fail-fast everywhere except a provider's very last model,
   and the multi-provider router disables even that on non-last
   candidates. Measured: Tutor 62.8 s → 1.9 s, DNA 134 s → 2.5 s,
   Diagnosis 79 s → 12.7 s between the two sequential runs.
3. **Retry cycles every ~12 s** under simultaneous provider exhaustion
   burned 429s against RPM limits. Retry floor raised to 30 s in both
   worker retry paths (honest countdowns preserved).

Remaining variance is external: when Groq daily caps, OpenRouter
upstream 429s, and Gemini RPM limits coincide (observed 17:43–17:47
window), a full 8–15-question quiz still takes minutes to *complete*
(277 s worst measured), but first questions now arrive in ~6–26 s and
the 60 s Smart rule can finalize with what exists. No application-side
sleep remains on the critical path.

## 9. Verdict

**Ready for hackathon judging, with the capacity caveats in §7.**
Evidence: one complete sequential real workflow (all features HTTP 200,
quality spot-checked), Chrome session with zero console errors,
329 passing automated tests, production build green. No unresolved
application defects found in this audit beyond external free-tier
capacity variance, which the routing/fallback layer now absorbs
automatically instead of surfacing as failures.
