"""Centralized, quota-aware scheduling across all AI features.

Every feature keeps its own Groq API key, but Groq enforces organization-wide
token/request buckets shared across keys. This scheduler tracks those shared
buckets from the provider's ``x-ratelimit-*`` response headers and:

- prioritizes interactive features (Tutor, Teach Back, explanations, ...)
  over heavy background work (PDF analysis sections, large quiz jobs);
- reserves a token buffer for interactive features: background requests are
  deferred while remaining tokens are below ``reserve + estimated cost``;
- pauses background work until the provider's stated reset time, then the
  workers' existing retry/resume machinery continues automatically;
- prevents starvation: a background feature deferred longer than the
  configured maximum wait may proceed without the reserve.

The scheduler never bypasses provider limits: it only delays work until the
provider's own bucket has refilled, and surfaces accurate retry times.
"""

import math
import re
import threading
import time

from django.conf import settings

# feature -> priority class: 0 interactive (never deferred for reserve), 1 background.
FEATURE_PRIORITY = {
    "tutor": 0,
    "teach_back": 0,
    "explanation": 0,
    "mistake_diagnosis": 0,
    "follow_ups": 0,
    "corrective_practice": 0,
    "analysis": 1,
    "quiz": 1,
    "knowledge_dna": 1,
    "exam_rescue": 1,
    "study_plan": 1,
    "recommendations": 1,
    "weaknesses": 1,
    "offline_study_pack": 1,
}

_UNIT_SECONDS = {"ms": .001, "s": 1, "m": 60, "h": 3600, "d": 86400}


def parse_duration(value):
    """Parse Groq duration strings like '24m46s', '142ms', '2h13m55.2s' to seconds."""
    if value is None:
        return None
    text = str(value).strip()
    try:
        delay = float(text)
        return min(max(math.ceil(delay), 0), 86400) if math.isfinite(delay) else None
    except ValueError:
        pass
    units = re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h|d)", text, re.IGNORECASE)
    if not units:
        return None
    total = sum(float(n) * _UNIT_SECONDS[u.lower()] for n, u in units)
    return min(max(math.ceil(total), 1), 86400)


def _raw_seconds(value):
    """Float-seconds parse for scheduling deadlines (sub-second precision)."""
    if value is None:
        return None
    text = str(value).strip()
    try:
        return float(text)
    except ValueError:
        pass
    units = re.findall(r"(\d+(?:\.\d+)?)\s*(ms|s|m|h|d)", text, re.IGNORECASE)
    if not units:
        return None
    return sum(float(n) * _UNIT_SECONDS[u.lower()] for n, u in units)


class DeferredRequest(Exception):
    """Raised when a background request must wait for provider quota."""

    def __init__(self, retry_after, kind=None):
        super().__init__(f"Deferred for quota: retry in about {retry_after} seconds.")
        self.retry_after = retry_after
        self.kind = kind


class QuotaScheduler:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.remaining_tokens = None
            self.remaining_requests = None
            self.limit_tokens = None
            self.limit_requests = None
            self.reset_tokens_at = None  # monotonic deadline
            self.reset_requests_at = None
            self._wait_since = {}

    # -- provider feedback -------------------------------------------------
    def record_headers(self, headers):
        if not headers:
            return
        h = {str(k).lower(): v for k, v in dict(headers).items()}
        now = time.monotonic()
        with self._lock:
            for name, attr in (("x-ratelimit-remaining-tokens", "remaining_tokens"),
                               ("x-ratelimit-limit-tokens", "limit_tokens"),
                               ("x-ratelimit-remaining-requests", "remaining_requests"),
                               ("x-ratelimit-limit-requests", "limit_requests")):
                if name in h:
                    try:
                        setattr(self, attr, int(float(h[name])))
                    except (TypeError, ValueError):
                        pass
            delay = _raw_seconds(h.get("x-ratelimit-reset-tokens"))
            if delay:
                self.reset_tokens_at = now + delay
            delay = _raw_seconds(h.get("x-ratelimit-reset-requests"))
            if delay:
                self.reset_requests_at = now + delay

    def snapshot(self):
        with self._lock:
            return {
                "remaining_tokens": self.remaining_tokens,
                "remaining_requests": self.remaining_requests,
                "limit_tokens": self.limit_tokens,
                "limit_requests": self.limit_requests,
            }

    # -- internal helpers ----------------------------------------------------
    def _refresh_locked(self, now):
        if self.reset_tokens_at is not None and now >= self.reset_tokens_at:
            if self.limit_tokens is not None:
                self.remaining_tokens = self.limit_tokens
            self.reset_tokens_at = None
            self._wait_since.clear()
        if self.reset_requests_at is not None and now >= self.reset_requests_at:
            if self.limit_requests is not None:
                self.remaining_requests = self.limit_requests
            self.reset_requests_at = None

    def _spend_locked(self, est_tokens):
        if self.remaining_tokens is not None and est_tokens:
            self.remaining_tokens = max(0, self.remaining_tokens - int(est_tokens))
        if self.remaining_requests is not None:
            self.remaining_requests = max(0, self.remaining_requests - 1)

    # -- gating ---------------------------------------------------------------
    def before_request(self, feature, est_tokens=0, priority=None, wait_budget=None):
        """Block/allow a provider request under the shared quota policy.

        Interactive features proceed immediately (and spend from the shared
        estimate). Background features defer while tokens are below the
        interactive reserve + their estimated cost, waiting up to
        ``wait_budget`` seconds for a refill; after that they raise
        DeferredRequest with the provider-accurate retry time so workers can
        pause and resume automatically. A background feature deferred longer
        than AI_BACKGROUND_MAX_WAIT_SECONDS may proceed to avoid starvation.
        """
        if priority is None:
            priority = FEATURE_PRIORITY.get(feature, 1)
        if wait_budget is None:
            wait_budget = float(getattr(settings, "AI_SCHEDULER_WAIT_SECONDS", 30) or 0)
        reserve = int(getattr(settings, "AI_INTERACTIVE_TOKEN_RESERVE", 2500) or 0)
        max_wait = float(getattr(settings, "AI_BACKGROUND_MAX_WAIT_SECONDS", 600) or 0)
        deadline = time.monotonic() + max(0.0, wait_budget)
        while True:
            now = time.monotonic()
            with self._lock:
                self._refresh_locked(now)
                if self.remaining_tokens is None or priority == 0:
                    self._spend_locked(est_tokens)
                    self._wait_since.pop(feature, None)
                    return
                starved = (
                    feature in self._wait_since
                    and max_wait > 0
                    and now - self._wait_since[feature] > max_wait
                )
                if starved or self.remaining_tokens >= reserve + int(est_tokens or 0):
                    self._wait_since.pop(feature, None)
                    self._spend_locked(est_tokens)
                    return
                self._wait_since.setdefault(feature, now)
                if self.reset_tokens_at is not None:
                    retry_after = max(1, math.ceil(self.reset_tokens_at - now))
                else:
                    retry_after = 60
                kind = "tokens"
            if time.monotonic() >= deadline:
                raise DeferredRequest(retry_after, kind)
            time.sleep(min(2.0, max(0.05, deadline - time.monotonic())))


_scheduler = None
_scheduler_lock = threading.Lock()


def get_scheduler():
    global _scheduler
    if _scheduler is None:
        with _scheduler_lock:
            if _scheduler is None:
                _scheduler = QuotaScheduler()
    return _scheduler
