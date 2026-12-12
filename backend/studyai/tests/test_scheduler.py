import time
from unittest.mock import Mock

from django.test import SimpleTestCase, override_settings

from studyai.ai_scheduler import DeferredRequest, FEATURE_PRIORITY, get_scheduler
from studyai.groq import GroqService


class SchedulerTests(SimpleTestCase):
    def setUp(self):
        self.scheduler = get_scheduler()
        self.scheduler.reset()

    def tearDown(self):
        self.scheduler.reset()

    def test_priority_classes(self):
        self.assertEqual(FEATURE_PRIORITY["tutor"], 0)
        self.assertEqual(FEATURE_PRIORITY["teach_back"], 0)
        self.assertEqual(FEATURE_PRIORITY["analysis"], 1)
        self.assertEqual(FEATURE_PRIORITY["quiz"], 1)

    def test_unknown_remaining_allows_background(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.before_request("quiz", est_tokens=4000)  # no headers seen yet

    def test_background_deferred_below_reserve_interactive_proceeds(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0,
                               AI_BACKGROUND_MAX_WAIT_SECONDS=600):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "3000",
                "x-ratelimit-reset-tokens": "45s",
            })
            # Background needs reserve(2500)+est(1000)=3500 > 3000 -> deferred with provider-accurate wait.
            with self.assertRaises(DeferredRequest) as ctx:
                self.scheduler.before_request("quiz", est_tokens=1000)
            self.assertEqual(ctx.exception.kind, "tokens")
            self.assertGreaterEqual(ctx.exception.retry_after, 40)
            # Interactive draws on the reserve immediately.
            self.scheduler.before_request("tutor", est_tokens=500)
            self.assertEqual(self.scheduler.remaining_tokens, 2500)

    def test_background_proceeds_after_reset_refills(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "100",
                "x-ratelimit-reset-tokens": "1ms",
            })
            time.sleep(0.05)
            self.scheduler.before_request("quiz", est_tokens=1000)
            self.assertLessEqual(self.scheduler.remaining_tokens, 8000)

    def test_starvation_guard_lets_long_deferred_background_proceed(self):
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0,
                               AI_BACKGROUND_MAX_WAIT_SECONDS=1):
            self.scheduler.record_headers({
                "x-ratelimit-limit-tokens": "8000",
                "x-ratelimit-remaining-tokens": "3000",
                "x-ratelimit-reset-tokens": "45s",
            })
            self.scheduler._wait_since["quiz"] = time.monotonic() - 10  # deferred long ago
            self.scheduler.before_request("quiz", est_tokens=1000)  # starved -> proceeds

    def test_record_headers_spend_and_snapshot(self):
        self.scheduler.record_headers({"x-ratelimit-remaining-tokens": "5000", "x-ratelimit-limit-tokens": "8000"})
        self.scheduler.before_request("tutor", est_tokens=700)
        snap = self.scheduler.snapshot()
        self.assertEqual(snap["remaining_tokens"], 4300)
        self.assertEqual(snap["limit_tokens"], 8000)


class SchedulerIntegrationTests(SimpleTestCase):
    def setUp(self):
        get_scheduler().reset()

    def tearDown(self):
        get_scheduler().reset()

    def test_background_service_deferred_by_scheduler_before_provider_call(self):
        get_scheduler().record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "2400",
            "x-ratelimit-reset-tokens": "30s",
        })
        session = Mock()
        service = GroqService(key="k", model="m", feature="quiz", session=session, sleep=lambda _: None)
        with override_settings(AI_INTERACTIVE_TOKEN_RESERVE=2500, AI_SCHEDULER_WAIT_SECONDS=0):
            with self.assertRaises(Exception) as ctx:
                service.chat("sys", "user", structured=False)
        self.assertEqual(ctx.exception.code, "rate_limited")
        self.assertEqual(ctx.exception.rate_limit_kind, "tokens")
        session.request.assert_not_called()

    def test_interactive_service_not_deferred_by_reserve(self):
        get_scheduler().record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "2600",
            "x-ratelimit-reset-tokens": "30s",
        })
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
