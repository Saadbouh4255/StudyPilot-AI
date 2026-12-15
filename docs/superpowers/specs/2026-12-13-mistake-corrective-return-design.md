# Corrective practice → return to original Mistake Detective view — addendum

Date: 2026-12-13. Addendum to `2026-12-13-mistake-corrective-tracking-design.md`.
User decision: corrective results are shown first; a prominent
"Back to original quiz" action then returns to the original attempt.

## Investigation (why the corrective quiz was still selected)

Backend default selection was fixed in the tracking change (latest
non-corrective attempt with mistakes). Remaining frontend paths pass
the corrective attempt explicitly:

1. Both "Open in Mistake Detective" buttons in `QuizPanel` send
   `result.attempt_id` — the corrective attempt — instead of
   `result.corrective_for.attempt_id` (the original).
2. After submitting a corrective quiz nothing navigates back; the
   student stays on the quiz panel with no guided route to the
   original attempt's updated statuses.

Also: `Quiz` has no stored title (course payloads expose only
id/created_at/questions), so quiz titles must be derived.

## Changes

- Backend `_attempt_payload` gains `quiz_type`
  (`original`|`corrective`), `quiz_title` (`Quiz N`, chronological
  index within the course), and `quiz_created_at`. Detective
  selector labels become
  `Title · Type · Date · Score · N mistakes`.
- `QuizPanel`: detective buttons target the original attempt when
  the result is a linked corrective; after a corrective submission
  the result panel shows a primary "Back to original quiz" button
  (results/explanations stay visible first, per user decision).
- `MistakeDetectivePage`: when the selected attempt is corrective,
  a primary "Back to original quiz" button loads its origin attempt.
  All attempts remain selectable; statuses preserved.

## Tests

Backend assertions on title/type/date fields and default selection;
frontend flow: corrective submit → result + Back button → detective
on original; selector labels include title/type; detective Back
button on a corrective attempt. Full suites + build, 0 provider calls.
