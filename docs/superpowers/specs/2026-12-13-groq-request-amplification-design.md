# Bound Groq request amplification

Approved by the user on 2026-12-13.

## Goal and constraints

Remove unnecessary provider requests behind course analysis and quiz generation.
Keep saved course analyses and the current quiz's 10 saved questions, feature keys,
source validation, and the existing interface. Test HTTP counts with fake transport
before any live verification.

## Approach

Keep section/batch processing with one recovery opportunity: at most two actual
completion HTTP attempts per section/batch processing attempt, shared across
transport retries, truncation retries, model fallback, validation and translation.
A provider/scheduler deferral pauses the job; resuming after its deadline starts
a fresh bounded attempt. Successful batches remain saved.

Alternatives considered: one call per entire document would sacrifice long-course
coverage; merely lowering one retry loop would leave multiplicative retries in
other layers. The approved approach bounds requests at the transport boundary.

Normal generation sends the real prompt directly, without a JSON capability
probe. Explicit diagnostic verification remains available. Provider cooldowns
must apply even to smaller requests and survive different service instances.
Workers honor retry deadlines rather than repeatedly re-entering deferred work.

## Implementation and checks

1. Add a shared request budget and remove automatic verification/probe calls.
2. Stop immediate 429 replay, persist model cooldowns, honor job retry deadlines.
3. Scope budgets around each analysis and quiz batch, including nested fallbacks.
4. Regression-test HTTP counts, cross-service cooldowns, deferral without HTTP,
   batch persistence and resumption. Run backend/frontend suites and build.
5. Update the implementation report, commit, and restart one worker and Django.

The writing-plans skill was unavailable; this checklist is the implementation plan.
