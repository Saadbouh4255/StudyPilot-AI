import json
from unittest.mock import Mock

from django.test import TestCase, override_settings

from studyai.ai_scheduler import get_scheduler
from studyai.groq import DEFAULT_FALLBACKS, GroqService

CATALOG = {"data": [
    {"id": "bad-primary", "active": True, "max_completion_tokens": 8192},
    {"id": "good-model", "active": True, "max_completion_tokens": 8192},
    {"id": "openai/gpt-oss-120b", "active": True, "max_completion_tokens": 65536},
]}


def _response(payload=None, status=200, headers=None):
    response = Mock()
    response.status_code = status
    response.ok = status < 400
    response.headers = headers or {}
    response._payload = payload
    response.json.return_value = payload
    return response


class FakeSession:
    def __init__(self):
        self.primary_real_calls = 0

    def request(self, method, url, headers=None, json=None, timeout=None):
        if url.endswith("/models"):
            return _response(CATALOG)
        payload = json or {}
        model = payload.get("model")
        if payload.get("max_tokens") == 512:  # JSON probe
            return _response({"choices": [{"finish_reason": "stop",
                                           "message": {"content": '{"ready": true}'}}]})
        if model == "bad-primary":
            self.primary_real_calls += 1
            return _response(
                {"error": {"message": "Rate limit reached on tokens per day (TPD): Limit 200000, Used 200000, please try again in 120s"}},
                status=429, headers={"Retry-After": "120"})
        return _response({"choices": [{"finish_reason": "stop",
                                       "message": {"content": '{"answer":"fallback ok","source_quote":"Gravity keeps planets in orbit."}'}}]})


class RejectingSession(FakeSession):
    """Primary model passes the JSON probe but rejects real structured calls
    (e.g. gpt-oss JSON validation failures) with HTTP 400."""

    def request(self, method, url, headers=None, json=None, timeout=None):
        payload = json or {}
        if payload.get("model") == "bad-primary" and payload.get("max_tokens") != 512:
            self.primary_real_calls += 1
            return _response({"error": {"message": "Failed to validate JSON."}}, status=400)
        return super().request(method, url, headers=headers, json=json, timeout=timeout)


class BudgetRetrySession(FakeSession):
    """Rejects the first real call (truncated JSON at small budget), then
    succeeds once the completion budget doubles."""

    def __init__(self):
        super().__init__()
        self.real_calls = 0
        self.budgets = []

    def request(self, method, url, headers=None, json=None, timeout=None):
        payload = json or {}
        if url.endswith("/models") or payload.get("max_tokens") == 512:
            return super().request(method, url, headers=headers, json=json, timeout=timeout)
        self.real_calls += 1
        self.budgets.append(payload.get("max_tokens"))
        if self.real_calls == 1:
            return _response({"error": {"message": "Failed to validate JSON."}}, status=400)
        return _response({"choices": [{"finish_reason": "stop",
                                       "message": {"content": '{"answer":"doubled ok","source_quote":"Gravity keeps planets in orbit."}'}}]})


class StreamResponse:
    status_code = 200
    ok = True
    headers = {}

    def iter_lines(self):
        yield 'data: {"choices":[{"delta":{"content":"{\\"answer\\": \\"streamed fallback\\""},"finish_reason":null}]}'
        yield 'data: {"choices":[{"delta":{"content":", \\"source_quote\\": \\"Gravity keeps planets in orbit.\\"}"},"finish_reason":"stop"}]}'
        yield "data: [DONE]"


class StreamSession(FakeSession):
    def post(self, url, headers=None, json=None, timeout=None, stream=False):
        if (json or {}).get("model") == "bad-primary":
            response = Mock()
            response.status_code = 429
            response.ok = False
            response.headers = {"Retry-After": "120"}
            response.json.return_value = {"error": {"message": "Rate limit reached on tokens per day (TPD), please try again in 120s"}}
            return response
        return StreamResponse()


class ModelChainTests(TestCase):
    def setUp(self):
        get_scheduler().reset()

    def test_default_chain_by_primary_model(self):
        svc = GroqService(key="k", model="openai/gpt-oss-120b", feature="analysis")
        self.assertEqual(svc._model_chain()[0], "openai/gpt-oss-120b")
        self.assertEqual(svc._model_chain()[1:], DEFAULT_FALLBACKS["openai/gpt-oss-120b"])

    def test_env_override_replaces_default_chain(self):
        with override_settings(GROQ_FEATURE_FALLBACK_MODELS={"tutor": ["good-model"]}):
            svc = GroqService(key="k", model="bad-primary", feature="tutor")
            self.assertEqual(svc._model_chain(), ["bad-primary", "good-model"])

    def test_completion_falls_back_when_primary_quota_exhausted(self):
        session = FakeSession()
        with override_settings(GROQ_FEATURE_FALLBACK_MODELS={"tutor": ["good-model"]}):
            svc = GroqService(key="k", model="bad-primary", feature="tutor", session=session, sleep=lambda _: None)
            result = svc.chat("Return JSON.", "hello", structured=True)
            self.assertEqual(result["answer"], "fallback ok")
            self.assertEqual(session.primary_real_calls, 1)

    def test_completion_falls_back_when_primary_rejects_structured_call(self):
        session = RejectingSession()
        with override_settings(GROQ_FEATURE_FALLBACK_MODELS={"tutor": ["good-model"]}):
            svc = GroqService(key="k", model="bad-primary", feature="tutor", session=session, sleep=lambda _: None)
            result = svc.chat("Return JSON.", "hello", structured=True)
        self.assertEqual(result["answer"], "fallback ok")
        # Spend the single recovery opportunity on the alternate model,
        # rather than doubling/replaying the rejected primary first.
        self.assertEqual(session.primary_real_calls, 1)

    def test_run_task_falls_back_to_next_model_on_persistent_ungrounded(self):
        from unittest.mock import patch as mock_patch

        from studyai.workflows import run_task

        quote = "Gravity keeps planets in orbit."
        bad = Mock()
        bad.chat.return_value = {
            "summary": "Bad quotes.", "source_quote": "invented reference",
            "concepts": [{"title": "G", "detail": "D.", "source_quote": "invented reference"}],
            "revision_notes": [{"title": "N", "detail": "D.", "source_quote": "invented reference"}],
            "key_definitions": [{"term": "G", "definition": "D.", "source_quote": quote}],
        }
        good = Mock()
        good.chat.return_value = {
            "summary": "Good.", "source_quote": quote,
            "concepts": [{"title": "G", "detail": "D.", "source_quote": quote}],
            "revision_notes": [{"title": "N", "detail": "D.", "source_quote": quote}],
            "key_definitions": [{"term": "Gravity", "definition": "Attraction between masses.", "source_quote": quote}],
        }
        bad._model_chain.return_value = ["bad-model", "good-model"]
        bad.with_model.return_value = good
        with mock_patch("studyai.workflows.get_service", return_value=bad):
            result = run_task("analysis", "Gravity keeps planets in orbit. Mass attracts mass.", "en")
        self.assertEqual(result["summary"], "Good.")
        self.assertEqual(bad.chat.call_count, 2)
        self.assertEqual(good.chat.call_count, 1)

    def test_completion_retries_with_doubled_budget_on_rejection(self):
        session = BudgetRetrySession()
        svc = GroqService(key="k", model="good-model", feature="tutor", session=session, sleep=lambda _: None)
        result = svc.chat("Return JSON.", "hello", structured=True, max_tokens=3072)
        self.assertEqual(result["answer"], "doubled ok")
        self.assertEqual(session.budgets, [3072, 6144])

    def test_stream_falls_back_before_first_delta(self):
        session = StreamSession()
        with override_settings(GROQ_FEATURE_FALLBACK_MODELS={"tutor": ["good-model"]}):
            svc = GroqService(key="k", model="bad-primary", feature="tutor", session=session, sleep=lambda _: None)
            pieces = list(svc.chat_stream("Return JSON.", "hello", structured=True))
        self.assertTrue(any("streamed fallback" in p for p in pieces))
