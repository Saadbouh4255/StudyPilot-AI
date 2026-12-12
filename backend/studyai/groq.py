"""Backend-only Groq transport. No credentials or raw provider errors leave this module."""

import json
import math
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from threading import Lock

import requests
from django.conf import settings


class GroqError(Exception):
    def __init__(self, code, message, status=502, retry_after=None):
        super().__init__(message)
        self.code, self.status = code, status
        self.retry_after = retry_after


class GroqService:
    def __init__(self, key=None, model=None, base_url=None, session=None, sleep=time.sleep):
        self.key = (settings.GROQ_API_KEY if key is None else key).strip()
        self.model = (settings.GROQ_MODEL if model is None else model).strip()
        self.base_url = (base_url or settings.GROQ_BASE_URL).rstrip("/")
        self.session = session or requests
        self.sleep = sleep
        self._verified_until = 0
        self._json_verified_until = 0
        self._max_completion_tokens = 8192
        self._rate_limited_until = 0
        self._lock = Lock()

    @property
    def demo_mode(self):
        return not bool(self.key)

    def _configured(self):
        if not self.key:
            raise GroqError("missing_api_key", "AI is unavailable: configure Groq credentials on the server.", 503)
        if not self.model:
            raise GroqError("missing_model", "AI is unavailable: configure a Groq model on the server.", 503)

    def _retry_after(self, response):
        header = response.headers.get("Retry-After", "")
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
        # Groq can return a cooldown only in its 429 error message. Extract
        # the duration without exposing the rest of the provider response.
        try:
            data = response.json()
            message = data.get("error", {}).get("message", "")
            match = re.search(
                r"(?:try again in|retry after)\s+((?:\d+(?:\.\d+)?\s*(?:ms|[smhd])\s*)+)",
                message, re.IGNORECASE,
            )
            if match:
                units = re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h|d)", match.group(1), re.IGNORECASE)
                delay = sum(float(number) * {"ms": .001, "s": 1, "m": 60, "h": 3600, "d": 86400}[unit.lower()]
                            for number, unit in units)
                return min(max(math.ceil(delay), 1), 86400)
        except (ValueError, TypeError, AttributeError, OverflowError):
            pass
        return None

    def _rate_error(self, delay):
        self._rate_limited_until = max(self._rate_limited_until, time.monotonic() + delay)
        return GroqError(
            "rate_limited",
            f"Groq is rate limited. Please retry in about {delay} seconds.",
            429, retry_after=delay,
        )

    def _request(self, method, path, *, payload=None):
        self._configured()
        remaining = math.ceil(self._rate_limited_until - time.monotonic())
        if remaining > 0:
            raise GroqError(
                "rate_limited", f"Groq is rate limited. Please retry in about {remaining} seconds.",
                429, retry_after=remaining,
            )
        for attempt in range(3):
            try:
                response = self.session.request(
                    method, f"{self.base_url}/{path}",
                    headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                    json=payload, timeout=(5, 30),
                )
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
                if wait is not None and wait > 20:
                    raise self._rate_error(wait)
                if attempt < 2:
                    self.sleep(wait if wait is not None else min(8, 0.5 * 2**attempt + random.uniform(0, 0.2)))
                    continue
                raise self._rate_error(wait or 10)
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

    def chat(self, system, user, *, context=None, structured=True):
        self.verify_model(structured=structured)
        messages = [{"role": "system", "content": system}]
        for entry in context or []:
            if (not isinstance(entry, dict) or entry.get("role") not in ("user", "assistant")
                    or not isinstance(entry.get("content"), str)):
                raise ValueError("Invalid conversation context")
            messages.append({"role": entry["role"], "content": entry["content"]})
        messages.append({"role": "user", "content": user})
        content = self._completion(messages, json_mode=structured)
        if not structured:
            return content
        try:
            result = json.loads(content)
        except (TypeError, ValueError):
            raise GroqError("invalid_json", "The AI provider returned invalid JSON.") from None
        if not isinstance(result, dict):
            raise GroqError("invalid_json", "The AI provider returned invalid JSON.")
        return result


@lru_cache(maxsize=1)
def get_service():
    """Reuse model/capability checks per backend process; restart after changing .env."""
    return GroqService()
