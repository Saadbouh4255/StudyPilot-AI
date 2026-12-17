"""Multi-provider adapters + router (all transports mocked; no live calls)."""
import json
from unittest.mock import Mock

from django.test import SimpleTestCase, TestCase, override_settings

from studyai.ai_scheduler import get_scheduler
from studyai.groq import GroqError, GroqService, _service_for
from studyai.providers import (
    DEFAULT_OPENROUTER_MODELS, AIRouter, GeminiService, OpenRouterService,
    build_service,
)


class FakeResponse:
    def __init__(self, status_code=200, body=None, headers=None, lines=None):
        self.status_code = status_code
        self._body = body or {}
        self.headers = headers or {}
        self._lines = lines or []

    def json(self):
        return self._body

    def iter_lines(self):
        return iter(self._lines)


def gemini_ok(text):
    return FakeResponse(body={
        "candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 50},
    })


class GeminiAdapterTests(SimpleTestCase):
    def setUp(self):
        # Cooldowns recorded by one test must not leak into the next.
        get_scheduler().reset()

    def make(self, session):
        return GeminiService(key="test-key", feature="analysis", session=session, sleep=lambda s: None)

    def test_structured_chat_payload_and_parse(self):
        session = Mock()
        session.post.return_value = gemini_ok('{"answer": "ok"}')
        service = self.make(session)
        result = service.chat("sys", "hello", structured=True)
        self.assertEqual(result, {"answer": "ok"})
        url = session.post.call_args.args[0]
        self.assertIn("/models/gemini-3.5-flash-lite:generateContent", url)
        headers = session.post.call_args.kwargs["headers"]
        self.assertEqual(headers["x-goog-api-key"], "test-key")
        payload = session.post.call_args.kwargs["json"]
        self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(payload["systemInstruction"]["parts"][0]["text"], "sys")

    def test_pick_error_prefers_short_synthesized_retry_over_daily_real_error(self):
        # Regression (2026-12-15 prod tutor outage): Groq models skipped
        # with a ~13s synthesized retry were masked by a real Gemini
        # daily-quota error, so the frontend never retried and questions
        # failed instantly while greetings (no provider call) worked.
        from studyai.groq import GroqError, _pick_error

        daily = GroqError("quota_exceeded", "daily", 429, retry_after=20000, rate_limit_kind="daily")
        short_skip = GroqError("rate_limited", "skip", 429, retry_after=13, rate_limit_kind="tokens")
        short_skip._synthesized = True
        self.assertIs(_pick_error(daily, short_skip), short_skip)
        self.assertIs(_pick_error(short_skip, daily), short_skip)
        # A genuinely sooner real error still wins over a synthesized skip.
        soon_real = GroqError("rate_limited", "soon", 429, retry_after=30)
        self.assertIs(_pick_error(daily, soon_real), soon_real)

    def test_daily_429_maps_kind(self):
        session = Mock()
        session.post.return_value = FakeResponse(status_code=429, body={
            "error": {"message": "Quota exceeded for metric: per day limit", "status": "RESOURCE_EXHAUSTED"}})
        service = self.make(session)
        with self.assertRaises(GroqError) as ctx:
            service.chat("s", "u", structured=False)
        self.assertEqual(ctx.exception.code, "rate_limited")
        self.assertEqual(ctx.exception.rate_limit_kind, "daily")

    def test_fallback_to_second_model_on_429(self):
        session = Mock()
        session.post.side_effect = [
            FakeResponse(status_code=429, body={"error": {"message": "rate limited"}}),
            gemini_ok("fallback works"),
        ]
        service = self.make(session)
        result = service.chat("s", "u", structured=False)
        self.assertEqual(result, "fallback works")
        urls = [c.args[0] for c in session.post.call_args_list]
        self.assertIn("gemini-3.5-flash-lite", urls[0])
        self.assertIn("gemini-3.8-flash", urls[1])

    def test_stream_yields_parts(self):
        lines = [
            b'data: {"candidates":[{"content":{"parts":[{"text":"Hel"}]}}]}',
            b'data: {"candidates":[{"content":{"parts":[{"text":"lo"}]}}]}',
            b"data: [DONE]",
        ]
        session = Mock()
        session.post.return_value = FakeResponse(lines=lines)
        service = self.make(session)
        pieces = list(service.chat_stream("s", "u", structured=False))
        self.assertEqual("".join(pieces), "Hello")

    def test_missing_key_raises_missing_api_key(self):
        service = GeminiService(key="", feature="analysis", session=Mock())
        with self.assertRaises(GroqError) as ctx:
            service.chat("s", "u", structured=False)
        self.assertEqual(ctx.exception.code, "missing_api_key")


class OpenRouterAdapterTests(SimpleTestCase):
    def test_defaults_are_free_models_with_prefixed_scope(self):
        service = OpenRouterService(key="k", feature="tutor", session=Mock())
        self.assertEqual(service._model_chain(), DEFAULT_OPENROUTER_MODELS)
        for model in service._model_chain():
            self.assertTrue(model.endswith(":free"), model)
        self.assertEqual(service._scheduler_scope("z-ai/glm-5.3:free"),
                         "openrouter:z-ai/glm-5.3:free")
        self.assertEqual(service.base_url, "https://openrouter.ai/api/v1")

    def test_with_model_returns_openrouter_sibling(self):
        service = OpenRouterService(key="k", feature="tutor", session=Mock())
        sibling = service.with_model("openrouter:google/gemma-4-31b-it:free")
        self.assertIsInstance(sibling, OpenRouterService)
        self.assertEqual(sibling.model, "google/gemma-4-31b-it:free")
        self.assertIs(sibling._model_states, service._model_states)


class _StubService:
    provider_name = "groq"

    def __init__(self, name, behavior):
        self._name = name
        self._behavior = behavior
        self.model = f"{name}-model"
        self._max_completion_tokens = 8192
        self.calls = 0

    def _model_chain(self):
        return [self.model]

    def with_model(self, model):
        return self

    def _state(self, model):
        return {}

    def chat(self, system, user, *, context=None, structured=True, max_tokens=None):
        self.calls += 1
        if isinstance(self._behavior, Exception):
            raise self._behavior
        return self._behavior

    def chat_stream(self, system, user, *, context=None, structured=True, max_tokens=None):
        self.calls += 1
        if isinstance(self._behavior, Exception):
            raise self._behavior
        yield self._behavior


class RouterTests(SimpleTestCase):
    def test_falls_through_on_quota_error(self):
        first = _StubService("a", GroqError("rate_limited", "busy", 429, retry_after=30))
        second = _StubService("b", {"ok": True})
        router = AIRouter([first, second], feature="tutor")
        self.assertEqual(router.chat("s", "u"), {"ok": True})
        self.assertEqual((first.calls, second.calls), (1, 1))

    def test_soonest_retry_wins_when_all_candidates_fail(self):
        # A synthesized 6h-cooldown skip from a later candidate must not
        # mask a genuine 40s rate-limit retry from an earlier one (the
        # quiz job showed "retry in about 21148 seconds" otherwise).
        first = _StubService("a", GroqError("rate_limited", "busy", 429, retry_after=40))
        second = _StubService("b", GroqError("rate_limited", "cooled", 429, retry_after=21600))
        router = AIRouter([first, second], feature="quiz")
        with self.assertRaises(GroqError) as ctx:
            router.chat("s", "u")
        self.assertEqual(ctx.exception.retry_after, 40)

    def test_falls_through_on_malformed_output(self):
        # Availability first: a provider returning malformed output must
        # not fail the request when another provider can answer.
        first = _StubService("a", GroqError("invalid_response", "bad json"))
        second = _StubService("b", {"ok": True})
        router = AIRouter([first, second], feature="tutor")
        self.assertEqual(router.chat("s", "u"), {"ok": True})
        self.assertEqual((first.calls, second.calls), (1, 1))

    def test_missing_key_falls_through(self):
        first = _StubService("a", GroqError("missing_api_key", "no key", 503))
        second = _StubService("b", "served")
        router = AIRouter([first, second], feature="analysis")
        self.assertEqual(router.chat("s", "u", structured=False), "served")

    def test_stream_falls_through_before_first_token(self):
        first = _StubService("a", GroqError("quota_deferred", "wait", 429, retry_after=10))
        second = _StubService("b", "streamed")
        router = AIRouter([first, second], feature="tutor")
        self.assertEqual("".join(router.chat_stream("s", "u", structured=False)), "streamed")

    def test_dynamic_ordering_demotes_cooled_candidate(self):
        # Intelligent distribution: a candidate whose models are in
        # provider cooldown must be demoted behind an available one for
        # this call, instead of burning latency/quota on it first.
        class CooledStub(_StubService):
            def __init__(self, name, behavior, cooldown=0):
                super().__init__(name, behavior)
                self._cooldown = cooldown

            def _model_unavailable(self, model, est=0):
                return (self._cooldown, "tokens") if self._cooldown else None

            def _scheduler_scope(self, model):
                return model

        cooled = CooledStub("a", {"ok": "a"}, cooldown=600)
        available = CooledStub("b", {"ok": "b"}, cooldown=0)
        router = AIRouter([cooled, available], feature="analysis")
        self.assertEqual(router.chat("s", "u"), {"ok": "b"})
        self.assertEqual((cooled.calls, available.calls), (0, 1))

        # Among cooled candidates, the soonest retry goes first.
        late = CooledStub("c", {"ok": "c"}, cooldown=600)
        soon = CooledStub("d", {"ok": "d"}, cooldown=30)
        router = AIRouter([late, soon], feature="analysis")
        self.assertEqual(router.chat("s", "u"), {"ok": "d"})
        self.assertEqual((late.calls, soon.calls), (0, 1))

    def test_model_chain_prefixes_and_with_model_owner(self):
        groq = _StubService("g", {})
        gemini = GeminiService(key="k", feature="analysis", session=Mock())
        router = AIRouter([gemini, groq], feature="analysis")
        chain = router._model_chain()
        self.assertTrue(chain[0].startswith("gemini:"), chain)
        self.assertEqual(router.with_model(chain[0]).model, "gemini-3.5-flash-lite")
        self.assertIsInstance(router.with_model(chain[0]), GeminiService)
        self.assertIsInstance(router.with_model(groq.model), _StubService)


class BuildServiceTests(TestCase):
    def setUp(self):
        get_scheduler().reset()
        _service_for.cache_clear()

    def tearDown(self):
        _service_for.cache_clear()

    def test_groq_only_when_other_keys_absent(self):
        with override_settings(GEMINI_API_KEY="", OPENROUTER_API_KEY=""):
            for feature in ("analysis", "tutor", "knowledge_dna", "exam_rescue"):
                service = build_service(feature)
                self.assertIsInstance(service, GroqService)
                self.assertNotIsInstance(service, AIRouter)

    def test_router_distribution_with_all_keys(self):
        with override_settings(GEMINI_API_KEY="AIza" + "x" * 35,
                               OPENROUTER_API_KEY="sk-or-v1-" + "a" * 64):
            expectations = {
                "analysis": ["gemini", "openrouter", "groq"],
                "quiz": ["groq", "openrouter", "gemini"],
                "tutor": ["groq", "openrouter", "gemini"],
                "knowledge_dna": ["gemini", "openrouter", "groq"],
                "mistake_diagnosis": ["openrouter", "gemini", "groq"],
                "teach_back": ["groq", "gemini", "openrouter"],
                "exam_rescue": ["openrouter", "groq", "gemini"],
                "study_plan": ["openrouter", "gemini", "groq"],
                "recommendations": ["gemini", "groq", "openrouter"],
            }
            for feature, order in expectations.items():
                router = build_service(feature)
                self.assertIsInstance(router, AIRouter, feature)
                names = [getattr(c, "provider_name", "groq") for c in router.candidates]
                self.assertEqual(names, order, feature)

    def test_router_disables_sleep_retry_on_non_last_candidates(self):
        # Regression (tutor/quiz latency): non-last router candidates
        # must fail fast on 429/cooldown instead of sleeping up to 90s
        # per cooled model before the next provider is tried.
        with override_settings(GEMINI_API_KEY="AIza" + "x" * 35,
                               OPENROUTER_API_KEY="sk-or-v1-" + "a" * 64):
            router = build_service("tutor")  # groq -> openrouter -> gemini
            self.assertIsInstance(router, AIRouter)
            self.assertFalse(router.candidates[0]._sleep_on_429_last)   # groq
            self.assertFalse(router.candidates[1]._sleep_on_429_last)   # openrouter
        with override_settings(GEMINI_API_KEY="", OPENROUTER_API_KEY=""):
            solo = build_service("tutor")
            self.assertTrue(solo._sleep_on_429_last)

    def test_malformed_provider_keys_are_ignored(self):
        # Regression (.env paste corruption): garbage key values must
        # exclude the candidate instead of producing doomed API calls.
        with override_settings(GEMINI_API_KEY="some pasted prose not a key",
                               OPENROUTER_API_KEY="sk-or-v1-short"):
            router = build_service("knowledge_dna")
            names = [getattr(c, "provider_name", "groq") for c in getattr(router, "candidates", [router])]
            self.assertNotIn("gemini", names)
            self.assertNotIn("openrouter", names)

    def test_record_usage_decrements_tracked_remaining(self):
        scheduler = get_scheduler()
        scheduler.record_headers({
            "x-ratelimit-limit-tokens": "8000",
            "x-ratelimit-remaining-tokens": "5000",
        }, model="gemini:gemini-3.5-flash-lite")
        scheduler.record_usage("gemini:gemini-3.5-flash-lite", prompt_tokens=700, completion_tokens=300)
        self.assertEqual(
            scheduler.snapshot(model="gemini:gemini-3.5-flash-lite")["remaining_tokens"], 4000)


class GeminiJsonSanityTests(SimpleTestCase):
    def test_gemini_payload_never_contains_key_in_body(self):
        session = Mock()
        session.post.return_value = gemini_ok("done")
        service = GeminiService(key="SECRETKEY", feature="quiz", session=session, sleep=lambda s: None)
        service.chat("s", "u", structured=False)
        payload = session.post.call_args.kwargs["json"]
        self.assertNotIn("SECRETKEY", json.dumps(payload))
