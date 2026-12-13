# Recommendations context-length fix

Date: 2026-12-13

## Root cause

Groq catalog data for this deployment shows `allam-2-7b` has a **4096-token
context window** (max completion 4096), while the other chain models allow
131072 tokens. Recommendations used the generic path: up to ~10000 chars of
course section, ~2500 chars of serialized quiz history, up to 2000 chars of
shared context, the full system prompt, and a default 1800-token completion
budget. For the reporter's Python course that prompt alone estimates about
3500 input tokens, so input + completion exceeded allam's window whenever
fallback reached it — a predictable HTTP 400 `context_length_exceeded` that
the transport mapped to a generic provider rejection. Dashboard load does
not generate recommendations; only the explicit Study Plan button does.

## Fix

1. **Model-specific limits in the Groq transport:** known chain models carry
   provider-verified context/completion windows (refreshed from the catalog
   on explicit verification). Every completion (sync and streaming) caps
   `max_tokens` to the remaining window minus a safety margin, and raises a
   distinct local `context_too_large` error before any HTTP call when even a
   minimal completion cannot fit. Provider 400/413 context messages map to
   the same distinct code and may fall through to a larger-window model.
2. **Compact Recommendations context:** the endpoint now sends a ≤3500-char
   brief built from the saved analysis (summary, weak concepts, concepts,
   definitions, revision notes with their source quotes), caps student
   details at 1800 chars and shared context at 1200 chars, instead of whole
   course sections.
3. **Server-side cache:** `RecommendationCache` stores items keyed by a
   fingerprint of content hash, analysis, attempts, mastery evidence,
   profile and language. `GET /api/recommendations/` returns cached items
   without generation; POST reuses them unless `regenerate: true` is sent.
   The Study Plan page loads the cache on open and sends `regenerate: true`
   only from the explicit button.

## Verification

Unit tests cover the allam preflight block (no HTTP), budget capping,
distinct context-error mapping, compact prompt capture, cache hit/no-second
call, cache GET and explicit regeneration. Visible Chrome replayed the
exact scenario (Study Plan → Python course → “Obtenir des recommandations”):
one successful generation, then a reload showing the same items from cache
with only GET cache requests in the server log and none on Dashboard load.
