import threading
import time
from datetime import timedelta
from unittest.mock import Mock, patch

from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from studyai.ai_scheduler import DeferredRequest, FEATURE_PRIORITY, QuotaScheduler, get_scheduler
from studyai.groq import GroqService
from studyai.models import AiQuotaState

HEADERS_LOW = {
    "x-ratelimit-limit-tokens": "8000",
    "x-ratelimit-remaining-tokens": "3000",
    "x-ratelimit-reset-tokens": "45s",
}


class SchedulerTests(TestCase):
    def setUp(self):
        self.scheduler = get_scheduler()
        self.scheduler.reset()

    def test_priority_classes(self):
        self.assertEqual(FEATURE_PRIORITY["tutor"], 0)
        self.assertEqual(FEATURE_PRIORITY["teach_back"], 0)
        self.assertEqual(FEATURE_PRIORITY["analysis"], 1)
        self.assertEqual(FEATURE_PRIORITY["quiz"], 1)

    def test_unknown_remaining_allows_background(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=30), \
                patch("studyai.ai_scheduler.time.sleep", side_effect=AssertionError("Worker must defer immediately")):
            self.scheduler.before_request("quiz", est_tokens=4000)

    def test_background_deferred_below_reserve_interactive_proceeds(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0,
                               AI_BACKGROUND_MAX_WAIT_SECONDS=600):
            self.scheduler.record_headers(HEADERS_LOW)
            with self.assertRaises(DeferredRequest) as ctx:
                self.scheduler.before_request("quiz", est_tokens=1000)
            self.assertEqual(ctx.exception.kind, "tokens")
            self.assertGreaterEqual(ctx.exception.retry_after, 40)
            self.scheduler.before_request("tutor", est_tokens=500)
            self.assertEqual(self.scheduler.snapshot()["remaining_tokens"], 2500)

    def test_threshold_capped_at_bucket_limit(self):
        # Regression (Knowledge DNA stall): reserve(2500)+est(5600)=8100
        # exceeds the whole 8000-token bucket; waiting can never satisfy
        # it. With a full bucket the request must proceed immediately.
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "8000",
                "x-ratelimit-reset-tokens": "45s",
            })
            self.scheduler.before_request("knowledge_dna", est_tokens=5600)
            self.assertEqual(self.scheduler.snapshot()["remaining_tokens"], 2400)

    def test_background_threshold_capped_at_seventy_percent_of_bucket(self):
        # Regression (analysis/quiz latency): reserve(2500)+est(3600)=6100
        # on an 8000 bucket deferred sequential background chunks until a
        # near-full refill even with 5800 tokens remaining — enough for
        # the actual call. The threshold caps at 70% of the bucket.
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "5800",
                "x-ratelimit-reset-tokens": "45s",
            })
            self.scheduler.before_request("quiz", est_tokens=3600)
            self.assertEqual(self.scheduler.snapshot()["remaining_tokens"], 2200)

    def test_completion_skips_exhausted_primary_without_calling_it(self):
        # Regression (tutor 37s stall): a cooled/drained primary model was
        # slept through (up to 90s) before falling through. Tracked state
        # already knows it cannot serve the request, so the chain must
        # skip it instantly and use the fallback.
        self.scheduler.record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "10",
            "x-ratelimit-reset-tokens": "45s",
        }, model="qwen/qwen3.8-27b")
        service = GroqService(key="k", model="qwen/qwen3.8-27b", feature="tutor")
        with patch.object(service, "_ordered_chain",
                          return_value=["qwen/qwen3.8-27b", "openai/gpt-oss-20b"]), \
                patch.object(service, "_completion_with_model", return_value="ok") as mock_call:
            result = service._completion(
                [{"role": "user", "content": "x" * 400}], json_mode=False)
        self.assertEqual(result, "ok")
        mock_call.assert_called_once()
        self.assertEqual(mock_call.call_args.args[0], "openai/gpt-oss-20b")

    def test_completion_still_attempts_last_model_when_unavailable(self):
        self.scheduler.record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "10",
            "x-ratelimit-reset-tokens": "45s",
        }, model="qwen/qwen3.8-27b")
        service = GroqService(key="k", model="qwen/qwen3.8-27b", feature="tutor")
        with patch.object(service, "_ordered_chain", return_value=["qwen/qwen3.8-27b"]), \
                patch.object(service, "_completion_with_model", return_value="ok") as mock_call:
            result = service._completion(
                [{"role": "user", "content": "x" * 400}], json_mode=False)
        self.assertEqual(result, "ok")
        mock_call.assert_called_once()

    def test_background_proceeds_after_reset_refills(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "100",
                "x-ratelimit-reset-tokens": "1ms",
            })
            time.sleep(0.05)
            self.scheduler.before_request("quiz", est_tokens=1000)
            self.assertEqual(self.scheduler.snapshot()["remaining_tokens"], 7000)

    def test_stale_quota_snapshot_expires_instead_of_deadlocking(self):
        # A snapshot with no reset deadline that hasn't been refreshed must
        # not gate background work forever: the next call goes through and
        # its response refreshes the tracked state.
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.record_headers({"x-ratelimit-limit-tokens": "8000",
                                           "x-ratelimit-remaining-tokens": "100"})
            AiQuotaState.objects.filter(scope="default").update(
                updated_at=timezone.now() - timedelta(seconds=300))
            self.scheduler.before_request("quiz", est_tokens=4000)  # allowed despite stale 100

    def test_estimated_tokens_cap_output_component(self):
        service = GroqService(key="k", model="m")
        est = service._estimated_tokens({"max_tokens": 3072, "messages": [{"content": "x" * 3500}]})
        self.assertEqual(est, 2000 + 1408)

    def test_starvation_guard_lets_long_deferred_background_proceed(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0,
                               AI_BACKGROUND_MAX_WAIT_SECONDS=1):
            self.scheduler.record_headers(HEADERS_LOW)
            AiQuotaState.objects.filter(scope="default").update(
                deferred_since=timezone.now() - timedelta(seconds=30))
            self.scheduler.before_request("quiz", est_tokens=1000)

    def test_state_shared_across_scheduler_instances_and_persistent(self):
        # A second instance (simulating another process / a restart) sees the
        # same persisted state and spends from the same tracked budget.
        first = QuotaScheduler()
        second = QuotaScheduler()
        first.record_headers(HEADERS_LOW, model="shared-model")
        self.assertEqual(second.snapshot(model="shared-model")["remaining_tokens"], 3000)
        second.before_request("tutor", est_tokens=1000, model="shared-model")
        self.assertEqual(first.snapshot(model="shared-model")["remaining_tokens"], 2000)



class ConcurrentReservationTests(TransactionTestCase):
    def setUp(self):
        get_scheduler().reset()
        self.scheduler = get_scheduler()

    def test_concurrent_reservations_cannot_overspend(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=0, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "8000",
                "x-ratelimit-reset-tokens": "45s",
            }, model="race-model")
            outcomes = []

            def worker():
                scheduler = QuotaScheduler()
                try:
                    scheduler.before_request("quiz", est_tokens=1000, model="race-model")
                    outcomes.append("ok")
                except DeferredRequest:
                    outcomes.append("deferred")

            threads = [threading.Thread(target=worker) for _ in range(20)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(outcomes.count("ok"), 8)
            self.assertEqual(self.scheduler.snapshot(model="race-model")["remaining_tokens"], 0)


class SchedulerIntegrationTests(TestCase):
    def setUp(self):
        get_scheduler().reset()

    def test_background_service_deferred_by_scheduler_before_provider_call(self):
        get_scheduler().record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "2400",
            "x-ratelimit-reset-tokens": "30s",
        }, model="m")
        session = Mock()
        service = GroqService(key="k", model="m", feature="quiz", session=session, sleep=lambda _: None)
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            with self.assertRaises(Exception) as ctx:
                service.chat("sys", "user", structured=False)
        self.assertEqual(ctx.exception.code, "quota_deferred")
        self.assertEqual(ctx.exception.rate_limit_kind, "tokens")
        session.request.assert_not_called()

    def test_background_request_waits_for_token_refill_instead_of_failing(self):
        get_scheduler().record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "2400",
            "x-ratelimit-reset-tokens": "2s",
        }, model="m")
        ok = Mock(status_code=200, ok=True, headers={})
        ok.json.return_value = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
        session = Mock()
        session.request.return_value = ok
        service = GroqService(key="k", model="m", feature="quiz", session=session)
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=90):
            result = service.chat("sys", "user", structured=False)
        self.assertEqual(result, "ok")
        session.request.assert_called_once()

    def test_provider_cooldown_survives_scheduler_and_feature_service_recreation(self):
        scheduler = QuotaScheduler()
        scheduler.record_cooldown("shared-model", 600, "tokens")
        # A short later backoff must never shorten the original deadline.
        QuotaScheduler().record_cooldown("shared-model", 2, "requests")
        delay, kind = QuotaScheduler().provider_cooldown("shared-model")
        self.assertGreater(delay, 590)
        self.assertEqual(kind, "tokens")
        session = Mock()
        other = GroqService(key="other-feature-key", model="shared-model", feature="quiz", session=session)
        with self.assertRaises(Exception) as error:
            other.chat("sys", "small")
        self.assertEqual(error.exception.code, "rate_limited")
        session.request.assert_not_called()
        AiQuotaState.objects.filter(scope="shared-model").update(
            provider_retry_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(QuotaScheduler().provider_cooldown("shared-model")[0], 0)

    def test_interactive_service_not_deferred_by_reserve(self):
        get_scheduler().record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "2600",
            "x-ratelimit-reset-tokens": "30s",
        }, model="m")
        response = Mock()
        response.status_code = 200
        response.ok = True
        response.headers = {"x-ratelimit-remaining-tokens": "8000", "x-ratelimit-limit-tokens": "8000"}
        response.json.return_value = {"data": [{"id": "m", "active": True, "max_completion_tokens": 8192}]}
        session = Mock()
        session.request.return_value = response
        service = GroqService(key="k", model="m", feature="tutor", session=session, sleep=lambda _: None)
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            service.verify_model(structured=False)
        session.request.assert_called()


class FeatureModelTests(SimpleTestCase):
    def test_per_feature_model_resolution(self):
        with override_settings(
            GROQ_MODEL="shared-model",
            GROQ_FEATURE_MODELS={"tutor": "tutor-model", "quiz": ""},
        ):
            self.assertEqual(GroqService(key="k", feature="tutor").model, "tutor-model")
            self.assertEqual(GroqService(key="k", feature="quiz").model, "shared-model")
            self.assertEqual(GroqService(key="k", feature="tutor", model="explicit").model, "explicit")
            self.assertEqual(GroqService(key="k").model, "shared-model")
