# Multilingual Audit Report — 2026-12-15

Scope: every user-facing page/component in `frontend/src/App.jsx`,
`frontend/src/components/*`, backend user-facing messages from the AI
pipeline. Method: code extraction of hardcoded strings + Chrome sweeps in
EN/FR/AR (local seeded account + production session, read-only).

## Page/route inventory audited

Auth (login/register/errors), Onboarding (4 steps), Dashboard, Course
library + upload panel, Course workspace (Overview, Revision notes,
Practice quiz, AI Tutor, Knowledge DNA, Mistake Detective tabs), Search,
Progress, Study Plan (+ Exam Rescue mode), Export Center (+ Offline Study
Pack section), Preferences, global AI Tutor, Teach Back AI, global
Mistake Detective, global Knowledge DNA (opens course DNA), PDF export
entry points (buttons), notifications/Notice, loading/empty/error states,
mobile bottom navigation, sidebar/drawer.

## Root causes found

### AI response language (backend — see AI_LANGUAGE_VERIFICATION.md)
1. Tutor system prompt headlined the *profile* language and only allowed
   French/Arabic student input to override; an English message with a
   French profile was instructed to answer in French.
2. `language="auto"` resolved from **course text** (`detect_course_language`
   on course/passages), so a French course forced French answers.
3. Only Arabic-script user input was detected; English/French messages
   were never classified, and conversation history (sent every turn)
   biased continuations toward the previous language.

### Interface strings (frontend)
~70 user-facing strings were hardcoded in English (course page chrome,
study-plan headings, search page, onboarding, offline-pack messages,
sidebar labels/aria-labels, quiz progress aria, brand tagline), several
component-local dictionaries were complete but these sites bypassed them.

## Corrections implemented

- Central policy `backend/studyai/language_policy.py` wired into course
  tutor, Teach Back (streamed + non-streamed) and global tutor; prompt
  wording now states the resolved language as authoritative and requires
  verbatim preservation of quotes/code. Artifacts keep interface language.
- All hardcoded strings found by extraction now go through the existing
  i18n system (`words`, `STR` (+merged additions), component `tr3`).
- Sidebar consolidation (see SIDEBAR_NAVIGATION_AUDIT.md) with combined
  multilingual labels.

## Coverage evidence

- Key parity (scripted): `words` EN/FR/AR — identical key sets;
  `STR` base keys — identical across locales; `dashboard-copy.js` —
  identical. No locale falls back to another locale's strings for
  covered keys.
- Chrome sweeps: EN baseline, FR sweep (8 global pages + 6 course tabs),
  AR sweep (sidebar/dashboard/courses/plan/exports + DNA graph) — zero
  probed English leftovers in FR/AR (probe list of ~25 known strings;
  brand name, language endonyms and original course content excluded by
  design). Language switching is immediate on the open page, preserves
  route/course/auth (profile preference saved via existing onboarding
  endpoint), sets `document.lang`/`dir` (verified `rtl` in Arabic).
- Arabic RTL: sidebar drawer side, DNA graph, navigation order and text
  alignment verified in Chrome; code blocks keep LTR rendering (existing
  `.rich-text`/code styles; Arabic detail panel verified with French
  source quote intact).

## Limitations

- Translation quality was reviewed for accuracy/terminology consistency
  by the implementing engineer (an LLM), not by native-speaker reviewers;
  remaining risk is stylistic, not structural.
- The probe sweep checks known strings, not a literal proof that every
  string on every page was eyeballed; extraction-based audit + parity
  scripts are the systematic evidence.
- Saved AI content keeps its generation language by design (interface
  switching does not regenerate — no quota spent on switches).
