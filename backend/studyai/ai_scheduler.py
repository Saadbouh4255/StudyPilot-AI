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

State is persisted in the ``AiQuotaState`` database table, scoped by model
(Groq limits are per organization and per model), so the web process,
background workers, and restarts all share one consistent view. Reservations
are single conditional UPDATEs in the database, so concurrent processes
cannot overspend the tracked budget. If the database is unavailable (unit
tests without DB access), scheduling falls back to in-process memory.

The scheduler never bypasses provider limits: it only delays work until the
provider's own bucket has refilled, and surfaces accurate retry times.
"""

import math
import re
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.db.models import Case, F, IntegerField, Value, When
from django.utils import timezone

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


class _DBUnavailable(Exception):
    pass


def _scope(model):
    return str(model or "default")[:128]


class QuotaScheduler:
    def __init__(self):
        self._lock = threading.Lock()
        self._mem = {}  # scope -> state dict (fallback when DB unavailable)
        self._cooldowns = {}

    def record_cooldown(self, model, delay, kind=None):
        """Share explicit provider backoff across feature keys and processes."""
        scope = _scope(model)
        until = timezone.now() + timedelta(seconds=delay)
        try:
            from django.db.models import Q
            from studyai.models import AiQuotaState

            self._row(scope)

            def save():
                AiQuotaState.objects.filter(scope=scope).filter(
                    Q(provider_retry_at__isnull=True) | Q(provider_retry_at__lt=until),
                ).update(provider_retry_at=until, provider_limit_kind=kind or "")

            self._db(save)
        except _DBUnavailable:
            with self._lock:
                previous = self._cooldowns.get(scope, (0, None))
                self._cooldowns[scope] = max(
                    previous, (time.monotonic() + delay, kind), key=lambda item: item[0],
                )

    def provider_cooldown(self, model):
        scope = _scope(model)
        try:
            row = self._row(scope)
            delay = math.ceil((row.provider_retry_at - timezone.now()).total_seconds()) if row.provider_retry_at else 0
            return max(0, delay), row.provider_limit_kind or None
        except _DBUnavailable:
            with self._lock:
                until, kind = self._cooldowns.get(scope, (0, None))
                return max(0, math.ceil(until - time.monotonic())), kind

    # -- low-level DB helpers (with locked-database retries) ------------------
    def _db(self, fn):
        from django.db import OperationalError

        last = None
        for attempt in range(4):
            try:
                return fn()
            except OperationalError as exc:
                last = exc
                if "locked" not in str(exc).lower():
                    raise _DBUnavailable(str(exc)) from exc
                time.sleep(0.25 * (attempt + 1))
            except Exception as exc:  # DB access forbidden in SimpleTestCase, etc.
                raise _DBUnavailable(str(exc)) from exc
        raise _DBUnavailable(str(last))

    def _row(self, scope):
        from studyai.models import AiQuotaState

        def _get():
            row, _ = AiQuotaState.objects.get_or_create(scope=scope)
            return row

        return self._db(_get)

    def _refill_db(self, scope):
        from studyai.models import AiQuotaState

        now = timezone.now()
        row = self._row(scope)
        updates = {}
        if row.reset_tokens_at and row.reset_tokens_at <= now and row.limit_tokens is not None:
            updates["remaining_tokens"] = row.limit_tokens
            updates["reset_tokens_at"] = None
            updates["deferred_since"] = None
        if row.reset_requests_at and row.reset_requests_at <= now and row.limit_requests is not None:
            updates["remaining_requests"] = row.limit_requests
            updates["reset_requests_at"] = None
        # Stale-snapshot expiry: if the provider gave no reset deadline and
        # nothing has been recorded for a while, the tracked remaining values
        # are fiction. Clear them to "unknown" so the next call is allowed
        # through and its response refreshes the snapshot — otherwise the
        # gate deadlocks against its own stale numbers forever.
        if not updates and row.reset_tokens_at is None and row.updated_at and (now - row.updated_at).total_seconds() > 120:
            updates["remaining_tokens"] = None
        if not updates and row.reset_requests_at is None and row.updated_at and (now - row.updated_at).total_seconds() > 120:
            updates["remaining_requests"] = None
        if updates:
            updates["updated_at"] = now

            def _apply():
                AiQuotaState.objects.filter(scope=scope).update(**updates)

            self._db(_apply)
        return now

    def _spend_db(self, scope, est, threshold=None):
        """Atomically spend ``est`` tokens.

        With ``threshold`` set, succeeds only if remaining >= threshold before
        spending (single conditional UPDATE). Without it, spends down to 0.
        Returns True if the spend happened.
        """
        from studyai.models import AiQuotaState

        est = int(est or 0)
        now = timezone.now()

        def _do():
            qs = AiQuotaState.objects.filter(scope=scope)
            if threshold is not None:
                qs = qs.filter(remaining_tokens__gte=threshold)
                updated = qs.update(
                    remaining_tokens=F("remaining_tokens") - est,
                    remaining_requests=F("remaining_requests") - 1,
                    updated_at=now,
                )
                return bool(updated)
            qs.filter(remaining_tokens__isnull=False).update(
                remaining_tokens=Case(
                    When(remaining_tokens__gte=est, then=F("remaining_tokens") - est),
                    default=Value(0), output_field=IntegerField(),
                ),
                remaining_requests=Case(
                    When(remaining_requests__isnull=True, then=None),
                    When(remaining_requests__gte=1, then=F("remaining_requests") - 1),
                    default=Value(0), output_field=IntegerField(),
                ),
                updated_at=now,
            )
            return True

        return self._db(_do)

    # -- provider feedback -----------------------------------------------------
    def record_headers(self, headers, model=None):
        if not headers:
            return
        scope = _scope(model)
        h = {str(k).lower(): v for k, v in dict(headers).items()}
        values = {}
        for name, attr in (("x-ratelimit-remaining-tokens", "remaining_tokens"),
                           ("x-ratelimit-limit-tokens", "limit_tokens"),
                           ("x-ratelimit-remaining-requests", "remaining_requests"),
                           ("x-ratelimit-limit-requests", "limit_requests")):
            if name in h:
                try:
                    values[attr] = int(float(h[name]))
                except (TypeError, ValueError):
                    pass
        delay = _raw_seconds(h.get("x-ratelimit-reset-tokens"))
        if delay:
            values["reset_tokens_at"] = timezone.now() + timedelta(seconds=delay)
        delay = _raw_seconds(h.get("x-ratelimit-reset-requests"))
        if delay:
            values["reset_requests_at"] = timezone.now() + timedelta(seconds=delay)
        try:
            from studyai.models import AiQuotaState

            def _save():
                AiQuotaState.objects.update_or_create(scope=scope, defaults={**values, "updated_at": timezone.now()})

            self._db(_save)
            self._mem.pop(scope, None)
        except _DBUnavailable:
            with self._lock:
                state = self._mem.setdefault(scope, {
                    "remaining_tokens": None, "remaining_requests": None,
                    "limit_tokens": None, "limit_requests": None,
                    "reset_tokens_at": None, "reset_requests_at": None, "_wait_since": {},
                })
                now = time.monotonic()
                for key in ("remaining_tokens", "limit_tokens", "remaining_requests", "limit_requests"):
                    if key in values:
                        state[key] = values[key]
                if "reset_tokens_at" in values:
                    state["reset_tokens_at"] = now + (values["reset_tokens_at"] - timezone.now()).total_seconds()
                if "reset_requests_at" in values:
                    state["reset_requests_at"] = now + (values["reset_requests_at"] - timezone.now()).total_seconds()

    def record_usage(self, model, prompt_tokens=0, completion_tokens=0):
        """Record ACTUAL provider usage (for providers without quota
        headers, e.g. Gemini): decrement tracked remaining by the real
        token count so later gating sees true consumption. Unknown
        remaining stays unknown (no-op beyond the timestamp)."""
        scope = _scope(model)
        actual = int(prompt_tokens or 0) + int(completion_tokens or 0)
        if actual <= 0:
            return
        try:
            from studyai.models import AiQuotaState

            def _apply():
                AiQuotaState.objects.filter(
                    scope=scope, remaining_tokens__isnull=False,
                ).update(
                    remaining_tokens=Case(
                        When(remaining_tokens__gte=actual,
                             then=F("remaining_tokens") - actual),
                        default=Value(0), output_field=IntegerField(),
                    ),
                    updated_at=timezone.now(),
                )

            self._db(_apply)
        except _DBUnavailable:
            with self._lock:
                state = self._mem.get(scope) or {}
                if state.get("remaining_tokens") is not None:
                    state["remaining_tokens"] = max(0, state["remaining_tokens"] - actual)

    def snapshot(self, model=None):
        scope = _scope(model)
        try:
            row = self._row(scope)
            return {
                "remaining_tokens": row.remaining_tokens,
                "remaining_requests": row.remaining_requests,
                "limit_tokens": row.limit_tokens,
                "limit_requests": row.limit_requests,
                "reset_tokens_at": row.reset_tokens_at,
                "provider_retry_at": row.provider_retry_at,
                "scope": scope,
            }
        except _DBUnavailable:
            with self._lock:
                state = self._mem.get(scope) or {}
                return {
                    "remaining_tokens": state.get("remaining_tokens"),
                    "remaining_requests": state.get("remaining_requests"),
                    "limit_tokens": state.get("limit_tokens"),
                    "limit_requests": state.get("limit_requests"),
                    "reset_tokens_at": state.get("reset_tokens_at"),
                    "provider_retry_at": None,
                    "scope": scope,
                }

    def reset(self, model=None):
        with self._lock:
            if model is None:
                self._mem.clear()
                self._cooldowns.clear()
            else:
                self._mem.pop(_scope(model), None)
                self._cooldowns.pop(_scope(model), None)
        try:
            from studyai.models import AiQuotaState

            def _clear():
                if model is None:
                    AiQuotaState.objects.all().delete()
                else:
                    AiQuotaState.objects.filter(scope=_scope(model)).delete()

            self._db(_clear)
        except _DBUnavailable:
            pass

    # -- in-memory fallback gating ---------------------------------------------
    def _before_request_memory(self, scope, feature, est_tokens, priority, reserve, max_wait, wait_budget):
        deadline = time.monotonic() + max(0.0, wait_budget)
        while True:
            now = time.monotonic()
            with self._lock:
                state = self._mem.setdefault(scope, {
                    "remaining_tokens": None, "remaining_requests": None,
                    "limit_tokens": None, "limit_requests": None,
                    "reset_tokens_at": None, "reset_requests_at": None, "_wait_since": {},
                })
                if state["reset_tokens_at"] is not None and now >= state["reset_tokens_at"]:
                    if state["limit_tokens"] is not None:
                        state["remaining_tokens"] = state["limit_tokens"]
                    state["reset_tokens_at"] = None
                    state["_wait_since"].clear()
                if state["reset_requests_at"] is not None and now >= state["reset_requests_at"]:
                    if state["limit_requests"] is not None:
                        state["remaining_requests"] = state["limit_requests"]
                    state["reset_requests_at"] = None
                if state["remaining_tokens"] is None or priority == 0:
                    if state["remaining_tokens"] is not None and est_tokens:
                        state["remaining_tokens"] = max(0, state["remaining_tokens"] - int(est_tokens))
                    if state["remaining_requests"] is not None:
                        state["remaining_requests"] = max(0, state["remaining_requests"] - 1)
                    state["_wait_since"].pop(feature, None)
                    return
                starved = (feature in state["_wait_since"] and max_wait > 0
                           and now - state["_wait_since"][feature] > max_wait)
                threshold = reserve + int(est_tokens or 0)
                if state.get("limit_tokens") is not None:
                    # Cap at 70% of the bucket (never below est): reserve+est
                    # on a small free-tier bucket (8000) otherwise defers
                    # every background batch until a near-full refill.
                    threshold = min(threshold, max(int(est_tokens or 0), int(int(state["limit_tokens"]) * 0.7)))
                if starved or state["remaining_tokens"] >= threshold:
                    state["remaining_tokens"] -= int(est_tokens or 0)
                    if state["remaining_requests"] is not None:
                        state["remaining_requests"] = max(0, state["remaining_requests"] - 1)
                    state["_wait_since"].pop(feature, None)
                    return
                state["_wait_since"].setdefault(feature, now)
                retry_after = max(1, math.ceil(state["reset_tokens_at"] - now)) if state["reset_tokens_at"] else 60
            if time.monotonic() >= deadline:
                raise DeferredRequest(retry_after, "tokens")
            time.sleep(min(2.0, max(0.05, deadline - time.monotonic())))

    # -- gating (DB-backed, memory fallback) ------------------------------------
    def before_request(self, feature, est_tokens=0, priority=None, wait_budget=None, model=None):
        """Block/allow a provider request under the shared quota policy.

        Interactive features proceed immediately. Background features defer
        while tracked tokens are below reserve + estimated cost, waiting up
        to ``wait_budget`` seconds for a refill (re-checking the shared DB
        state written by other processes); after that they raise
        DeferredRequest with the provider-accurate retry time so workers can
        pause and resume automatically. Starved background work proceeds.
        """
        if priority is None:
            priority = FEATURE_PRIORITY.get(feature, 1)
        if wait_budget is None:
            wait_budget = float(getattr(settings, "AI_SCHEDULER_WAIT_SECONDS", 90) or 0)
        reserve = int(getattr(settings, "AI_INTERACTIVE_TOKEN_RESERVE", 2500) or 0)
        max_wait = float(getattr(settings, "AI_BACKGROUND_MAX_WAIT_SECONDS", 600) or 0)
        est = int(est_tokens or 0)
        scope = _scope(model)
        deadline = time.monotonic() + max(0.0, wait_budget)
        try:
            while True:
                now = self._refill_db(scope)
                row = self._row(scope)
                if row.remaining_tokens is None or priority == 0:
                    self._spend_db(scope, est)
                    return
                starved = (
                    row.deferred_since is not None and max_wait > 0
                    and (now - row.deferred_since).total_seconds() > max_wait
                )
                if starved:
                    self._spend_db(scope, est)
                    self._clear_deferred(scope)
                    return
                # Degenerate threshold guard: when reserve+est exceeds the
                # whole bucket limit, no amount of waiting can satisfy it
                # (a full bucket still defers until the 600s starvation
                # guard — the DNA/quiz stall). Cap the threshold at the
                # bucket limit so a full bucket proceeds immediately.
                # Further cap at 70% of the bucket (never below est): on
                # free-tier 8000-token buckets, reserve(2500)+est(~3600)
                # = 76% of the bucket made every sequential background
                # chunk/batch wait for a near-full refill even when the
                # remaining budget was ample for the actual call.
                threshold = reserve + est
                if row.limit_tokens is not None:
                    threshold = min(threshold, max(est, int(int(row.limit_tokens) * 0.7)))
                if self._spend_db(scope, est, threshold=threshold):
                    self._clear_deferred(scope)
                    return
                # Stamp first deferral for the starvation guard (once).
                if row.deferred_since is None:
                    def _stamp():
                        from studyai.models import AiQuotaState

                        AiQuotaState.objects.filter(scope=scope, deferred_since__isnull=True).update(deferred_since=now)

                    self._db(_stamp)
                    row.refresh_from_db()
                if row.reset_tokens_at:
                    retry_after = max(1, math.ceil((row.reset_tokens_at - timezone.now()).total_seconds()))
                else:
                    retry_after = 60
                if time.monotonic() >= deadline:
                    raise DeferredRequest(retry_after, "tokens")
                time.sleep(min(2.0, max(0.05, deadline - time.monotonic())))
        except _DBUnavailable:
            self._before_request_memory(scope, feature, est, priority, reserve, max_wait, wait_budget)

    def _clear_deferred(self, scope):
        try:
            from studyai.models import AiQuotaState

            def _clear():
                AiQuotaState.objects.filter(scope=scope).update(deferred_since=None)

            self._db(_clear)
        except _DBUnavailable:
            pass


_scheduler = None
_scheduler_lock = threading.Lock()


def get_scheduler():
    global _scheduler
    if _scheduler is None:
        with _scheduler_lock:
            if _scheduler is None:
                _scheduler = QuotaScheduler()
    return _scheduler
