# AI Language Verification — 2026-12-15

## Original bug

AI sometimes answered in French to an English question (and, by
construction, in the profile/course language rather than the student's).

## Root causes (all three confirmed in code)

1. **Conflicting prompt instruction** (`workflows._system_prompt`): the
   headline order was "Respond in {profile language}" and student-input
   override applied only to French/Arabic — an English message with a
   French profile was instructed to answer in French.
2. **`auto` resolved from course text**: tutor/teach-back/global paths
   called `detect_course_language(course_text/passages)`, so course
   language silently won over the user's message.
3. **No English/French detection**: only Arabic-script input was detected
   (in three duplicated snippets); history (re-sent every turn) further
   mirrored the previous answer language.

## Final policy (centralized in `studyai/language_policy.py`)

- Conversational (tutor, teach-back, global tutor): explicit request in
  the message > detected language of the latest user message > last
  detected user language in history > interface/profile language.
  Course language is never consulted. Detection strips code fences,
  inline code and URLs first; ambiguous one-word messages ("OK") fall
  back cleanly. No extra provider call is used for detection.
- Artifacts (analysis, quiz, DNA, plans, recommendations, explanations,
  offline pack): keep the explicitly selected/interface language
  (unchanged); `auto` at upload still derives from the document being
  analyzed, which is the artifact's explicit choice.
- Prompt wording now states the resolved language as authoritative while
  requiring verbatim source quotes/code.

## Automated tests

`test_language_policy.py` (15 tests): detection EN/FR/AR, code-only and
short-message ambiguity, explicit requests in all three languages,
interface-vs-message matrix, in-conversation switching, history
fallback, and prompt-level capture for course tutor + global tutor
(fake services; zero AI calls). Full suites: backend **305/305**,
frontend **74/74**, build OK.

## Real AI smoke tests (budget: 6 logical tasks maximum)

All run against a French local course with Arabic interface unless noted.
Each row = 1 logical provider task.

| # | Scenario | Expected | Actual | Result |
|---|---|---|---|---|
| 1 | EN question, AR interface, FR course (non-stream tutor) | English | English answer with French source evidence | PASS |
| 2 | FR follow-up, same conversation | French | French answer | PASS |
| 3 | AR follow-up, same conversation | Arabic | Arabic answer | PASS |
| 4 | FR message explicitly asking for English | English | English answer | PASS |
| 5 | Artifact: recommendations, AR interface | Arabic items | Arabic items quoting French evidence verbatim | PASS |
| 6 | Streamed-path check (mock intended; patch missed the real transport, so this became a real streamed call) EN question | English | English streamed answer | PASS |
| 7 | Production UI tutor, EN question on FR course c2 | English | Stream returned "temporarily unavailable" instantly; no message persisted; scheduler scopes showed cooldowns touched at that second | NOT VERIFIED (provider unavailable at attempt time) |

Total real logical tasks consumed: **6** (5 + 1 accidental-real streamed
call during mock verification, disclosed here). The production attempt
errored before any answer was produced/persisted; whether any provider
HTTP request left the server cannot be confirmed from logs (no provider
error lines; scheduler state for the Groq tutor scope was updated at the
attempt second). No further AI calls were made after that point.

## Remaining limitations

- Production AI behavior could not be re-verified within budget after
  the unavailable failure; local real calls (same code paths, same keys)
  all passed, including the streamed path.
- Detection is heuristic (stopwords + script). Very mixed messages may
  misclassify; explicit requests and interface fallback cover the rest.
- Teach Back language behavior is covered by the same resolver + unit
  tests but was not smoke-tested live (budget).
