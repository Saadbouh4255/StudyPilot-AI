# Mistake Detective navigation and learning-tools audit

Date: 2026-12-13

## Intent

Students must be able to reach a dedicated Mistake Detective workspace from the
sidebar, dashboard review tasks, Progress, and inside a course. The workspace
uses a saved completed attempt and shows its actual incorrect answers without
calling Groq merely to redraw saved results.

## Approaches considered

1. **Dedicated workspace plus a reusable course tab (selected).** One component
   serves the global `/mistakes` view and the course-detail tab. A read-only
   backend endpoint returns owned attempts, wrong answers, stored explanations,
   source quotes, saved diagnoses and recommendations derived from the saved
   course analysis. Diagnosis generation is explicit per mistake, linked to the
   attempt/question, and cached for reuse.
2. **Only repair the wrong redirect targets.** This would be smaller, but the
   course would still lack direct access and the student would have to find the
   per-question button inside a graded quiz.
3. **Generate a diagnosis for every mistake on page load.** Rejected: it would
   spend provider quota on hypotheses the student may never open.

## Behavior

- Sidebar, dashboard review tasks and Progress preselect the relevant course and
  attempt where available.
- The course detail includes a Mistake Detective tab; graded quiz results link
  there directly.
- Each wrong answer shows the selected and correct answers, the saved
  explanation and course source quote.
- Saved misconception hypotheses are reused. If none exists, the student can
  explicitly generate one; the result is stored as a linked `MistakeCase` and
  every later view returns it without another provider call.
- Targeted review suggestions are selected deterministically from the saved
  analysis (concepts, definitions and revision notes), not generated on read.
- Corrective practice is generated only from the explicit per-mistake action
  and opens in the existing Practice quiz tab.

## Learning-tools audit

Sidebar and in-page entries now open their actual destinations:

- Knowledge DNA opens a ready course's Knowledge DNA tab.
- Teach Back AI opens a ready course's tutor tab in Teach Back mode.
- Exam Rescue opens Study Plan in Exam Rescue mode.
- Offline Study Pack opens Export Center at the offline-pack section.
- Dashboard review tasks and Progress mistake actions open Mistake Detective
  with the relevant attempt preselected.

## Constraints and verification

Preserve existing data, keys, ownership checks, design and passing tests. Add
complete English, French and Arabic copy for the new workspace. Verify with
backend/frontend tests, a production build, and visible Chrome using the saved
`Python Chapitre 4 Approfondissement2` attempt (4/15, 11 mistakes).
