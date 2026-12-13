# Mistake Detective corrective-practice tracking — design

Date: 2026-12-13. Approved by user (threshold 75%).

## Root cause

Completing a corrective practice quiz appears to replace the original
quiz's mistakes in Mistake Detective. Nothing is deleted; three gaps
chain together:

1. No link from a corrective quiz back to the original mistake.
   Both frontend call sites (`MistakeDetectivePage.practice`,
   `QuizPanel.generateCorrective`) send only free text in `details` —
   no `attempt_id`, no `question_index`. The `Quiz` model has no
   provenance fields.
2. On submit, the corrective quiz creates the newest `QuizAttempt`.
   The detective's default selection picks the most recent attempt
   with wrong answers (`mistake_detective`, views.py), so a corrective
   attempt containing ≥1 error replaces the original in the default view.
3. No status tracking: `MistakeCase.resolved` / `verified_attempt`
   exist but are never written, and mistakes without an explicit
   diagnosis have no `MistakeCase` at all. There is no
   total/corrected/remaining accounting.

## Goals

- Preserve every original attempt and its wrong answers forever;
  corrective practice or any later quiz must never hide or overwrite
  them.
- Associate each corrective quiz with its original mistake
  (attempt + question index, and the diagnosed case when one exists).
- Track each mistake independently: `unresolved` → `in_progress`
  (corrective attempted below threshold) → `corrected` (corrective
  score ≥ 75%).
- Display total / corrected / remaining mistakes per attempt.
- Never regenerate a saved diagnosis (existing cache path preserved).
- Unlinked (legacy text-only) corrective calls keep working.

## Non-goals

- No change to quiz generation, grading, mastery evidence, or the
  Mistake Detective design/layout.
- No retroactive linking of corrective quizzes generated before this
  change (they simply stay unlinked; their attempts remain visible).
- No new AI calls anywhere in this workflow.

## Approach

1. **Link fields on `Quiz`** (migration 0020):
   `corrective_origin_attempt` (FK QuizAttempt, SET_NULL),
   `corrective_question_index` (nullable int),
   `corrective_mistake_case` (FK MistakeCase, SET_NULL).
2. **Generation** (`_execute`, kind `corrective_practice`): accept
   optional `attempt_id` + `question_index` (+ optional
   `mistake_case_id`). Validate: attempt owned by user, question index
   in range and originally wrong, same course. Invalid link → 400.
   Valid link → stored on the created `Quiz`; response echoes it.
3. **Submission** (`premium.submit_quiz`): when the quiz is linked,
   compute the corrective score. If a `MistakeCase` is linked (or
   found for origin attempt + question index), append one
   `MistakeObservation` per question of the corrective attempt and,
   at ≥75%, set `resolved=True`, `verified_attempt`, and a resolution
   note. Apply only on first creation (idempotent resubmit unchanged).
   Response gains `corrective_for` + `mistake_status`.
4. **Status derivation** (read path, no AI): for each wrong item of an
   original attempt, look at attempts of linked corrective quizzes:
   none → `unresolved`; any attempt ≥75% → `corrected`; else
   `in_progress`. Payload adds `status`, plus per-attempt
   `corrected_count` / `remaining_count`; `wrong_count` stays the
   raw total (existing contract).
5. **Default selection**: latest **non-corrective** attempt with
   wrong answers (fallback: latest attempt). Attempts payload gains
   `is_corrective` and `corrective_for` so corrective attempts stay
   selectable but are labelled. Course-level `wrong_count` counts
   non-corrective attempts only (corrective errors do not inflate
   the original mistake totals).
6. **Frontend**: both practice entry points send
   `attempt_id`/`question_index` (and `mistake_case_id` when a
   diagnosis is loaded). Summary strip shows Total / Corrected /
   Remaining alongside the existing score/diagnosed tiles; each card
   gets a localized status pill. `chooseCourse` prefers a
   non-corrective attempt with mistakes. Design unchanged.

## Threshold

Corrected requires ≥75% on a linked corrective attempt (3/4 for the
standard 4-question practice). A later weaker corrective attempt
never un-corrects a mistake. Approved by user 2026-12-13.

## Tests

`backend/studyai/tests/test_mistake_corrective.py` (all provider-free,
`run_task` mocked): original attempt with 3 mistakes; partial
corrective (2/4 → in_progress, others untouched); successful retry
(3/4 → corrected, resolved case + verified_attempt + observations);
default detective selection still the original attempt after a
corrective attempt with errors; successive sessions on a second
mistake; explicit corrective attempt still accessible; counts
total/corrected/remaining; invalid/other-user link rejected;
diagnosis served from cache with zero provider calls; unlinked
corrective still works. Frontend: linkage asserted in the existing
features suite pattern. Full backend + frontend suites and build.
