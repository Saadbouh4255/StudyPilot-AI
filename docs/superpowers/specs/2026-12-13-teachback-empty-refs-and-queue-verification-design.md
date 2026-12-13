# Teach Back empty-reference fix + queue/refresh verification — design addendum

Date: 2026-12-13. Addendum to `2026-12-13-ai-request-queuing-and-teachback-design.md`.

## Root cause (supersedes the truncation hypothesis)

Raw provider capture of the exact failing Teach Back prompt: HTTP 200,
`finish_reason=stop`, complete JSON, 801 completion tokens — but
`source_refs=[]` and no `source_quote`. The stream was rejected afterwards by
strict citation validation. Raising the completion budget (6,144) could not
fix a validation rejection, so the budget is unchanged.

## Decision

- Teach Back requires complete `answer` + `feedback` + `follow_up_question`.
- Cited output: existing citation validation, unchanged.
- Uncited output: recover a passage only on clear support (≥50% claim-token
  coverage, ≥3 tokens); otherwise complete as `basis="general"` with no
  invented citation. Never fabricate a `source_quote`.
- Browser disconnect mid-stream: server keeps consuming the provider stream,
  then validates/persists exactly once. `GET /api/teach-back/latest/`
  restores the session on return (order by `turn_number, created_at`).

## Queue / refresh / reservation verification outcomes

- In-request cooldown queue ≤90 s, scheduler gate ≤90 s (background),
  frontend auto-retry ≤~240 s total; beyond that a real error surfaces
  (bounded, no infinite loading). Worker jobs persist `retry_at`.
- Scheduler token estimate caps the output component at 2,000 tokens, so the
  6,144 completion budget does not block other features by reservation;
  provider `x-ratelimit-*` headers overwrite the estimate after every
  response. Residual: header-less/timeout failures rely on 120 s
  stale-snapshot expiry.
- Progress generations are deduplicated server-side per
  (user, course, kind, language, fingerprint): concurrent identical POSTs,
  including `regenerate:true`, wait for the owner's cache row
  (`deduplicated:true`) instead of a second provider call. This closes the
  duplicate window when a user returns to Study Plan mid-generation
  (component pending state resets on remount).

Evidence (live Chrome + DB + server log) is recorded in
`STUDYPILOT_IMPLEMENTATION_REPORT.md`, section
"Teach Back empty-reference root cause, queue/refresh survival and progress
deduplication — 2026-12-13".
