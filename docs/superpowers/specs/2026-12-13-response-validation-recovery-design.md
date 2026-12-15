# Successful-response rejection — root cause and recovery design

Date: 2026-12-13

## Evidence

Two direct captures of the exact Weaknesses request (compact progress
context, French, `gpt-oss-20b` chain) returned complete parseable JSON that
passed validation, while the user's Groq log showed three HTTP 200
completions (~2008 input tokens each) consumed without a usable UI result
and the server returned 502s for some Weaknesses POSTs. The rejection
therefore happens after generation, in StudyPilot's own pipeline.

## Defects found

1. **Mid-word passage re-verification.** `_passage_index` slices long lines
   at 320 chars regardless of word boundaries. `_validate_item` resolved a
   cited passage correctly, then re-ran free-text `_source_excerpt` on that
   exact slice; for chunks starting/ending mid-word the whole-word/token
   matching fails, producing “Groq could not cite…” (rendered to students
   as the generic unavailable message) even though the citation was exact.
2. **First-reference-only support.** `_validate_item` checked vocabulary
   support against `source_refs[0]` only, rejecting claims supported by a
   later cited passage.
3. **Strict JSON parsing.** `json.loads` rejected fenced/preambled but
   otherwise complete JSON objects, wasting the completion and forcing a
   regeneration attempt.
4. **Low completion headroom for reasoning models.** Small structured tasks
   used the 1800-token default; GPT-OSS reasoning tokens share that budget,
   risking truncated JSON.

## Fixes (deterministic, no fabricated content)

- Cited passages are trusted as exact slices: normalization of reference
  forms (`[S9]`, `s9`, numeric, alias keys), support checked against the
  union of all cited passages, and no free-text re-verification of resolved
  passages. The displayed quote is always the passage's exact text.
- Quote-only responses recover only when ≥80% of the quote's content tokens
  appear in one passage (minimum three tokens); the displayed citation is
  replaced with that passage's exact text. Below threshold they still fail.
- `parse_json_object` recovers fenced/preambled complete JSON objects in
  both the synchronous and streaming paths; truncated JSON still fails.
- Small structured features (weaknesses, study plan, recommendations,
  follow-ups, explanation, mistake diagnosis, knowledge DNA, exam rescue,
  offline pack, tutor, teach-back) now request 3072 completion tokens,
  still capped per model by the centralized context protection.
- Genuine grounding failures (no cited passage supports the claim, or no
  recoverable verbatim quote) still reject the response.

## Verification

Fixture tests reproduce each defect (mid-word split citation, multi-ref
union support, quote recovery thresholds, fenced/preambled JSON, truncated
JSON rejection). Visible Chrome replayed Weaknesses on the Python course
after restarting the corrected backend: the first click displayed four
personalized weakness items with no error alert.
