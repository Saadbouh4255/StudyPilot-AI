# Global Groq context protection — root-cause design

Date: 2026-12-13

## Why the previous fix failed

Commit `039d4f3` capped completion tokens using an estimate of
chars/3.5. For the reporter's French/code course text that estimate read
~3500 input tokens while a conservative count is ~4900 — the input alone
exceeds `allam-2-7b`'s verified 4096-token window. Capping the completion
budget cannot fix an input that is already too large, the same oversized
prompt was reused unchanged for the smaller fallback model, and Weaknesses
still sent whole course sections (only Recommendations had been compacted).

## Centralized protection (all 14 features)

1. **Verified model limits** for every chain model
   (`allam-2-7b`: 4096/4096; `gpt-oss-20b`/`120b`: 131072/65536;
   `qwen3.8-27b`: 131072/16384), refreshed from the provider catalog on
   explicit verification.
2. **Conservative token estimation** (Arabic ~1.5 chars/token, everything
   else ~2.5 chars/token, plus per-message overhead) used for scheduling,
   budget fitting and enforcement — replacing the optimistic chars/3.5.
3. **Per-model compaction before transmission:** `GroqService` fits every
   synchronous and streaming request to the target model's window,
   reserving a usable completion budget (≥512 tokens, typically 1024 on
   allam) and compacting the largest message when needed. Switching models
   always recalculates; an oversized prompt is never replayed unchanged.
4. **Workflow-level passage trimming:** `run_task` (and the tutor/teach-back
   streams) rebuild the prompt per client model, keeping the most relevant
   passages for the student's question and validating citations against
   exactly the passages sent.
5. **Last-line enforcement in `_request`:** any completion payload reaching
   the transport is capped or rejected with the distinct
   `context_too_large` code before scheduler spend or HTTP. Provider
   context-length 400s map to the same code (never rate-limit) and may fall
   through to a larger-window model; context errors are never retried with
   the same payload.
6. **Progress features** (Recommendations, Weaknesses, Study Plan) send a
   compact server-built brief — recent attempts, wrong questions, weak
   concepts/mastery and relevant analysis excerpts (≤3500 chars) — instead
   of course sections. Study Plan action buttons are disabled while a
   request is in flight, preventing duplicate submissions.

Covered paths: structured JSON (`chat`), streaming tutor/teach-back and
global tutor (`chat_stream`), quiz batches, background analysis (per-client
trimming in `run_task`), smart-plan and translation calls — all funnel
through the two transport chokepoints (`_request` and the streaming sender).

## Verification evidence

Mocked regressions cover: oversized compaction before HTTP, budget capping,
distinct context-error mapping, request-layer rejection, fallback
recalculation (compacted allam payload, then the larger model's own
recalculated request), compact Weaknesses context, and scheduler estimate
updates. Visible Chrome replayed the exact Weaknesses click on the Python
course after restarting the corrected backend: a first 502 transient was
followed by a successful generation displaying four weakness items, with no
context-length failure from the corrected code path.
