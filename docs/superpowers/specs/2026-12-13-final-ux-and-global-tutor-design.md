# Final UX fixes and global AI Tutor design

Date: 2026-12-13

## Intent

Make navigation state unambiguous, make chat feel immediate and genuinely
streamed, present sources compactly, remove routine success popups, and let
AI Tutor search the student's whole course library (plus general knowledge
and real web search when needed) without requiring a selected course.

## Approaches considered

1. **Extend the existing SSE tutor endpoint (selected).** One streaming path
   serves course-scoped, library-wide and Teach Back modes. A small retrieval
   module ranks stored passages locally; a small keyless web-search module
   (Yahoo Search first, then Bing/DuckDuckGo parsers) runs only for
   recent/external questions. Structured sources are validated server-side
   before the done event.
2. **A separate global-tutor endpoint and service.** Cleaner isolation, but
   duplicates streaming, persistence and Teach Back handling for no benefit.
3. **A paid search API.** Rejected without approval; the keyless providers
   above need no paid account. Only the student's question is sent to the
   search provider — never course content or account data.

## Navigation

A single derived `activeNav` value drives every sidebar highlight. Study Plan
vs Exam Rescue and Export Center vs Offline Pack are modes of one workspace,
so only the active mode's item can highlight. Teach Back and Knowledge DNA
open the current course, the only ready course, or a course selector when
several courses exist and none is open.

## Chat and sources

The student's bubble and a green three-dot typing indicator render before
the request. SSE deltas append progressively; a started stream never falls
back to a second provider call, and partial answers plus the student's
message survive interruptions. Answers carry a basis badge (course, general,
web, mixed). Course sources render as collapsed references showing course,
chapter and page only when those are derivable from stored text (page only
from form-feed breaks); web sources render as real returned links. Teach
Back uses the same streaming path with session persistence and cached
feedback semantics unchanged.

## Notifications and localization

Routine success toasts were removed; resulting interface state communicates
outcomes. Error notices remain and are mapped to French/English/Arabic copy.
The touched pages (courses, quiz, tutor, mistakes, progress, plan, exports,
preferences, auth) were localized without changing the approved palette or
layout.

## Verification outline

Mocked suites first (navigation exclusivity, immediate bubble/typing,
duplicate-submit guard, source collapsing, retrieval ranking and account
isolation, web-result validation, Teach Back streaming). Then visible Chrome
with the existing account: Python question inside a Python course, Java
question inside Python (the account's library contains no Java course, so a
general-knowledge answer is expected there; cross-course retrieval itself is
covered by the synthetic-library backend test), an off-library subject, a
recent-information question requiring real web results, and a general
question from the global tutor with no course selected.
