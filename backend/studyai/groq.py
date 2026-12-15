"""Backend-only Groq transport. No credentials or raw provider errors leave this module."""

import json
import math
import random
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache, wraps
from threading import BoundedSemaphore, Lock

import requests
from django.conf import settings

from .ai_scheduler import FEATURE_PRIORITY, DeferredRequest, get_scheduler
from .ai_scheduler import parse_duration as _parse_duration


# Feature (task kind) -> dedicated environment variable. Every AI feature
# exclusively uses its own key; there is deliberately no shared fallback.
FEATURE_ENV_VARS = {
    "analysis": "GROQ_API_KEY_COURSE_ANALYSIS",
    "quiz": "GROQ_API_KEY_QUIZ_GENERATION",
    "corrective_practice": "GROQ_API_KEY_CORRECTIVE_PRACTICE",
    "tutor": "GROQ_API_KEY_AI_TUTOR",
    "knowledge_dna": "GROQ_API_KEY_KNOWLEDGE_DNA",
    "mistake_diagnosis": "GROQ_API_KEY_MISTAKE_DETECTIVE",
    "teach_back": "GROQ_API_KEY_TEACH_BACK",
    "exam_rescue": "GROQ_API_KEY_EXAM_RESCUE",
    "study_plan": "GROQ_API_KEY_STUDY_PLAN",
    "recommendations": "GROQ_API_KEY_RECOMMENDATIONS",
    "explanation": "GROQ_API_KEY_QUIZ_EXPLANATION",
    "weaknesses": "GROQ_API_KEY_WEAKNESSES",
    "follow_ups": "GROQ_API_KEY_FOLLOW_UPS",
    "offline_study_pack": "GROQ_API_KEY_OFFLINE_STUDY_PACK",
}

# Quality-compatible fallback chains by primary model (used when a model's
# quota is exhausted). Per-feature env GROQ_FALLBACK_MODEL_<FEATURE> overrides.
DEFAULT_FALLBACKS = {
    "openai/gpt-oss-120b": ["qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
    "qwen/qwen3.8-27b": ["openai/gpt-oss-120b", "openai/gpt-oss-20b"],
    "openai/gpt-oss-20b": ["qwen/qwen3.8-27b", "allam-2-7b"],
    "allam-2-7b": ["openai/gpt-oss-20b", "qwen/qwen3.8-27b"],
}

# Provider-verified context/completion windows for the known chain models.
# Catalog verification (_verify_for) refreshes these when available; unknown
# models keep the conservative defaults below.
MODEL_LIMITS = {
    "allam-2-7b": {"context_window": 4096, "max_completion_tokens": 4096},
    "openai/gpt-oss-20b": {"context_window": 131072, "max_completion_tokens": 65536},
    "openai/gpt-oss-120b": {"context_window": 131072, "max_completion_tokens": 65536},
    "qwen/qwen3.8-27b": {"context_window": 131072, "max_completion_tokens": 16384},
    # Gemini free-tier models (AI Studio docs, verified Dec 2026): 1M-class
    # context windows; output capped conservatively for budgeting.
    "gemini-3.5-flash-lite": {"context_window": 1048576, "max_completion_tokens": 65536},
    "gemini-3.8-flash": {"context_window": 1048576, "max_completion_tokens": 65536},
    "gemini-3.6-flash": {"context_window": 1048576, "max_completion_tokens": 65536},
    # OpenRouter zero-price defaults (live /api/v1/models catalogue):
    # context windows as published; output budgeted conservatively.
    "z-ai/glm-5.3:free": {"context_window": 1048576, "max_completion_tokens": 8192},
    "google/gemma-4-31b-it:free": {"context_window": 262144, "max_completion_tokens": 8192},
    "google/gemma-4-26b-a4b-it:free": {"context_window": 262144, "max_completion_tokens": 8192},
}
_DEFAULT_CONTEXT_WINDOW = 8192
_DEFAULT_MAX_COMPLETION = 8192
_CONTEXT_SAFETY_TOKENS = 384
_MIN_COMPLETION_TOKENS = 512
_COMPACTION_MARKER = "\n[... passage truncated to fit the model context ...]\n"


def conservative_token_estimate(text):
    """Upper-bound token estimate for French/English/Arabic/code text.

    Provider tokenizers differ per model and no exact local tokenizer is
    available for every chain model, so this deliberately overestimates:
    Arabic script ~1.5 chars/token, everything else ~2.5 chars/token
    (code and identifiers tokenize far denser than English prose at the
    traditional 3.5-4 chars/token).
    """
    value = str(text or "")
    arabic = sum(1 for ch in value if "\u0600" <= ch <= "\u06ff")
    other = len(value) - arabic
    return int(arabic / 1.5 + other / 2.5) + 8

_feature_slots = {}
_request_budget = ContextVar("groq_request_budget", default=None)


@contextmanager
def completion_budget(attempts=2):
    """One budget across nested transport, model and validation retries.

    Mutable state is shared by sibling services in this execution context,
    not by concurrent requests. Only actual completion HTTP attempts spend it.
    Multi-provider callers pass a larger attempts budget (per candidate)
    so fallbacks are not born exhausted by an earlier provider's chain.
    """
    if _request_budget.get() is not None:
        yield
        return
    token = _request_budget.set({"remaining": max(1, int(attempts or 2))})
    try:
        yield
    finally:
        _request_budget.reset(token)


def bounded_completion(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with completion_budget():
            return function(*args, **kwargs)
    return wrapped


def parse_json_object(content):
    """Parse a JSON object deterministically, recovering minor framing issues.

    Handles surrounding whitespace, markdown code fences and brief preamble
    text by decoding the first complete JSON object. Never invents content:
    truncated or malformed JSON still raises ``invalid_json``.
    """
    if not isinstance(content, str):
        raise GroqError("invalid_json", "The AI provider returned invalid JSON.")
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        while lines and lines[-1].strip().startswith("```"):
            lines.pop()
        text = "\n".join(lines).strip()
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except (TypeError, ValueError):
        pass
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            result, _ = decoder.raw_decode(text[match.start():])
        except (TypeError, ValueError):
            continue
        if isinstance(result, dict):
            return result
    raise GroqError("invalid_json", "The AI provider returned invalid JSON.")


def _check_request_budget(*, spend=False):
    budget = _request_budget.get()
    if budget is not None:
        if budget["remaining"] <= 0:
            raise GroqError(
                "request_budget_exhausted",
                "The AI could not finish within two generation attempts. Saved progress is preserved.",
            )
        if spend:
            budget["remaining"] -= 1


_CHAIN_FALLBACK_CODES = {
    "rate_limited", "quota_deferred", "provider_rejected",
    "unsupported_model", "context_too_large", "timeout", "network_error",
    "provider_error", "response_truncated", "provider_restricted",
    "invalid_api_key", "invalid_json",
}


def _pick_error(current, new):
    """Prefer the failure with the soonest reliable retry: a synthesized
    skip error carrying a 6-hour provider cooldown must never mask a
    genuine 40-second rate-limit retry from another candidate."""
    if current is None:
        return new

    def _wait(err):
        val = getattr(err, "retry_after", None)
        return val if isinstance(val, (int, float)) and val > 0 else float("inf")

    new_synth = getattr(new, "_synthesized", False)
    cur_synth = getattr(current, "_synthesized", False)
    if new_synth and not cur_synth:
        # A short synthesized skip (e.g. Groq bucket refills in <2 min)
        # beats a real error whose retry is far away (daily cooldown):
        # surfacing the daily error blocks the frontend's bounded retry
        # and fails a request that would succeed moments later.
        if _wait(new) <= 120 and _wait(current) > 300:
            return new
        return current
    if cur_synth and not new_synth:
        if _wait(current) <= 120 and _wait(new) > 300:
            return current
        return new
    return new if _wait(new) < _wait(current) else current


def _slot_for(feature):
    """Independent bounded-concurrency slot (queue) per feature."""
    if feature not in _feature_slots:
        limit = max(1, int(getattr(settings, "GROQ_FEATURE_CONCURRENCY", 2) or 2))
        _feature_slots[feature] = BoundedSemaphore(limit)
    return _feature_slots[feature]


class GroqError(Exception):
    def __init__(self, code, message, status=502, retry_after=None, rate_limit_kind=None):
        super().__init__(message)
        self.code, self.status = code, status
        self.retry_after = retry_after
        self.rate_limit_kind = rate_limit_kind  # "tokens" | "requests" | None


class BaseAIService:
    """Shared interface for every provider adapter (Groq, Gemini,
    OpenRouter) and the multi-provider router.

    Workflows treat any BaseAIService uniformly: chat/chat_stream with an
    optional max_tokens budget, a model chain for fitting/fallback, and
    per-model state. Provider-specific scheduler scopes keep quotas
    isolated per provider+model in the shared AiQuotaState table.
    """

    def _scheduler_scope(self, model):
        return str(model or "")

    def _model_unavailable(self, model, est):
        """(retry_after, kind) when tracked state already says this model
        cannot serve ~est tokens right now, else None.

        Lets a fallback chain skip a cooled/deeply-drained model
        immediately instead of sleeping through its cooldown (up to 90s
        per model) or spending a provider call to rediscover an empty
        bucket. The snapshot branch is deliberately conservative
        (remaining below ~35% of the estimate, floored at 250 tokens):
        estimates are upper bounds, so a model with remaining < est can
        often still serve the actual request.
        """
        kind = None
        try:
            kind = self._state(model).get("last_kind")
        except Exception:  # noqa: BLE001
            pass
        try:
            cd = self._cooldown_block(model, est)
            if cd > 0:
                return cd, kind
        except Exception:  # noqa: BLE001
            pass
        try:
            snap = get_scheduler().snapshot(model=self._scheduler_scope(model))
        except Exception:  # noqa: BLE001
            return None
        remaining = snap.get("remaining_tokens")
        if remaining is None or not est or remaining >= max(250, int(est * 0.35)):
            return None
        retry_after = 60
        reset = snap.get("reset_tokens_at")
        try:
            if isinstance(reset, datetime):
                retry_after = max(1, math.ceil((reset - datetime.now(timezone.utc)).total_seconds()))
            elif reset is not None:
                retry_after = max(1, math.ceil(float(reset) - time.monotonic()))
        except (TypeError, ValueError, OverflowError):
            pass
        return retry_after, kind or "tokens"


class GroqService(BaseAIService):
    def __init__(self, key=None, model=None, base_url=None, session=None, sleep=time.sleep, feature=None, priority=None):
        self.feature = feature
        self.priority = FEATURE_PRIORITY.get(feature, 1) if priority is None else priority
        if key is None:
            # Feature services use ONLY their dedicated key — never the legacy
            # shared GROQ_API_KEY and never another feature's key.
            keys = getattr(settings, "GROQ_FEATURE_KEYS", {}) or {}
            key = keys.get(feature, "") if feature else ""
        self.key = (key or "").strip()
        if model is None:
            # Per-feature model override, falling back to the shared model only.
            models = getattr(settings, "GROQ_FEATURE_MODELS", {}) or {}
            model = (models.get(feature, "") if feature else "") or settings.GROQ_MODEL
        self.model = (model or "").strip()
        self.base_url = (base_url or settings.GROQ_BASE_URL).rstrip("/")
        self.session = session or requests
        self.sleep = sleep
        self._verified_until = 0
        self._json_verified_until = 0
        self._max_completion_tokens = MODEL_LIMITS.get(
            self.model, {}).get("max_completion_tokens", _DEFAULT_MAX_COMPLETION)
        self._rate_limited_until = 0
        self._last_rate_limit_kind = None
        # Set False by the multi-provider router on non-last candidates:
        # their internal chains must fail fast on 429/cooldown so the
        # next provider is tried immediately (measured: up to ~90s of
        # dead sleeping per cooled model before this).
        self._sleep_on_429_last = True
        self._lock = Lock()
        self._model_states = {}

    def _state(self, model):
        limits = MODEL_LIMITS.get(model or "", {})
        return self._model_states.setdefault(model or "", {
            "max_tokens": limits.get("max_completion_tokens", _DEFAULT_MAX_COMPLETION),
            "context_window": limits.get("context_window", _DEFAULT_CONTEXT_WINDOW),
            "verified_until": 0, "json_until": 0,
            "cooldown_until": 0, "cooldown_est": 0, "last_kind": None,
        })

    def _model_chain(self):
        primary = self.model or ""
        configured = (getattr(settings, "GROQ_FEATURE_FALLBACK_MODELS", {}) or {}).get(self.feature) if self.feature else None
        fallbacks = configured if configured else DEFAULT_FALLBACKS.get(primary, [])
        chain = []
        for model in [primary, *fallbacks]:
            if model and model not in chain:
                chain.append(model)
        return chain

    def _ordered_chain(self):
        now = time.monotonic()

        def cooled(model):
            if self._state(model)["cooldown_until"] > now:
                return True
            # DB-persisted provider cooldowns survive restarts; the
            # in-process state alone forgets them, so demote by the
            # scheduler's shared view too.
            try:
                return get_scheduler().provider_cooldown(self._scheduler_scope(model))[0] > 0
            except Exception:  # noqa: BLE001 - ordering must never fail a call
                return False
        return [m for _, m in sorted(enumerate(self._model_chain()),
                                     key=lambda pair: (cooled(pair[1]), pair[0]))]

    def with_model(self, model):
        """A sibling service for another model in the chain, sharing key,
        feature, priority, transport, and per-model verification state."""
        other = GroqService(
            key=self.key, model=model, base_url=self.base_url,
            session=self.session, sleep=self.sleep,
            feature=self.feature, priority=self.priority,
        )
        other._model_states = self._model_states
        return other

    @property
    def demo_mode(self):
        return not bool(self.key)

    def _configured(self):
        if not self.key:
            env_var = FEATURE_ENV_VARS.get(self.feature, "the feature's GROQ_API_KEY_* variable")
            label = f" for {self.feature}" if self.feature else ""
            raise GroqError(
                "missing_api_key",
                f"AI is unavailable{label}: set {env_var} on the server (no fallback key is used).", 503,
            )
        if not self._model_chain():
            raise GroqError("missing_model", "AI is unavailable: configure a Groq model on the server.", 503)

    def _provider_message(self, response):
        try:
            data = response.json()
            message = data.get("error", {}).get("message", "")
            return message if isinstance(message, str) else ""
        except (ValueError, TypeError, AttributeError, OverflowError):
            return ""

    def _rate_limit_kind(self, response):
        """Exhausted bucket: provider message names it authoritatively;
        otherwise lowest remaining/limit ratio (both buckets are always
        present in headers, so presence alone proves nothing)."""
        message = self._provider_message(response).casefold()
        if "per day" in message or "daily" in message:
            return "daily"
        if "token" in message:
            return "tokens"
        if "request" in message:
            return "requests"
        headers = {k.lower(): v for k, v in (response.headers or {}).items()}

        def _ratio(remaining_name, limit_name):
            try:
                remaining = float(headers[remaining_name])
                limit = float(headers[limit_name])
                return remaining / limit if limit else None
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                return None

        token_ratio = _ratio("x-ratelimit-remaining-tokens", "x-ratelimit-limit-tokens")
        request_ratio = _ratio("x-ratelimit-remaining-requests", "x-ratelimit-limit-requests")
        if token_ratio is not None and request_ratio is not None:
            return "tokens" if token_ratio <= request_ratio else "requests"
        if token_ratio is not None:
            return "tokens"
        if request_ratio is not None:
            return "requests"
        if "x-ratelimit-reset-tokens" in headers:
            return "tokens"
        if "x-ratelimit-reset-requests" in headers:
            return "requests"
        return None

    def _retry_after(self, response):
        headers = {k.lower(): v for k, v in (response.headers or {}).items()}
        header = headers.get("retry-after", "")
        if header:
            try:
                delay = float(header)
            except ValueError:
                try:
                    delay = (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds()
                except (TypeError, ValueError, OverflowError):
                    delay = 0
            if math.isfinite(delay) and delay > 0:
                return min(math.ceil(delay), 86400)
        # The provider's 429 message states the exact wait for the binding
        # limit (which may be a per-model sublimit absent from headers);
        # prefer it over header resets of unrelated longer windows.
        message = self._provider_message(response)
        match = re.search(
            r"(?:try again in|retry after)\s+((?:\d+(?:\.\d+)?\s*(?:ms|[smhd])\s*)+)",
            message, re.IGNORECASE,
        )
        if match:
            delay = _parse_duration(match.group(1))
            if delay:
                return delay
        # Fallback: reset of the exhausted bucket (lowest remaining ratio).
        kind = self._rate_limit_kind(response)
        ordered = ("x-ratelimit-reset-tokens", "x-ratelimit-reset-requests") if kind != "requests" else (
            "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens")
        for name in ordered:
            delay = _parse_duration(headers.get(name))
            if delay:
                return delay
        return None

    def _cooldown_block(self, model, est):
        """Respect provider backoff even for smaller requests and other keys."""
        state = self._state(model)
        remaining, kind = get_scheduler().provider_cooldown(self._scheduler_scope(model))
        if kind:
            state["last_kind"] = kind
        return max(0, remaining, math.ceil(state["cooldown_until"] - time.monotonic()))

    def _rate_error(self, delay, kind=None, model=None, est=0):
        state = self._state(model or self.model)
        state["cooldown_until"] = max(state["cooldown_until"], time.monotonic() + delay)
        if est:
            state["cooldown_est"] = int(est)
        state["last_kind"] = kind
        self._rate_limited_until = state["cooldown_until"]
        self._last_rate_limit_kind = kind
        get_scheduler().record_cooldown(self._scheduler_scope(model or self.model), delay, kind)
        return GroqError(
            "rate_limited",
            f"Groq is rate limited. Please retry in about {delay} seconds.",
            429, retry_after=delay, rate_limit_kind=kind,
        )

    def _wait_for_cooldown(self, model, est=0):
        """Queue in-request until a provider cooldown expires (bounded).

        Returns True when the model may be called now, False when the wait
        cap is exhausted and the caller should surface ``rate_limited`` with
        the provider's retry time for the frontend's queued retry.
        """
        cap = float(getattr(settings, "AI_QUEUE_MAX_WAIT_SECONDS", 90) or 0)
        if self._cooldown_block(model, est) > cap:
            return False
        deadline = time.monotonic() + cap
        while True:
            remaining = self._cooldown_block(model, est)
            if remaining <= 0:
                return True
            if time.monotonic() >= deadline:
                return False
            self.sleep(min(float(remaining), 5.0))

    def _estimated_tokens(self, payload):
        if not payload or not isinstance(payload, dict):
            return 50
        # Cap the output component: providers count ACTUAL completion tokens,
        # and a large budget cap (e.g. 3072 for analysis) would otherwise make
        # the scheduler gate far stricter than the provider itself.
        # Per-feature caps match measured outputs (analysis sections return
        # ~500-900 tokens, quiz batches ~320/question): a flat 2000 made
        # sequential background chunks wait for bucket refills they did
        # not need. The worker-side _quiz_est_tokens mirror uses 1600.
        output_cap = {"analysis": 900, "quiz": 1600, "corrective_practice": 1200}.get(
            self.feature, 2000)
        total = min(int(payload.get("max_tokens") or 0), output_cap)
        for message in payload.get("messages") or []:
            if isinstance(message, dict):
                total += conservative_token_estimate(message.get("content"))
        return max(50, total)

    def _input_token_estimate(self, messages):
        total = 0
        for message in messages or []:
            if isinstance(message, dict):
                total += conservative_token_estimate(message.get("content"))
        return total + 8 * len(messages or [])

    def _compact_messages_for_model(self, model, messages, requested):
        """Recalculate the whole request for ``model`` before transmission.

        Returns (messages, completion_budget) that fit the model's window
        with at least the minimum completion budget preserved, compacting
        the largest message (course passages) from the middle when needed.
        Raises ``context_too_large`` locally — no HTTP call — when even a
        compacted request cannot fit.
        """
        state = self._state(model)
        window = int(state.get("context_window") or _DEFAULT_CONTEXT_WINDOW)
        max_allowed = int(state.get("max_tokens") or _DEFAULT_MAX_COMPLETION)
        desired = max(1, min(int(requested or 1800), max_allowed))
        reserve = min(desired, max(_MIN_COMPLETION_TOKENS, window // 4))
        allowance = window - reserve - _CONTEXT_SAFETY_TOKENS
        if allowance < _MIN_COMPLETION_TOKENS:
            raise GroqError(
                "context_too_large",
                "This request is too large for the selected AI model. Please try a shorter course or question.",
                400,
            )
        compacted = [dict(m) if isinstance(m, dict) else m for m in (messages or [])]
        for _ in range(8):
            estimate = self._input_token_estimate(compacted)
            if estimate <= allowance:
                break
            idx = max(
                range(len(compacted)),
                key=lambda i: len(str(compacted[i].get("content") or "")) if isinstance(compacted[i], dict) else 0,
            )
            content = str(compacted[idx].get("content") or "")
            excess_chars = int((estimate - allowance) * 2.5) + len(_COMPACTION_MARKER)
            keep = max(600, len(content) - excess_chars)
            if keep >= len(content):
                break
            head = int(keep * 0.45)
            tail = keep - head
            compacted[idx]["content"] = content[:head] + _COMPACTION_MARKER + content[len(content) - tail:]
        budget = self._fit_completion_budget(model, compacted, desired)
        return compacted, budget

    def _enforce_context_budget(self, model, payload):
        """Last-line check inside _request: cap or reject before any spend."""
        if not isinstance(payload, dict) or not payload.get("messages"):
            return payload
        state = self._state(model)
        window = int(state.get("context_window") or _DEFAULT_CONTEXT_WINDOW)
        remaining = window - self._input_token_estimate(payload["messages"]) - _CONTEXT_SAFETY_TOKENS
        if remaining < _MIN_COMPLETION_TOKENS:
            raise GroqError(
                "context_too_large",
                "This request is too large for the selected AI model. Please try a shorter course or question.",
                400,
            )
        requested = int(payload.get("max_tokens") or 0)
        if requested > remaining:
            payload = {**payload, "max_tokens": remaining}
        return payload

    def _fit_completion_budget(self, model, messages, requested):
        """Cap ``max_tokens`` so input + completion fits the model window.

        Raises a distinct ``context_too_large`` error before any HTTP call
        when even a minimal completion cannot fit, instead of spending a
        provider request on a predictable 400.
        """
        state = self._state(model)
        context_window = int(state.get("context_window") or _DEFAULT_CONTEXT_WINDOW)
        max_allowed = int(state.get("max_tokens") or _DEFAULT_MAX_COMPLETION)
        remaining = context_window - self._input_token_estimate(messages) - _CONTEXT_SAFETY_TOKENS
        if remaining < _MIN_COMPLETION_TOKENS:
            raise GroqError(
                "context_too_large",
                "This request is too large for the selected AI model. Please try a shorter course or question.",
                400,
            )
        return max(_MIN_COMPLETION_TOKENS, min(int(requested or 1800), max_allowed, remaining))

    def _request(self, method, path, *, payload=None, model_override=None, sleep_on_429=True):
        self._configured()
        effective_model = model_override or (payload or {}).get("model") or self.model
        is_catalog = path == "models"
        est = self._estimated_tokens(payload)
        if not is_catalog:
            _check_request_budget()
        # Cooldown check BEFORE the scheduler gate: a cooled-down model must
        # not burn shared quota (the gate spends on entry) for a request
        # that will never reach the provider.
        state = self._state(effective_model)
        remaining = self._cooldown_block(effective_model, est)
        # Only sleep through a cooldown in-request when this service is
        # the caller's last resort (sleep_on_429): when a router has
        # further candidates, fail fast so they can serve immediately
        # instead of burning up to 90s per cooled model.
        if remaining > 0 and not (sleep_on_429 and self._wait_for_cooldown(effective_model, est)):
            remaining = self._cooldown_block(effective_model, est) or remaining
            raise GroqError(
                "rate_limited", f"Groq is rate limited. Please retry in about {remaining} seconds.",
                429, retry_after=remaining, rate_limit_kind=state.get("last_kind"),
            )
        if not is_catalog:
            # Centralized last-line enforcement for every completion path:
            # cap or reject here, before scheduler spend and any HTTP call.
            payload = self._enforce_context_budget(effective_model, payload)
            est = self._estimated_tokens(payload)
        slot = _slot_for(self.feature)
        budget = _request_budget.get()
        attempts = min(3, budget["remaining"]) if budget is not None and not is_catalog else 3
        waited_for_429 = False
        for attempt in range(attempts):
            if not is_catalog:
                _check_request_budget()
                # Every actual attempt reserves its own cost. Background
                # work defers immediately; the worker owns the retry timer.
                try:
                    get_scheduler().before_request(
                        self.feature, est_tokens=est, priority=self.priority, model=self._scheduler_scope(effective_model),
                    )
                except DeferredRequest as deferred:
                    raise GroqError(
                        "quota_deferred",
                        f"Waiting for Groq quota (scheduler reserve); retry in about {deferred.retry_after} seconds.",
                        429, retry_after=deferred.retry_after, rate_limit_kind=deferred.kind,
                    ) from None
            try:
                slot.acquire()
                try:
                    if not is_catalog:
                        _check_request_budget(spend=True)
                    response = self.session.request(
                        method, f"{self.base_url}/{path}",
                        headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                        json=payload, timeout=(5, 30),
                    )
                finally:
                    slot.release()
                if not is_catalog:
                    get_scheduler().record_headers(response.headers, model=self._scheduler_scope(effective_model))
            except requests.Timeout:
                if attempt < attempts - 1:
                    self.sleep(min(8, 0.5 * 2**attempt))
                    continue
                raise GroqError("timeout", "The AI provider timed out. Please try again.", 504) from None
            except requests.RequestException:
                if attempt < attempts - 1:
                    self.sleep(min(8, 0.5 * 2**attempt))
                    continue
                raise GroqError("network_error", "The AI provider could not be reached. Please try again.", 503) from None
            if response.status_code == 429:
                wait = self._retry_after(response)
                kind = self._rate_limit_kind(response)
                error = self._rate_error(wait or 10, kind, model=effective_model, est=est)
                # A 429 produced no completion: queue briefly and retry the
                # same logical request once when the provider's own wait is
                # short, instead of surfacing an error immediately.
                if (sleep_on_429 and wait is not None and wait <= 90 and not waited_for_429
                        and attempt < attempts - 1):
                    waited_for_429 = True
                    self.sleep(float(wait))
                    continue
                raise error
            if response.status_code in (500, 502, 503, 504) and attempt < attempts - 1:
                self.sleep(min(8, 0.5 * 2**attempt + random.uniform(0, 0.2)))
                continue
            if not response.ok:
                if response.status_code in (400, 413):
                    provider_text = self._provider_message(response).casefold()
                    if any(term in provider_text for term in (
                            "context_length", "context length", "context window",
                            "maximum context", "too many tokens", "max_tokens")):
                        raise GroqError(
                            "context_too_large",
                            "This request is too large for the selected AI model. Please try a shorter course or question.",
                            400,
                        )
                codes = {
                    400: ("provider_rejected", "The AI provider rejected this request.", 502),
                    401: ("invalid_api_key", "Groq authentication failed. Contact the administrator.", 503),
                    402: ("quota_exceeded", "Groq quota is unavailable. Contact the administrator.", 503),
                    403: ("provider_restricted", "Groq access is restricted. Contact the administrator.", 503),
                    404: ("unsupported_model", "The configured Groq model is unavailable.", 503),
                }
                code, message, status = codes.get(
                    response.status_code, ("provider_error", "The AI provider is unavailable. Please try again.", 503)
                )
                raise GroqError(code, message, status)
            try:
                return response.json()
            except (ValueError, TypeError):
                raise GroqError("invalid_response", "The AI provider returned an invalid response.") from None
        raise GroqError("provider_error", "The AI provider is unavailable.")

    def _verify_for(self, model, *, structured=False):
        """Verify one model (catalog + JSON probe, cached per model).
        The JSON probe budget is 512 tokens: reasoning models (gpt-oss)
        fail JSON validation at tiny budgets because reasoning consumes
        the completion allowance first."""
        self._configured()
        state = self._state(model)
        with self._lock:
            if state["verified_until"] <= time.monotonic():
                data = self._request("GET", "models", model_override=model)
                if not isinstance(data, dict) or not isinstance(data.get("data"), list):
                    raise GroqError("invalid_response", "Groq returned an invalid model list.")
                entry = next((m for m in data["data"] if isinstance(m, dict) and m.get("id") == model), None)
                if entry is None or entry.get("active") is False:
                    raise GroqError("unsupported_model", "The configured Groq model is unavailable.", 503)
                try:
                    limit = int(entry.get("max_completion_tokens", 8192))
                    state["max_tokens"] = limit if limit > 0 else 8192
                except (ValueError, TypeError):
                    state["max_tokens"] = 8192
                try:
                    window = int(entry.get("context_window") or 0)
                    if window > 0:
                        state["context_window"] = window
                except (ValueError, TypeError):
                    pass
                if model == self.model:
                    self._max_completion_tokens = state["max_tokens"]
                state["verified_until"] = time.monotonic() + 3600
            if structured and state["json_until"] <= time.monotonic():
                try:
                    data = self._request("POST", "chat/completions", payload={
                        "model": model,
                        "messages": [{"role": "system", "content": "Return a JSON object."},
                                     {"role": "user", "content": 'Return {"ready":true}.'}],
                        "temperature": 0.2, "max_tokens": 512,
                        "response_format": {"type": "json_object"},
                    })
                    content = data["choices"][0]["message"]["content"]
                    if json.loads(content) != {"ready": True}:
                        raise ValueError()
                except GroqError as exc:
                    if exc.code == "provider_rejected":
                        raise GroqError("unsupported_model", "The configured Groq model does not support JSON mode.", 503) from None
                    raise
                except (ValueError, TypeError, KeyError, IndexError):
                    raise GroqError("invalid_response", "The Groq model did not return valid JSON.") from None
                state["json_until"] = time.monotonic() + 3600
        return state

    def verify_model(self, *, structured=False):
        """Check catalog availability and probe JSON mode before structured work (cached for an hour)."""
        self._verify_for(self.model, structured=structured)

    def _completion_with_model(self, model, messages, *, json_mode=False, max_tokens=1800,
                               retry_rejection=True, sleep_on_429=True):
        max_allowed = self._state(model)["max_tokens"]
        budget = min(max_tokens, max_allowed)
        messages, budget = self._compact_messages_for_model(model, messages, budget)
        for attempt in range(3):
            effective_budget = self._fit_completion_budget(model, messages, budget)
            payload = {"model": model, "messages": messages, "temperature": 0.2, "max_tokens": effective_budget}
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            try:
                data = self._request("POST", "chat/completions", payload=payload, sleep_on_429=sleep_on_429)
            except GroqError as exc:
                # Long structured outputs can fail provider JSON validation
                # when truncated by the token budget; retry once with a
                # doubled budget on the same model before falling back.
                if retry_rejection and exc.code == "provider_rejected" and attempt < 2 and budget < max_allowed:
                    budget = min(max_allowed, budget * 2)
                    continue
                raise
            try:
                choice = data["choices"][0]
                reason = choice["finish_reason"]
                content = choice["message"]["content"]
            except (KeyError, IndexError, TypeError):
                raise GroqError("invalid_response", "Groq returned a malformed answer. Please try again.") from None
            if reason == "length":
                if attempt < 2 and budget < max_allowed:
                    budget = min(max_allowed, budget * 2)
                    continue
                raise GroqError(
                    "response_truncated",
                    "The AI response was too long for the configured Groq model. Try a shorter course or question.",
                )
            if reason == "content_filter":
                raise GroqError(
                    "provider_restricted", "Groq could not answer this request due to provider restrictions.", 503,
                )
            if reason != "stop":
                raise GroqError("invalid_response", "Groq could not finish this answer. Please try again.")
            if not isinstance(content, str) or not content.strip():
                if attempt < 1 and budget < max_allowed:
                    budget = min(max_allowed, budget * 2)
                    continue
                raise GroqError("empty_response", "Groq returned an empty answer. Please try again.")
            return content
        raise GroqError("response_truncated", "The AI response was too long. Try a shorter course or question.")

    def _completion(self, messages, *, json_mode=False, max_tokens=1800):
        """Try models in chain order (cooled-down models last); quota
        exhaustion on one model falls through to the next quality-compatible
        fallback instead of failing the request."""
        chain = self._ordered_chain()
        last_exc = None
        for index, model in enumerate(chain):
            if index < len(chain) - 1:
                # Skip models tracked state already knows are cooled or
                # drained: fall through now instead of sleeping per model.
                est_hint = self._estimated_tokens(
                    {"messages": messages, "max_tokens": max_tokens or 1800})
                unavailable = self._model_unavailable(model, est_hint)
                if unavailable is not None:
                    retry_after, kind = unavailable
                    _skip_exc = GroqError(
                        "rate_limited",
                        f"Groq is rate limited. Please retry in about {retry_after} seconds.",
                        429, retry_after=retry_after, rate_limit_kind=kind)
                    _skip_exc._synthesized = True
                    last_exc = _pick_error(last_exc, _skip_exc)
                    continue
            try:
                # The real completion validates availability/JSON support.
                # Capability probes belong only to explicit diagnostics.
                return self._completion_with_model(
                    model, messages, json_mode=json_mode, max_tokens=max_tokens,
                    retry_rejection=index == len(chain) - 1,
                    # Only the last model in the chain may sleep-retry a
                    # 429 in-request; earlier models fail fast so the
                    # next model/provider serves immediately (this was
                    # up to ~90s of dead waiting per model on tutor/DNA).
                    sleep_on_429=index == len(chain) - 1 and self._sleep_on_429_last)
            except GroqError as exc:
                if exc.code == "request_budget_exhausted" and last_exc is not None:
                    raise last_exc
                # Quota exhaustion and structured-output rejection (JSON-mode
                # validation or unsupported model) fall through to the next
                # quality-compatible model; genuine errors still surface.
                if exc.code in ("rate_limited", "quota_deferred", "provider_rejected", "unsupported_model", "context_too_large") and index < len(chain) - 1:
                    last_exc = _pick_error(last_exc, exc)
                    continue
                if last_exc is not None and exc.code in _CHAIN_FALLBACK_CODES:
                    raise _pick_error(last_exc, exc)
                raise
        raise last_exc

    @bounded_completion
    def chat(self, system, user, *, context=None, structured=True, max_tokens=None):
        messages = [{"role": "system", "content": system}]
        for entry in context or []:
            if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                    or not isinstance(entry.get("content"), str)):
                raise ValueError("Invalid conversation context")
            messages.append({"role": entry["role"], "content": entry["content"]})
        messages.append({"role": "user", "content": user})
        content = self._completion(messages, json_mode=structured, max_tokens=max_tokens or 1800)
        if not structured:
            return content
        return parse_json_object(content)

    def chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        with completion_budget():
            yield from self._chat_stream(
                system, user, context=context, structured=structured, max_tokens=max_tokens,
            )

    def _chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        """Yield completion text deltas as they arrive (SSE streaming).

        Same quota gating, cooldowns, and error mapping as _request/chat.
        If the primary model is quota-exhausted before any text is emitted,
        the next fallback model is tried transparently; once text has been
        emitted, failures propagate (a restarted stream would duplicate).
        """
        messages = [{"role": "system", "content": system}]
        for entry in context or []:
            if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                    or not isinstance(entry.get("content"), str)):
                raise ValueError("Invalid conversation context")
            messages.append({"role": entry["role"], "content": entry["content"]})
        messages.append({"role": "user", "content": user})
        chain = self._ordered_chain()
        last_exc = None
        for index, model in enumerate(chain):
            if index < len(chain) - 1:
                est_hint = self._estimated_tokens(
                    {"messages": messages, "max_tokens": max_tokens or 1800})
                unavailable = self._model_unavailable(model, est_hint)
                if unavailable is not None:
                    retry_after, kind = unavailable
                    _skip_exc = GroqError(
                        "rate_limited",
                        f"Groq is rate limited. Please retry in about {retry_after} seconds.",
                        429, retry_after=retry_after, rate_limit_kind=kind)
                    _skip_exc._synthesized = True
                    last_exc = _pick_error(last_exc, _skip_exc)
                    continue
            yielded = False
            waited_for_quota = False
            while True:
                try:
                    self._configured()
                    for piece in self._stream_with_model(model, messages, structured=structured, max_tokens=max_tokens):
                        yielded = True
                        yield piece
                    return
                except GroqError as exc:
                    if exc.code == "request_budget_exhausted" and last_exc is not None:
                        raise last_exc
                    if not yielded and exc.code in ("rate_limited", "quota_deferred", "provider_rejected", "unsupported_model", "context_too_large"):
                        if index < len(chain) - 1:
                            last_exc = _pick_error(last_exc, exc)
                            break
                        # Last model: queue briefly and retry it once when
                        # the provider's own wait is short, rather than
                        # surfacing a recoverable delay as an error.
                        if (exc.code in ("rate_limited", "quota_deferred")
                                and exc.retry_after and exc.retry_after <= 90
                                and not waited_for_quota):
                            waited_for_quota = True
                            self.sleep(float(exc.retry_after))
                            continue
                    if not yielded and last_exc is not None:
                        raise _pick_error(last_exc, exc)
                    raise
        raise last_exc

    def _stream_with_model(self, model, messages, *, structured=True, max_tokens=None):
        messages, effective_budget = self._compact_messages_for_model(model, messages, max_tokens or 1800)
        payload = {"model": model, "messages": messages, "temperature": 0.2,
                   "max_tokens": effective_budget, "stream": True}
        if structured:
            payload["response_format"] = {"type": "json_object"}
        est = self._estimated_tokens(payload)
        _check_request_budget()
        state = self._state(model)
        remaining = self._cooldown_block(model, est)
        if remaining > 0 and not (self._sleep_on_429_last and self._wait_for_cooldown(model, est)):
            remaining = self._cooldown_block(model, est) or remaining
            raise GroqError(
                "rate_limited", f"Groq is rate limited. Please retry in about {remaining} seconds.",
                429, retry_after=remaining, rate_limit_kind=state.get("last_kind"),
            )
        try:
            get_scheduler().before_request(
                self.feature, est_tokens=est, priority=self.priority, model=self._scheduler_scope(model),
            )
        except DeferredRequest as deferred:
            raise GroqError(
                "quota_deferred",
                f"Waiting for Groq quota (scheduler reserve); retry in about {deferred.retry_after} seconds.",
                429, retry_after=deferred.retry_after, rate_limit_kind=deferred.kind,
            ) from None
        slot = _slot_for(self.feature)
        slot.acquire()
        try:
            try:
                _check_request_budget(spend=True)
                response = self.session.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                    json=payload, timeout=(5, 120), stream=True,
                )
            except requests.Timeout:
                raise GroqError("timeout", "The AI provider timed out. Please try again.", 504) from None
            except requests.RequestException:
                raise GroqError("network_error", "The AI provider could not be reached. Please try again.", 503) from None
            get_scheduler().record_headers(getattr(response, "headers", {}), model=self._scheduler_scope(model))
            if response.status_code == 429:
                raise self._rate_error(self._retry_after(response) or 10, self._rate_limit_kind(response), model=model, est=est)
            if not response.ok:
                if response.status_code in (400, 413):
                    provider_text = self._provider_message(response).casefold()
                    if any(term in provider_text for term in (
                            "context_length", "context length", "context window",
                            "maximum context", "too many tokens", "max_tokens")):
                        raise GroqError(
                            "context_too_large",
                            "This request is too large for the selected AI model. Please try a shorter course or question.",
                            400,
                        )
                codes = {
                    400: ("provider_rejected", "The AI provider rejected this request.", 502),
                    401: ("invalid_api_key", "Groq authentication failed. Contact the administrator.", 503),
                    402: ("quota_exceeded", "Groq quota is unavailable. Contact the administrator.", 503),
                    403: ("provider_restricted", "Groq access is restricted. Contact the administrator.", 503),
                    404: ("unsupported_model", "The configured Groq model is unavailable.", 503),
                }
                code, message, status = codes.get(
                    response.status_code, ("provider_error", "The AI provider is unavailable. Please try again.", 503))
                raise GroqError(code, message, status)
            finish_reason = None
            for line in response.iter_lines():
                if not line:
                    continue
                text = line.decode("utf-8", "ignore") if isinstance(line, bytes) else str(line)
                if not text.startswith("data:"):
                    continue
                data = text[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                    choice = chunk["choices"][0]
                    finish_reason = choice.get("finish_reason") or finish_reason
                    piece = choice["delta"].get("content") or ""
                except (ValueError, KeyError, IndexError, TypeError):
                    continue
                if piece:
                    yield piece
            if finish_reason == "length":
                raise GroqError(
                    "response_truncated",
                    "The AI response was too long for the configured Groq model. Try a shorter course or question.")
        finally:
            slot.release()


@lru_cache(maxsize=None)
def _service_for(feature, priority):
    # Imported lazily: providers.py builds on GroqService from this module.
    # With only Groq configured (no Gemini/OpenRouter keys) build_service
    # returns the plain feature GroqService, preserving prior behavior.
    from .providers import build_service

    return build_service(feature, priority)


def get_service(feature=None, priority=None):
    """One cached service per feature (and priority class): the intelligent
    multi-provider router for that feature (Groq/Gemini/OpenRouter per the
    routing table), or the feature's GroqService when only Groq is
    configured. Independent keys, rate-limit cooldowns, model verification,
    and concurrency slots per provider. Restart after changing .env."""
    return _service_for(feature, priority)
