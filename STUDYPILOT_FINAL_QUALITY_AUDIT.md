# StudyPilot AI — Final Quality, Accuracy, Performance & Reliability Audit

Date: 2026-12-14. Scope: hackathon judging context (small number of judges,
free tiers only). Method: code inspection of the full pipeline, live
end-to-end judge simulations against the running server (fresh accounts,
real provider calls, counted), full automated suites. Live test data was
deleted afterwards (12 judge accounts, cascaded rows).

## 1. Problems discovered → root causes → corrections

### 1.1 Slow/stuck course analysis (~2 min for a short course) and quiz stuck in "preparation"
Root causes (measured, not assumed):
- Scheduler gate: background threshold `reserve(2500) + est` on an
  8,000-token/min Groq bucket deferred every sequential chunk/batch until a
  near-full refill; estimates also inflated output at a flat 2,000 tokens
  vs ~500–900 actual.
- Model chain: `_wait_for_cooldown` slept up to 90 s **per model** instead
  of falling through; `_ordered_chain` ignored DB-persisted cooldowns
  (forgotten on restart); a cooled primary could burn minutes.
- Smart Quiz plan requested 41 questions for a 12k-char course (many
  batches, quota burn).
Corrections:
- Background threshold capped at 70% of the bucket (never below est).
- Per-feature output caps in the estimator (analysis 900, quiz 1600,
  corrective 1200) with the worker-side mirror updated to match.
- Cooldown-aware chain ordering (DB + in-process) and immediate skip of
  cooled/deeply-drained models (`_model_unavailable`), with the surfaced
  error being the soonest genuine retry (`_pick_error`); synthesized skip
  errors never mask real retries (a job showed "retry in about 21148
  seconds" before this fix).
- Smart Quiz clamped to 5–20 questions (manual mode still allows up to 50
  by explicit choice).
- Global completion budget scaled per router candidate (was a flat 2 for
  the whole logical request, starving multi-provider fallbacks).

### 1.2 Tutor 37 s → failure; Knowledge DNA 429 loop
- Tutor: sequential cooldown sleeps across the Groq chain while the TPM
  bucket refilled; fixed by skip/demote logic above (tutor now 1.2–2.3 s
  when a healthy model exists; 21.3 s in one loaded run via fallback).
- DNA/diagnosis: immediate 429s with 5–10 s waits when all providers were
  momentarily TPM-limited. The frontend previously also **polled daily
  limits every 30 s**; fixed earlier: daily/quota-exceeded surfaces
  immediately with the localized message + provider retry time, temporary
  waits honor the real `retry_after` within the 240 s budget.

### 1.3 HTTP 400 in browser console (incident report)
The incident server's stdout was a terminal (not a file), so the exact 400
request is **not recoverable from logs** — stated honestly rather than
guessed. In the reproduced runs, candidate 400s are the API's coded
`invalid_input`/`context_too_large` responses (e.g. quiz finalize on an
empty job returns 409, course-not-ready returns 409). No 400 was observed
in the final E2E runs (all steps 200 except two deliberate 409 probes on a
failed-analysis course). Servers are now run with file logs.

### 1.4 Gemini 403 (new)
Configured key's project: "The Gemini API free tier is not available for
this project" (verified live, both models). Not a code defect: the router
now parks Gemini scopes in a 6 h cooldown after the first 403 and routes
around it; zero repeated doomed calls (verified in DB quota rows).

### 1.5 Prompt defect
`mistake_diagnosis` prompt ended with an orphan fragment
("contiguous excerpts from the course text.") from an earlier edit —
completed into a proper grounding instruction.

## 2. Educational quality findings & improvements

Analysis pipeline (inspected end-to-end):
- Extraction: magic-byte format detection, per-page/slide/sheet units joined
  with form-feeds (citations derive page numbers from separators), scanned
  pages routed to OCR; coverage-based digital/scanned classification.
  Nothing is silently dropped except page furniture, which the prompt
  explicitly ignores.
- Chunking: 4,000-char sections split at word boundaries without rewriting;
  per-section analysis persisted after each validated chunk (resumable).
- Assembly: per-section summaries kept with section numbers (no invented
  whole-course synthesis), concepts/revision notes deduplicated by title,
  definitions deduplicated by term. Frontend renders per-section headings.
- Citations: every generated item must cite a verbatim passage
  (server-side validation; supporting-passage recovery ≥50% coverage;
  otherwise honestly labelled general knowledge for teach-back/tutor).

Improvements applied (bounded, no schema change):
- Analysis prompt now requires preserving essential code snippets,
  formulas, and worked examples **verbatim** inside concept details, and
  revision notes to include formulas/examinable points/common mistakes
  when supported.
- Quiz prompt now requires, for programming sources, at least one
  code-output/comprehension question, and for math/science at least one
  calculation/application question when supported. Existing strengths
  kept: plausible distractors, why-the-distractor-is-wrong explanations,
  per-facet uniqueness, duplicate suppression, deterministic option
  shuffling (position-bias fix), tolerant per-question validation.
- Teach Back prompt (previous fix): course-first judging, credit for
  correct-but-absent general knowledge, explicit correction recognition,
  session history (explanations, corrections, follow-ups) rebuilt from
  persisted turns and fed to the model.
- Mistake Detective (previous fixes): diagnoses are cached per
  attempt+question (no repeat provider calls), corrective practice is
  linked to the exact original mistake with independent
  unresolved → in-progress → corrected (≥75%) tracking, original attempts
  are never replaced (selector shows title·type·date·score).

Not changed (verified sound): grounded validation everywhere, localized
error contract (codes → en/fr/ar copy, no provider details to students),
tutor prompt (course-first evidence, general knowledge labelled, code/math
formatting, key takeaway), DNA prerequisite constraints (0–2 per concept),
Exam Rescue time budgeting (90–100% of available minutes, rest caps).

## 3. Measured live results (real provider calls, fresh accounts)

Final code, science course (12.5k chars, background chunked analysis),
all steps HTTP 200, consecutively, no resets/restarts between features:

| Step | Time | HTTP | Notes |
|---|---|---|---|
| Register + upload (202) | 0.4 s | 201/202 | background analysis queued |
| Analysis (3 chunks) | 123.5 s | 200 | Gemini parked (403 project tier); OpenRouter 429s→Groq TPM waits |
| Smart quiz (plan+10 Q) | 25.4 s | 202→ready | was 286 s before fixes |
| Quiz submit | 0.1 s | 200 | 2/10 (first-option answers) |
| AI Tutor | 21.3 s | 200 | Groq fallback model served |
| Knowledge DNA | 10.8 s | 200 | |
| Mistake Detective GET | 0.1 s | 200 | 8 wrong items, statuses intact |
| Mistake Diagnosis | 9.1 s | 200 | OpenRouter primary |
| Teach Back | 1.7 s | 200 | |
| Exam Rescue | 41.4 s | 200 | OpenRouter primary, one slow generation |

Concurrent mini-test (3 parallel tutor calls, same judge account):
3/3 HTTP 200 in 1.4 s / 13.5 s / 2.3 s.

Earlier same-day runs (pre-fix baselines, for honesty): Groq-only analysis
93–168 s; smart quiz 76–286 s; tutor one 37.7 s failure (no-retry script;
UI auto-retry recovers), DNA/diagnosis 429s at 5–10 s retry waits.

Provider usage observed (quota-snapshot deltas are approximate across
minute-window resets): analysis ~3–4 calls, quiz ~3–5 calls incl. smart
plan, tutor/diagnosis/teach-back/exam 1–2 calls each. OpenRouter served
Exam Rescue live; Gemini served nothing (project tier, §1.4).

## 4. Quotas observed (provider headers, `AiQuotaState`)

- Groq free: 8,000 tokens/min and 100 requests/min per model
  (qwen/qwen3.8-27b, openai/gpt-oss-20b/120b); daily token caps were hit
  2026-12-13 with resets ≈21:27–21:58 UTC.
- Gemini: configured project has **no free tier** (403). Effective
  capacity 0 until the user enables billing/free-tier eligibility in
  Google AI Studio for that project.
- OpenRouter `:free`: works, but free models rate-limit aggressively
  under burst (429s observed on glm-5.3/gemma under load); treat as
  opportunistic secondary capacity.

Capacity verdict (honest): with Gemini unavailable, Groq's 8k TPM is the
binding constraint. Two full judge workflows per day are achievable
(observed: multiple complete workflows in one day subject to minute/daily
windows), but analysis of a 12k-char course will still take ~1–3 minutes
when Groq is saturated by prior features in the same minute. No run
required manual quota resets, restarts, or cache clearing between steps.

## 5. Test results (automated, this session)

- Backend full suite: **269/269 passed** (includes 17 new multi-provider
  tests + scheduler/chain regressions; mocked transports, no live calls).
- Frontend full suite: **59/59 passed** (one timing-flaky failure under
  parallel-suite CPU load, clean on rerun).
- Production build: **pass**. `makemigrations --check` clean; no schema
  changes in this session (scheduler/provider work is code-only, plus the
  earlier corrective-link migration already applied).
- Live E2E: §3 tables (real calls, counted above). Mocked provider tests
  are **not** claimed as live evidence anywhere in this report.

## 6. Remaining limitations

1. Gemini capacity is zero until the key's project becomes free-tier
   eligible (user action in Google AI Studio; instructions in
   AI_MULTI_PROVIDER_REPORT.md §4).
2. Analysis latency is bounded by Groq's 8k TPM when Gemini/OpenRouter
   are unavailable/rate-limited; the 10–30 s target needs Gemini restored
   or a quiet Groq minute.
3. OpenRouter free-tier rate limits are opaque and occasionally severe;
   routing treats them as best-effort.
4. The incident-day HTTP 400 could not be attributed exactly (terminal
   stdout lost); servers now log to file.
5. Two workflows/day is achievable under observed quotas for sequential
   single-judge use; simultaneous judges share the same free buckets and
   will see longer waits (interactive reserve mitigates, does not create
   capacity).

## 7. Hackathon readiness assessment

Ready for judging with the caveats above: a judge can complete upload →
analysis → quiz → tutor → DNA → mistakes → teach-back → exam rescue
consecutively with no manual intervention (verified live twice, second
course measured in §3), errors are localized and actionable, and no
workflow step silently hangs (status endpoints expose progress, retry
times, and resumable background jobs). The single biggest risk to the
demo experience is external: Gemini project tier (§1.4) and Groq daily
caps if judges burn the day's quota early — mitigated by distributing
load across three providers and never auto-generating optional features.
