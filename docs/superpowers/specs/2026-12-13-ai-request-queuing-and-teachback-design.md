# Teach Back interruption and automatic AI request queuing

Date: 2026-12-13

## Teach Back root cause

Teach Back streams only the JSON `answer` field; `feedback` and
`follow_up_question` arrive afterwards in the same completion. With the
previous 3072-token stream budget, GPT-OSS reasoning tokens plus the answer
could exhaust the budget before feedback/follow-up were emitted
(`finish_reason=length`), so the endpoint raised `response_truncated`
after partial deltas and the UI correctly showed the preserved student
message as interrupted — but no session/turns were persisted because
persistence happens only after full validation. The same truncation path
exists for AI Tutor streams.

Fix: tutor/teach-back streams and non-streaming tutor calls now request
6144 completion tokens (still capped per model by the centralized context
protection). Validation and session persistence are unchanged: a turn is
stored only after a complete, grounded evaluation, and mastery evidence
continues to come from the server-graded verification quiz.

## Automatic queuing (existing scheduler, no duplicate system)

Rapid consecutive actions failed because background features were deferred
instantly (`wait_budget=0`) and provider 429/cooldown responses were raised
immediately, exhausting the shared two-attempt budget across fallback
models within seconds — exactly the Weaknesses → Recommendations pattern
in the server log (429/502 responses seconds apart).

Now, in the existing central scheduler/transport:

- Background features wait in `before_request` up to
  `AI_SCHEDULER_WAIT_SECONDS` (default raised 30 → 90s), polling the shared
  DB quota state and respecting provider reset times; starvation guard
  (600s) unchanged.
- Provider cooldowns (local + DB-shared) are waited out in-request up to
  `AI_QUEUE_MAX_WAIT_SECONDS` (90s) instead of raising immediately.
- A provider 429 with Retry-After ≤ 90s is waited out and the same logical
  request retried once (a 429 produced no completion); longer waits raise
  `rate_limited` with the provider's retry time.
- Streaming applies the same waits before the first token; the last-model
  quota path waits once and retries that model. Once tokens have streamed,
  errors still surface as interrupted partials — never silently restarted.
- The frontend `run()` wrapper auto-retries recoverable quota errors with
  capped backoff (max ~240s total) while the busy indicator runs, never
  requiring a second click and never showing an error for a recoverable
  delay. The streaming client likewise restarts the stream only when no
  token has been received yet.
- Progress features (Weaknesses, Study Plan, Recommendations) are cached
  server-side keyed by kind + learning-state fingerprint, so navigating
  away and back restores completed results without a new generation;
  explicit button clicks regenerate.
- Interactive priority is preserved: tutor/teach-back still bypass the
  token reserve, and background starvation protection remains.

## Verification evidence

Mocked tests cover 429 wait-and-retry (sync and stream), scheduler refill
waiting, and frontend auto-retry without an error toast. Visible Chrome
replayed Weaknesses → Recommendations → Study Plan in immediate succession
(one 200 POST each, ~20s apart as quotas refilled, no alerts), submitted
incorrect, partially-correct and correct Teach Back explanations (three
persisted turns with feedback and follow-up questions in one session), and
submitted the verification quiz (result displayed; mastery evidence rows
created). Server log for the corrected code shows single 200 POSTs per
action.
