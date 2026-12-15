# StudyPilot AI — Multi-Provider Architecture Report

Date: 2026-12-14. Status: implemented, unit-tested, and exercised with real
provider calls (Groq live; Gemini attempted live; OpenRouter live).

## 1. Architecture

All AI features flow through one routed service per feature
(`studyai/groq.py:get_service` → `studyai/providers.py:build_service`):

- **BaseAIService** (`groq.py`): common interface — `chat`, `chat_stream`,
  `_model_chain()`, `with_model()`, `_state()`, `_max_completion_tokens`,
  `_scheduler_scope()`, `_model_unavailable()`.
- **GroqService** (existing, unchanged behavior when alone): OpenAI-compatible
  transport with scheduler gating, shared-DB cooldowns, header-driven quota
  tracking, context compaction, JSON-mode verification, SSE streaming.
- **GeminiService** (`providers.py`): Google AI Studio `v1beta`
  `generateContent` / `:streamGenerateContent?alt=sse`, structured JSON via
  `responseMimeType`, `x-goog-api-key` header (key never in URL/body/logs),
  scheduler gating + shared cooldowns + real usage recording
  (`usageMetadata` → `QuotaScheduler.record_usage`).
- **OpenRouterService** (`providers.py`): subclass of the Groq transport
  (OpenAI-compatible endpoint) with its own key/base URL and a zero-price
  `:free` model chain; scheduler scope `openrouter:<model>`.
- **AIRouter** (`providers.py`): ordered candidates per feature. Chat falls
  through on **any** provider error (availability first; content validation
  stays in the workflows layer). Streaming falls through only before the
  first token. The surfaced error is the one with the soonest genuine retry
  (`_pick_error`): synthesized skip errors never mask a real 40 s retry
  behind a 6 h cooldown.
- **Quota scheduler** (`ai_scheduler.py`, unchanged table `AiQuotaState`):
  per-provider+model scopes, header tracking (Groq/OpenRouter), actual-usage
  recording (Gemini), DB-persisted cooldowns shared across processes,
  interactive reserve with a 70%-of-bucket threshold cap, stale-snapshot
  expiry. Background work defers with accurate retry times; interactive
  work (tutor, teach-back, diagnosis, corrective) bypasses the reserve.

Completion-budget fix (critical): `run_task` previously imposed one global
2-attempt budget across *all* providers/models/retries, so a failing first
provider's internal chain starved every fallback (born exhausted). The budget
now scales per router candidate (4 × candidates) and is topped up when the
resolved primary is a router.

## 2. Routing table (initial distribution, health-adaptive)

| Feature | Order |
|---|---|
| Course Analysis | Gemini → OpenRouter → Groq |
| Quiz Generation / Corrective | Groq → OpenRouter → Gemini |
| AI Tutor | Groq → OpenRouter → Gemini |
| Knowledge DNA | Gemini → OpenRouter → Groq |
| Mistake Detective | OpenRouter → Gemini → Groq |
| Teach Back AI | Groq → Gemini → OpenRouter |
| Exam Rescue | OpenRouter → Groq → Gemini |
| Study Plan | OpenRouter → Gemini → Groq |
| Recommendations | Gemini → Groq → OpenRouter |
| Weaknesses | Gemini → Groq → OpenRouter |
| Explanation | Groq → Gemini → OpenRouter |
| Follow-ups | OpenRouter → Groq → Gemini |
| Offline Study Pack | OpenRouter → Gemini → Groq |

Analysis/Quiz order was adapted during live testing: with Gemini
unavailable for the configured project (see §5), OpenRouter serves as the
effective second provider; the requested starting table remains the base.

## 3. Models (free-tier verified 2026-12-14)

- **Gemini** (AI Studio pricing docs, Free Tier = "Free of charge"):
  `gemini-3.5-flash-lite` (primary), `gemini-3.8-flash`. Both env-overridable
  via `GEMINI_MODELS`.
- **OpenRouter** (live `GET /api/v1/models` catalogue, zero prompt price +
  `:free` suffix): `z-ai/glm-5.3:free`, `google/gemma-4-31b-it:free`,
  `google/gemma-4-26b-a4b-it:free`. Env-overridable via `OPENROUTER_MODELS`.
  Only `:free` models are ever configured; no paid model can be selected by
  the router.
- **Groq**: existing per-feature models/chains unchanged
  (`qwen/qwen3.8-27b`, `openai/gpt-oss-20b/120b`, `allam-2-7b`).

## 4. Configuration (secrets)

Keys live **only** in `backend/.env` (gitignored), loaded by Django settings:

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) | Google AI Studio key |
| `OPENROUTER_API_KEY` | OpenRouter key |
| `GEMINI_MODELS`, `OPENROUTER_MODELS` | optional free-model chains |

`.env.example` contains placeholders only. No key appears in frontend code,
URLs, or logs (Gemini adapter verified by test). Missing keys remove that
provider from routing gracefully; Groq-only deployments behave exactly as
before (verified by the full pre-existing test suite).

**Current state of the configured keys (verified 2026-12-14):**
- `OPENROUTER_API_KEY` (73 chars): **works** — served Exam Rescue live
  (12.5 s and 41.4 s runs) and participated in DNA/diagnosis chains.
- `GEMINI_API_KEY` (53 chars): **rejected for inference by Google** —
  `403 PERMISSION_DENIED: "The Gemini API free tier is not available for
  this project..."` on every `generateContent` call (verified live on
  `gemini-2.5-flash-lite`, `gemini-3.5-flash-lite`, `gemini-3.8-flash`),
  while `GET /v1beta/models` returns 200 (Google docs confirm listing
  only validates key existence, not tier eligibility). Per Google's
  troubleshooting guide ("free tier unavailability"), eligibility is
  evaluated **at the project level**: a new key in the same project does
  not fix it, and the project shown as "Free Tier" in AI Studio is not
  necessarily the project the key belongs to. No-billing fix: create a
  new personal (non-Workspace) Google Cloud project, generate the key
  **inside that project**, and paste it into `backend/.env`. Until then
  the router parks Gemini scopes in a 1 h cooldown after the first 403
  and routes around it with zero repeated doomed calls (verified in
  logs/DB; cooldowns were cleared 2026-12-14 after diagnosis).

## 5. Measured live behaviour (see final audit for per-feature tables)

- Full judge workflows completed end-to-end on Groq+OpenRouter (Gemini
  excluded by its project tier, handled transparently).
- Exam Rescue via OpenRouter/GLM: 12.5 s (first run), 41.4 s (second run,
  under Groq TPM pressure).
- Knowledge DNA / Mistake Diagnosis: occasional immediate 429s with
  5–10 s retries when all three providers were momentarily TPM-limited;
  the frontend's bounded auto-retry (honoring the provider wait) recovers
  these without user action.
- Groq free-tier ceilings observed from provider headers: 8,000 tokens/min
  and 100 requests/min per model; daily token caps were hit on 2026-12-13
  (resets ~21:27–21:58 UTC).

## 6. Limitations

- Gemini contributes zero capacity until the user's project is free-tier
  eligible; routing is built and tested (mocked transport + live 403
  handling), but Gemini-served responses are **not yet live-verified**.
- OpenRouter free models have low, opaque rate limits (observed 429s under
  burst); they are treated as opportunistic capacity, never assumed.
- Token accounting per provider is exact only where headers/usage are
  exposed (Groq headers, Gemini usageMetadata); OpenRouter relies on
  scheduler estimates + cooldowns.
- No per-user quota system was added (hackathon context: few judges);
  the scheduler's interactive reserve protects judge-critical features.
