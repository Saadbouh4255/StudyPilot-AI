"""Multi-provider AI adapters + intelligent router (Groq / Gemini / OpenRouter).

Design notes
------------
- Every adapter exposes the same interface workflows already use:
  ``chat(system, user, context=, structured=, max_tokens=)``,
  ``chat_stream(...)``, ``_model_chain()``, ``with_model(model)``,
  ``_state(model)`` and ``_max_completion_tokens``.
- All providers share the centralized quota scheduler (AiQuotaState),
  keyed by a provider-prefixed model scope, so rate-limit knowledge
  (headers, cooldowns, resets) is consistent across processes.
- The router tries candidates in per-feature order and falls through
  on quota/availability errors only (bounded by the shared completion
  budget). Validation errors (bad citations/JSON) stay with the
  workflows layer, which retries with hints per client.
- Only free-tier models are ever configured: Gemini free-tier models
  (AI Studio) and OpenRouter zero-price ``:free`` models. Paid models
  must never be added to these chains without an explicit decision.
- Missing provider keys simply remove that candidate; with only Groq
  configured the router collapses to the plain GroqService so existing
  behavior is unchanged.
"""

import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import requests
from django.conf import settings

from .ai_scheduler import DeferredRequest, get_scheduler
from .groq import (
    MODEL_LIMITS, BaseAIService, GroqError, GroqService, _check_request_budget, _pick_error,
    bounded_completion, conservative_token_estimate, parse_json_object,
)

# Errors that mean "this provider/model cannot serve right now" — the
# router (and adapter chains) fall through to the next candidate.
FALLBACK_CODES = {
    "rate_limited", "quota_deferred", "provider_rejected",
    "unsupported_model", "context_too_large", "timeout", "network_error",
    "provider_error", "missing_api_key", "missing_model",
    "response_truncated", "invalid_json",
    # A restriction/auth failure on ONE provider must not fail the whole
    # request when another provider can serve it (e.g. a Gemini key
    # without API access falls through to Groq below).
    "provider_restricted", "invalid_api_key",
}

# Per-feature provider order (starting distribution; availability and
# cooldowns still override dynamically inside each adapter/router).
FEATURE_PROVIDER_ORDER = {
    "analysis": ["gemini", "openrouter", "groq"],
    "quiz": ["groq", "openrouter", "gemini"],
    "corrective_practice": ["groq", "gemini", "openrouter"],
    "tutor": ["groq", "openrouter", "gemini"],
    "knowledge_dna": ["gemini", "openrouter", "groq"],
    "mistake_diagnosis": ["openrouter", "gemini", "groq"],
    "teach_back": ["groq", "gemini", "openrouter"],
    "exam_rescue": ["openrouter", "groq", "gemini"],
    "study_plan": ["openrouter", "gemini", "groq"],
    "recommendations": ["gemini", "groq", "openrouter"],
    "explanation": ["groq", "gemini", "openrouter"],
    "follow_ups": ["openrouter", "groq", "gemini"],
    "weaknesses": ["gemini", "groq", "openrouter"],
    "offline_study_pack": ["openrouter", "gemini", "groq"],
}

DEFAULT_GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
DEFAULT_OPENROUTER_MODELS = [
    "z-ai/glm-5.3:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
]

_PROVIDER_PREFIX = {"gemini": "gemini:", "openrouter": "openrouter:", "groq": ""}


def _bare(model):
    text = str(model or "")
    for prefix in ("gemini:", "openrouter:"):
        if text.startswith(prefix):
            return text[len(prefix):]
    return text


def _retry_after_from(header_value):
    if not header_value:
        return None
    text = str(header_value).strip()
    try:
        return max(1, math.ceil(float(text)))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(1, math.ceil((when - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        pass
    return None


class GeminiService(BaseAIService):
    """Google Gemini (AI Studio / generativelanguage) adapter.

    Uses the v1beta generateContent REST API with structured JSON via
    ``responseMimeType``. Quota handling mirrors the Groq transport:
    scheduler gating before every call, shared-DB cooldowns on 429, and
    actual usage recorded back into the scheduler.
    """

    provider_name = "gemini"

    def __init__(self, key=None, model=None, models=None, session=None,
                 sleep=time.sleep, feature=None, priority=None):
        self.feature = feature
        from .ai_scheduler import FEATURE_PRIORITY

        self.priority = FEATURE_PRIORITY.get(feature, 1) if priority is None else priority
        if key is None:
            key = getattr(settings, "GEMINI_API_KEY", "")
        self.key = (key or "").strip()
        configured = models or getattr(settings, "GEMINI_MODELS", None) or DEFAULT_GEMINI_MODELS
        self._models = [m for m in configured if m]
        self.model = _bare(model) if model else (self._models[0] if self._models else "")
        self.base_url = (getattr(settings, "GEMINI_BASE_URL", "") or
                         "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        self.session = session or requests
        self.sleep = sleep
        self._max_completion_tokens = MODEL_LIMITS.get(
            self.model, {}).get("max_completion_tokens", 8192)
        self._model_states = {}

    # -- shared interface -------------------------------------------------
    def _scheduler_scope(self, model):
        return f"gemini:{_bare(model)}"

    def _state(self, model):
        limits = MODEL_LIMITS.get(_bare(model or ""), {})
        return self._model_states.setdefault(_bare(model or ""), {
            "max_tokens": limits.get("max_completion_tokens", 8192),
            "context_window": limits.get("context_window", 8192),
            "cooldown_until": 0, "cooldown_est": 0, "last_kind": None,
        })

    def _model_chain(self):
        return list(self._models)

    def with_model(self, model):
        other = GeminiService(
            key=self.key, model=_bare(model), models=self._models,
            session=self.session, sleep=self.sleep,
            feature=self.feature, priority=self.priority)
        other._model_states = self._model_states
        return other

    def _cooldown_block(self, model, est=0):
        state = self._state(model)
        remaining, kind = get_scheduler().provider_cooldown(self._scheduler_scope(model))
        if kind:
            state["last_kind"] = kind
        return max(0, remaining, math.ceil(state["cooldown_until"] - time.monotonic()))

    def _configured(self):
        if not self.key:
            raise GroqError(
                "missing_api_key",
                "AI is unavailable: set GEMINI_API_KEY on the server.", 503)
        if not self._model_chain():
            raise GroqError("missing_model", "AI is unavailable: configure a Gemini model.", 503)

    # -- transport ------------------------------------------------------------
    def _estimated(self, messages, max_tokens):
        total = min(int(max_tokens or 1800), 2000)
        for message in messages or []:
            total += conservative_token_estimate(message.get("content"))
        return max(50, total)

    def _rate_error(self, delay, kind=None, model=None, est=0):
        delay = int(delay or 30)
        state = self._state(model or self.model)
        state["cooldown_until"] = max(state["cooldown_until"], time.monotonic() + delay)
        if est:
            state["cooldown_est"] = int(est)
        state["last_kind"] = kind
        get_scheduler().record_cooldown(self._scheduler_scope(model or self.model), delay, kind)
        return GroqError(
            "rate_limited",
            f"Gemini is rate limited. Please retry in about {delay} seconds.",
            429, retry_after=delay, rate_limit_kind=kind)

    def _error_kind(self, message):
        text = (message or "").casefold()
        if "per day" in text or "daily" in text or "perday" in text:
            return "daily"
        return "tokens"

    def _raise_for_status(self, response, model, est):
        status = response.status_code
        if status < 400:
            return
        try:
            body = response.json()
        except (ValueError, TypeError):
            body = {}
        err = (body or {}).get("error") or {}
        message = str(err.get("message") or "") if isinstance(err, dict) else ""
        if status == 429:
            delay = _retry_after_from(response.headers.get("Retry-After")) or 30
            raise self._rate_error(delay, self._error_kind(message), model=model, est=est)
        lowered = message.casefold()
        if status == 400 and any(term in lowered for term in (
                "context length", "too many tokens", "maximum context", "token limit")):
            raise GroqError(
                "context_too_large",
                "This request is too large for the selected AI model. Please try a shorter course or question.",
                400)
        if status == 400:
            raise GroqError("provider_rejected", "The AI provider rejected this request.", 502)
        if status in (401, 403):
            # A project-level restriction (e.g. "free tier is not
            # available for this project") will fail identically on
            # every Gemini model until the key/project changes: park
            # this model's scope in a long cooldown so the router's
            # skip logic routes around Gemini instantly instead of
            # spending two doomed calls per request.
            state = self._state(model)
            state["last_kind"] = "daily"
            get_scheduler().record_cooldown(
                self._scheduler_scope(model), 3600, "daily")
            raise GroqError("provider_restricted", "Gemini access is restricted. Contact the administrator.", 503)
        if status == 404:
            raise GroqError("unsupported_model", "The configured Gemini model is unavailable.", 503)
        raise GroqError("provider_error", "The AI provider is unavailable. Please try again.", 503)

    def _payload(self, system, messages, max_tokens, structured):
        contents = []
        for entry in messages:
            role = "model" if entry.get("role") == "assistant" else "user"
            contents.append({"role": role, "parts": [{"text": entry.get("content", "")}]})
        config = {"temperature": 0.2, "maxOutputTokens": int(max_tokens or 1800)}
        if structured:
            config["responseMimeType"] = "application/json"
        return {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": contents,
            "generationConfig": config,
        }

    def _gate(self, model, est):
        try:
            get_scheduler().before_request(
                self.feature, est_tokens=est, priority=self.priority,
                model=self._scheduler_scope(model))
        except DeferredRequest as deferred:
            raise GroqError(
                "quota_deferred",
                f"Waiting for AI quota; retry in about {deferred.retry_after} seconds.",
                429, retry_after=deferred.retry_after, rate_limit_kind=deferred.kind) from None

    def _record_usage(self, model, data):
        usage = (data or {}).get("usageMetadata") or {}
        try:
            get_scheduler().record_usage(
                self._scheduler_scope(model),
                prompt_tokens=int(usage.get("promptTokenCount") or 0),
                completion_tokens=int(usage.get("candidatesTokenCount") or 0))
        except Exception:  # noqa: BLE001 - usage bookkeeping must never fail a call
            pass

    @staticmethod
    def _parts_text(data):
        candidates = (data or {}).get("candidates") or []
        if not candidates:
            return "", None
        parts = ((candidates[0].get("content") or {}).get("parts")) or []
        text = "".join(str(p.get("text") or "") for p in parts if isinstance(p, dict))
        return text, candidates[0].get("finishReason")

    def _call_model(self, model, system, messages, *, structured, max_tokens):
        budget = min(int(max_tokens or 1800),
                     self._state(model).get("max_tokens", 8192))
        full_messages = [{"role": "system", "content": system}] + list(messages)
        est = self._estimated(full_messages, budget)
        _check_request_budget()
        self._gate(model, est)
        payload = self._payload(system, messages, budget, structured)
        url = f"{self.base_url}/models/{_bare(model)}:generateContent"
        headers = {"x-goog-api-key": self.key, "Content-Type": "application/json"}
        last_exc = None
        for attempt in range(2):
            _check_request_budget(spend=True)
            try:
                response = self.session.post(url, headers=headers, json=payload, timeout=(5, 60))
            except requests.Timeout:
                last_exc = GroqError("timeout", "The AI provider timed out. Please try again.", 504)
                if attempt == 0:
                    self.sleep(1.0)
                    continue
                raise last_exc from None
            except requests.RequestException:
                last_exc = GroqError("network_error", "The AI provider could not be reached. Please try again.", 503)
                if attempt == 0:
                    self.sleep(1.0)
                    continue
                raise last_exc from None
            self._raise_for_status(response, model, est)
            try:
                data = response.json()
            except (ValueError, TypeError):
                raise GroqError("invalid_response", "The AI provider returned an invalid response.") from None
            self._record_usage(model, data)
            text, finish = self._parts_text(data)
            if finish == "MAX_TOKENS" and not text.strip():
                raise GroqError("response_truncated", "The AI response was too long. Try a shorter course or question.")
            if not text.strip():
                raise GroqError("invalid_response", "The AI provider returned an empty answer. Please try again.")
            return text
        raise last_exc or GroqError("provider_error", "The AI provider is unavailable.")

    def _completion(self, system, messages, *, structured=True, max_tokens=1800):
        self._configured()
        chain = self._models or [self.model]
        est_hint = self._estimated(
            [{"content": system}] + list(messages), max_tokens or 1800)
        last_exc = None
        for index, model in enumerate(chain):
            if index < len(chain) - 1:
                unavailable = self._model_unavailable(model, est_hint)
                if unavailable is not None:
                    retry_after, kind = unavailable
                    _skip_exc = GroqError(
                        "rate_limited",
                        f"Gemini is rate limited. Please retry in about {retry_after} seconds.",
                        429, retry_after=retry_after, rate_limit_kind=kind)
                    _skip_exc._synthesized = True
                    last_exc = _pick_error(last_exc, _skip_exc)
                    continue
            try:
                return self._call_model(
                    model, system, messages, structured=structured, max_tokens=max_tokens)
            except GroqError as exc:
                if exc.code == "request_budget_exhausted" and last_exc is not None:
                    raise last_exc
                if exc.code in FALLBACK_CODES and index < len(chain) - 1:
                    last_exc = _pick_error(last_exc, exc)
                    continue
                if last_exc is not None:
                    raise _pick_error(last_exc, exc)
                raise
        raise last_exc

    @bounded_completion
    def chat(self, system, user, *, context=None, structured=True, max_tokens=None):
        messages = []
        for entry in context or []:
            if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                    or not isinstance(entry.get("content"), str)):
                raise ValueError("Invalid conversation context")
            messages.append({"role": entry["role"], "content": entry["content"]})
        messages.append({"role": "user", "content": user})
        content = self._completion(system, messages, structured=structured, max_tokens=max_tokens or 1800)
        if not structured:
            return content
        return parse_json_object(content)

    def chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        with _stream_budget():
            yield from self._chat_stream(
                system, user, context=context, structured=structured, max_tokens=max_tokens)

    def _chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        self._configured()
        messages = []
        for entry in context or []:
            if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                    or not isinstance(entry.get("content"), str)):
                raise ValueError("Invalid conversation context")
            messages.append({"role": entry["role"], "content": entry["content"]})
        messages.append({"role": "user", "content": user})
        chain = self._models or [self.model]
        est_hint = self._estimated(
            [{"content": system}] + list(messages), max_tokens or 1800)
        last_exc = None
        for index, model in enumerate(chain):
            if index < len(chain) - 1:
                unavailable = self._model_unavailable(model, est_hint)
                if unavailable is not None:
                    retry_after, kind = unavailable
                    _skip_exc = GroqError(
                        "rate_limited",
                        f"Gemini is rate limited. Please retry in about {retry_after} seconds.",
                        429, retry_after=retry_after, rate_limit_kind=kind)
                    _skip_exc._synthesized = True
                    last_exc = _pick_error(last_exc, _skip_exc)
                    continue
            yielded = False
            try:
                for piece in self._stream_model(
                        model, system, messages, structured=structured,
                        max_tokens=max_tokens or 1800):
                    yielded = True
                    yield piece
                return
            except GroqError as exc:
                if exc.code == "request_budget_exhausted" and last_exc is not None:
                    raise last_exc
                if not yielded and exc.code in FALLBACK_CODES and index < len(chain) - 1:
                    last_exc = _pick_error(last_exc, exc)
                    continue
                if not yielded and last_exc is not None:
                    raise _pick_error(last_exc, exc)
                raise
        raise last_exc

    def _stream_model(self, model, system, messages, *, structured, max_tokens):
        budget = min(int(max_tokens or 1800),
                     self._state(model).get("max_tokens", 8192))
        est = self._estimated([{"content": system}] + list(messages), budget)
        _check_request_budget()
        self._gate(model, est)
        payload = self._payload(system, messages, budget, structured)
        url = f"{self.base_url}/models/{_bare(model)}:streamGenerateContent?alt=sse"
        headers = {"x-goog-api-key": self.key, "Content-Type": "application/json"}
        _check_request_budget(spend=True)
        try:
            response = self.session.post(
                url, headers=headers, json=payload, timeout=(5, 120), stream=True)
        except requests.Timeout:
            raise GroqError("timeout", "The AI provider timed out. Please try again.", 504) from None
        except requests.RequestException:
            raise GroqError("network_error", "The AI provider could not be reached. Please try again.", 503) from None
        self._raise_for_status(response, model, est)
        for raw in response.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", "ignore") if isinstance(raw, bytes) else str(raw)
            if not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if not chunk or chunk == "[DONE]":
                continue
            try:
                data = json.loads(chunk)
            except (ValueError, TypeError):
                continue
            self._record_usage(model, data)
            text, _finish = self._parts_text(data)
            if text:
                yield text


def _stream_budget():
    from .groq import completion_budget

    return completion_budget()


class OpenRouterService(GroqService):
    """OpenRouter adapter: OpenAI-compatible chat completions over the
    shared Groq transport (scheduler gating, cooldowns, JSON-mode
    handling), with its own key, base URL, and zero-price ``:free``
    model chain. Only models confirmed `:free` in the OpenRouter
    catalogue may be configured here."""

    provider_name = "openrouter"

    def __init__(self, key=None, model=None, models=None, session=None,
                 sleep=time.sleep, feature=None, priority=None):
        if key is None:
            key = getattr(settings, "OPENROUTER_API_KEY", "")
        configured = models or getattr(settings, "OPENROUTER_MODELS", None) or DEFAULT_OPENROUTER_MODELS
        self._or_models = [_bare(m) for m in configured if m]
        super().__init__(
            key=key,
            model=_bare(model) if model else (self._or_models[0] if self._or_models else ""),
            base_url=getattr(settings, "OPENROUTER_BASE_URL", "") or "https://openrouter.ai/api/v1",
            session=session, sleep=sleep, feature=feature, priority=priority)

    def _scheduler_scope(self, model):
        return f"openrouter:{_bare(model)}"

    def _model_chain(self):
        return list(self._or_models)

    def with_model(self, model):
        other = OpenRouterService(
            key=self.key, model=_bare(model), models=self._or_models,
            session=self.session, sleep=self.sleep,
            feature=self.feature, priority=self.priority)
        other._model_states = self._model_states
        return other


class AIRouter(BaseAIService):
    """Ordered multi-provider router for one feature.

    Tries each candidate provider in routing-table order; falls through
    only on availability/quota errors (bounded by the shared completion
    budget). Model-level fallback inside each provider still applies.
    """

    def __init__(self, candidates, feature=None, priority=None):
        self.candidates = list(candidates)
        self.feature = feature
        self.priority = priority
        first = self.candidates[0] if self.candidates else None
        self.model = getattr(first, "model", "") or ""
        self._max_completion_tokens = getattr(first, "_max_completion_tokens", 8192)

    # -- chain / state delegation ----------------------------------------
    def _owner(self, model):
        bare = _bare(model)
        prefixed = str(model or "")
        for candidate in self.candidates:
            name = getattr(candidate, "provider_name", "groq")
            if name == "groq":
                if bare in candidate._model_chain() or prefixed in candidate._model_chain():
                    return candidate, bare
            elif prefixed.startswith(_PROVIDER_PREFIX.get(name, "")) and bare in candidate._model_chain():
                return candidate, bare
        return (self.candidates[0] if self.candidates else None), bare

    def _model_chain(self):
        chain = []
        for candidate in self.candidates:
            name = getattr(candidate, "provider_name", "groq")
            prefix = _PROVIDER_PREFIX.get(name, "")
            for model in candidate._model_chain():
                entry = f"{prefix}{_bare(model)}" if prefix else model
                if entry not in chain:
                    chain.append(entry)
        return chain

    def with_model(self, model):
        owner, bare = self._owner(model)
        if owner is None:
            return self
        return owner.with_model(bare)

    def _state(self, model):
        owner, bare = self._owner(model)
        if owner is not None and hasattr(owner, "_state"):
            return owner._state(bare)
        return {}

    # -- dynamic candidate ordering -------------------------------------------
    # Static per-feature order is only the tie-breaker: candidates whose
    # models are in provider cooldown (or nearly drained) are demoted
    # behind available ones for THIS call, using the shared scheduler
    # snapshots. This spreads load proactively instead of always burning
    # the first provider's quota until it fails. Every probe is guarded:
    # any failure keeps the static order untouched.
    def _candidate_availability(self, candidate, est):
        try:
            chain = candidate._model_chain()
        except Exception:  # noqa: BLE001
            return (0, 0, 0.0)
        if not isinstance(chain, (list, tuple)) or not chain:
            return (0, 0, 0.0)
        best = None
        for model in chain[:3]:
            try:
                unavailable = candidate._model_unavailable(model, est)
            except Exception:  # noqa: BLE001
                unavailable = None
            cooldown = int(unavailable[0]) if unavailable else 0
            ratio = 0.5
            try:
                scope_fn = getattr(candidate, "_scheduler_scope", None)
                scope_model = scope_fn(model) if callable(scope_fn) else model
                snap = get_scheduler().snapshot(model=scope_model) or {}
                remaining = snap.get("remaining_tokens")
                limit = snap.get("limit_tokens")
                if remaining is not None and limit:
                    ratio = max(0.0, min(1.0, remaining / limit))
            except Exception:  # noqa: BLE001
                pass
            score = (1 if cooldown else 0, cooldown, -ratio)
            if best is None or score < best:
                best = score
        return best or (0, 0, 0.0)

    def _ordered_candidates(self, system, user, context, max_tokens):
        candidates = list(self.candidates)
        if len(candidates) < 2:
            return candidates
        try:
            total_chars = len(system or "") + len(user or "")
            for entry in context or []:
                if isinstance(entry, dict):
                    total_chars += len(entry.get("content") or "")
            est = int(total_chars / 2.5) + min(int(max_tokens or 1800), 2000)
            indexed = list(enumerate(candidates))
            indexed.sort(key=lambda pair: (self._candidate_availability(pair[1], est), pair[0]))
            return [candidate for _, candidate in indexed]
        except Exception:  # noqa: BLE001 - ordering is an optimization only
            return candidates

    # -- completion ---------------------------------------------------------
    # NOTE: no @bounded_completion here. Each candidate adapter sets its
    # own per-call budget (GroqService.chat / GeminiService.chat); an
    # outer shared budget of 2 would be spent entirely by a failing
    # first provider's internal model chain, leaving the fallback
    # candidate born exhausted (request_budget_exhausted masking the
    # real fallback path).
    def chat(self, system, user, *, context=None, structured=True, max_tokens=None):
        last_exc = None
        ordered = self._ordered_candidates(system, user, context, max_tokens)
        for index, candidate in enumerate(ordered):
            try:
                return candidate.chat(
                    system, user, context=context, structured=structured,
                    max_tokens=max_tokens)
            except GroqError as exc:
                if exc.code == "request_budget_exhausted" and last_exc is not None:
                    raise last_exc
                if index < len(self.candidates) - 1:
                    # Availability first: any provider failure (quota,
                    # auth, malformed output, 5xx) tries the next
                    # provider; content validation still happens in the
                    # workflows layer on whichever provider answered.
                    last_exc = _pick_error(last_exc, exc)
                    continue
                if last_exc is not None:
                    raise _pick_error(last_exc, exc)
                raise
        raise last_exc

    def chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        last_exc = None
        ordered = self._ordered_candidates(system, user, context, max_tokens)
        for index, candidate in enumerate(ordered):
            yielded = False
            try:
                for piece in candidate.chat_stream(
                        system, user, context=context, structured=structured,
                        max_tokens=max_tokens):
                    yielded = True
                    yield piece
                return
            except GroqError as exc:
                if exc.code == "request_budget_exhausted" and last_exc is not None:
                    raise last_exc
                if not yielded and exc.code in FALLBACK_CODES and index < len(self.candidates) - 1:
                    last_exc = _pick_error(last_exc, exc)
                    continue
                if not yielded and last_exc is not None:
                    raise _pick_error(last_exc, exc)
                raise
        raise last_exc


logger = logging.getLogger(__name__)


def _key_looks_valid(provider, key):
    """Format sanity for provider keys (values are never logged).

    Guards against the observed failure mode of `.env` corruption
    (pasted prose overwriting a key line): a malformed key is ignored
    with a server-log warning instead of producing doomed API calls.
    """
    value = (key or "").strip()
    if provider == "openrouter":
        return bool(re.fullmatch(r"sk-or-v1-[0-9a-f]{64}", value))
    if provider == "gemini":
        return (len(value) >= 39 and not any(c.isspace() for c in value)
                and (value.startswith("AQ.") or value.startswith("AIza")))
    return bool(value)


def build_service(feature=None, priority=None):
    """Build the routed service for a feature from configured providers.

    Providers without keys are skipped. With a single candidate the
    plain candidate service is returned (Groq-only deployments behave
    exactly as before).
    """
    order = FEATURE_PROVIDER_ORDER.get(feature, ["groq"])
    candidates = []
    for provider in order:
        if provider == "groq":
            candidates.append(GroqService(feature=feature, priority=priority))
        elif provider == "gemini":
            key = (getattr(settings, "GEMINI_API_KEY", "") or "").strip()
            if key and _key_looks_valid(provider, key):
                candidates.append(GeminiService(key=key, feature=feature, priority=priority))
            elif key:
                logger.warning(
                    "GEMINI_API_KEY in backend/.env looks malformed (length %d) — "
                    "ignoring the Gemini candidate. Check for duplicate assignments "
                    "or accidentally pasted text.", len(key))
        elif provider == "openrouter":
            key = (getattr(settings, "OPENROUTER_API_KEY", "") or "").strip()
            if key and _key_looks_valid(provider, key):
                candidates.append(OpenRouterService(key=key, feature=feature, priority=priority))
            elif key:
                logger.warning(
                    "OPENROUTER_API_KEY in backend/.env looks malformed (length %d) — "
                    "ignoring the OpenRouter candidate. Check for duplicate assignments "
                    "or accidentally pasted text.", len(key))
    if not candidates:
        return GroqService(feature=feature, priority=priority)
    if len(candidates) == 1:
        return candidates[0]
    # Non-last candidates must fail fast on 429/cooldown (no in-request
    # sleeps): the router will try the next provider immediately.
    for candidate in candidates[:-1]:
        if hasattr(candidate, "_sleep_on_429_last"):
            candidate._sleep_on_429_last = False
    return AIRouter(candidates, feature=feature, priority=priority)
