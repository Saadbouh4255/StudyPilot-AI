"""Backend-only Groq transport. No credentials or raw provider errors leave this module."""

import json
import math
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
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

_feature_slots = {}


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


class GroqService:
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
        self._max_completion_tokens = 8192
        self._rate_limited_until = 0
        self._last_rate_limit_kind = None
        self._lock = Lock()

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
        if not self.model:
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

    def _rate_error(self, delay, kind=None):
        self._rate_limited_until = max(self._rate_limited_until, time.monotonic() + delay)
        self._last_rate_limit_kind = kind
        return GroqError(
            "rate_limited",
            f"Groq is rate limited. Please retry in about {delay} seconds.",
            429, retry_after=delay, rate_limit_kind=kind,
        )

    def _estimated_tokens(self, payload):
        if not payload or not isinstance(payload, dict):
            return 50
        total = int(payload.get("max_tokens") or 0)
        for message in payload.get("messages") or []:
            if isinstance(message, dict):
                total += int(len(str(message.get("content") or "")) / 3.5)
        return max(50, total)

    def _request(self, method, path, *, payload=None):
        self._configured()
        # Central quota scheduling: interactive features draw on the reserve,
        # background features defer while shared tokens are below reserve+cost.
        try:
            get_scheduler().before_request(
                self.feature, est_tokens=self._estimated_tokens(payload), priority=self.priority, model=self.model,
            )
        except DeferredRequest as deferred:
            # Internal scheduler deferral (reserve protection) — distinct code
            # from a provider 429 so logs/UI can tell the two apart. Workers
            # treat it exactly like a provider rate-limit pause.
            raise GroqError(
                "quota_deferred",
                f"Waiting for Groq quota (scheduler reserve); retry in about {deferred.retry_after} seconds.",
                429, retry_after=deferred.retry_after, rate_limit_kind=deferred.kind,
            ) from None
        remaining = math.ceil(self._rate_limited_until - time.monotonic())
        if remaining > 0:
            raise GroqError(
                "rate_limited", f"Groq is rate limited. Please retry in about {remaining} seconds.",
                429, retry_after=remaining, rate_limit_kind=getattr(self, "_last_rate_limit_kind", None),
            )
        slot = _slot_for(self.feature)
        for attempt in range(3):
            try:
                slot.acquire()
                try:
                    response = self.session.request(
                        method, f"{self.base_url}/{path}",
                        headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                        json=payload, timeout=(5, 30),
                    )
                finally:
                    slot.release()
                get_scheduler().record_headers(response.headers, model=self.model)
            except requests.Timeout:
                if attempt < 2:
                    self.sleep(min(8, 0.5 * 2**attempt))
                    continue
                raise GroqError("timeout", "The AI provider timed out. Please try again.", 504) from None
            except requests.RequestException:
                if attempt < 2:
                    self.sleep(min(8, 0.5 * 2**attempt))
                    continue
                raise GroqError("network_error", "The AI provider could not be reached. Please try again.", 503) from None
            if response.status_code == 429:
                wait = self._retry_after(response)
                kind = self._rate_limit_kind(response)
                if wait is not None and wait > 20:
                    raise self._rate_error(wait, kind)
                if attempt < 2:
                    self.sleep(wait if wait is not None else min(8, 0.5 * 2**attempt + random.uniform(0, 0.2)))
                    continue
                raise self._rate_error(wait or 10, kind)
            if response.status_code in (500, 502, 503, 504) and attempt < 2:
                self.sleep(min(8, 0.5 * 2**attempt + random.uniform(0, 0.2)))
                continue
            if not response.ok:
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

    def verify_model(self, *, structured=False):
        """Check catalog availability and probe JSON mode before structured work (cached for an hour)."""
        self._configured()
        with self._lock:
            if self._verified_until <= time.monotonic():
                data = self._request("GET", "models")
                if not isinstance(data, dict) or not isinstance(data.get("data"), list):
                    raise GroqError("invalid_response", "Groq returned an invalid model list.")
                model = next((m for m in data["data"] if isinstance(m, dict) and m.get("id") == self.model), None)
                if model is None or model.get("active") is False:
                    raise GroqError("unsupported_model", "The configured Groq model is unavailable.", 503)
                try:
                    limit = int(model.get("max_completion_tokens", 8192))
                    self._max_completion_tokens = limit if limit > 0 else 8192
                except (ValueError, TypeError):
                    self._max_completion_tokens = 8192
                self._verified_until = time.monotonic() + 3600
            if structured and self._json_verified_until <= time.monotonic():
                try:
                    result = self._completion(
                        [{"role": "system", "content": "Return a JSON object."},
                         {"role": "user", "content": 'Return {"ready":true}.'}],
                        json_mode=True, max_tokens=40,
                    )
                    if json.loads(result) != {"ready": True}:
                        raise ValueError()
                except GroqError as exc:
                    if exc.code == "provider_rejected":
                        raise GroqError("unsupported_model", "The configured Groq model does not support JSON mode.", 503) from None
                    raise
                except (ValueError, TypeError):
                    raise GroqError("invalid_response", "The Groq model did not return valid JSON.") from None
                self._json_verified_until = time.monotonic() + 3600

    def _completion(self, messages, *, json_mode=False, max_tokens=1800):
        budget = min(max_tokens, self._max_completion_tokens)
        for attempt in range(3):
            payload = {"model": self.model, "messages": messages, "temperature": 0.2, "max_tokens": budget}
            if json_mode:
                payload["response_format"] = {"type": "json_object"}
            data = self._request("POST", "chat/completions", payload=payload)
            try:
                choice = data["choices"][0]
                reason = choice["finish_reason"]
                content = choice["message"]["content"]
            except (KeyError, IndexError, TypeError):
                raise GroqError("invalid_response", "Groq returned a malformed answer. Please try again.") from None
            if reason == "length":
                if attempt < 2 and budget < self._max_completion_tokens:
                    budget = min(self._max_completion_tokens, budget * 2)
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
                if attempt < 1 and budget < self._max_completion_tokens:
                    budget = min(self._max_completion_tokens, budget * 2)
                    continue
                raise GroqError("empty_response", "Groq returned an empty answer. Please try again.")
            return content
        raise GroqError("response_truncated", "The AI response was too long. Try a shorter course or question.")

    def chat(self, system, user, *, context=None, structured=True, max_tokens=None):
        self.verify_model(structured=structured)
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
        try:
            result = json.loads(content)
        except (TypeError, ValueError):
            raise GroqError("invalid_json", "The AI provider returned invalid JSON.") from None
        if not isinstance(result, dict):
            raise GroqError("invalid_json", "The AI provider returned invalid JSON.")
        return result

    def chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        """Yield completion text deltas as they arrive (SSE streaming).

        Same quota gating, cooldowns, and error mapping as _request/chat;
        the caller reassembles the full text. Raises GroqError on failure
        (including mid-stream truncation, after any yielded pieces).
        """
        self.verify_model(structured=structured)
        messages = [{"role": "system", "content": system}]
        for entry in context or []:
            if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                    or not isinstance(entry.get("content"), str)):
                raise ValueError("Invalid conversation context")
            messages.append({"role": entry["role"], "content": entry["content"]})
        messages.append({"role": "user", "content": user})
        payload = {"model": self.model, "messages": messages, "temperature": 0.2,
                   "max_tokens": min(max_tokens or 1800, self._max_completion_tokens), "stream": True}
        if structured:
            payload["response_format"] = {"type": "json_object"}
        try:
            get_scheduler().before_request(
                self.feature, est_tokens=self._estimated_tokens(payload), priority=self.priority, model=self.model,
            )
        except DeferredRequest as deferred:
            raise GroqError(
                "quota_deferred",
                f"Waiting for Groq quota (scheduler reserve); retry in about {deferred.retry_after} seconds.",
                429, retry_after=deferred.retry_after, rate_limit_kind=deferred.kind,
            ) from None
        remaining = math.ceil(self._rate_limited_until - time.monotonic())
        if remaining > 0:
            raise GroqError(
                "rate_limited", f"Groq is rate limited. Please retry in about {remaining} seconds.",
                429, retry_after=remaining, rate_limit_kind=getattr(self, "_last_rate_limit_kind", None),
            )
        slot = _slot_for(self.feature)
        slot.acquire()
        try:
            try:
                response = self.session.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                    json=payload, timeout=(5, 120), stream=True,
                )
            except requests.Timeout:
                raise GroqError("timeout", "The AI provider timed out. Please try again.", 504) from None
            except requests.RequestException:
                raise GroqError("network_error", "The AI provider could not be reached. Please try again.", 503) from None
            get_scheduler().record_headers(getattr(response, "headers", {}), model=self.model)
            if response.status_code == 429:
                raise self._rate_error(self._retry_after(response) or 10, self._rate_limit_kind(response))
            if not response.ok:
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
    return GroqService(feature=feature, priority=priority)


def get_service(feature=None, priority=None):
    """One cached service per feature (and priority class): independent keys,
    rate-limit cooldowns, model verification, and concurrency slots.
    Restart after changing .env."""
    return _service_for(feature, priority)
