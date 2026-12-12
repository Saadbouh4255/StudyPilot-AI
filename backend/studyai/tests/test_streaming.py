import hashlib
import json
from unittest.mock import Mock

from django.contrib.auth.models import User
from django.test import Client, TestCase

from studyai.groq import GroqError, GroqService
from studyai.models import Course, TutorMessage
from studyai.workflows import run_task, run_tutor_stream

QUOTE = "Gravity keeps planets in orbit."
SOURCE = "Gravity keeps planets in orbit. Mass attracts mass across distance."
ANSWER = 'Gravity pulls "objects" toward Earth.\nRange(3) gives 0, 1, 2.'
FULL_JSON = json.dumps({"answer": ANSWER, "source_quote": QUOTE})


def sse_lines(text, split_at=(7, 23, 41, 42, 60)):
    pieces = []
    last = 0
    for cut in split_at:
        if cut < len(text):
            pieces.append(text[last:cut])
            last = cut
    pieces.append(text[last:])
    lines = []
    for piece in pieces:
        chunk = {"choices": [{"delta": {"content": piece}, "finish_reason": None}]}
        lines.append(f"data: {json.dumps(chunk)}")
    lines.append('data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}')
    lines.append("data: [DONE]")
    return lines


class FakeStreamResponse:
    status_code = 200
    ok = True
    headers = {}

    def __init__(self, lines):
        self._lines = lines

    def iter_lines(self):
        return iter(self._lines)


class FakeSession:
    """Minimal transport fake: request() serves verify_model, post() streams."""

    def __init__(self, lines):
        self._lines = lines

    def request(self, method, url, headers=None, json=None, timeout=None):
        response = Mock()
        response.status_code = 200
        response.ok = True
        response.headers = {}
        if url.endswith("/models"):
            response.json.return_value = {"data": [{"id": "m", "active": True, "max_completion_tokens": 8192}]}
        else:
            response.json.return_value = {
                "choices": [{"finish_reason": "stop", "message": {"content": '{"ready": true}'}}]
            }
        return response

    def post(self, url, headers=None, json=None, timeout=None, stream=False):
        return FakeStreamResponse(self._lines)


def make_service():
    return GroqService(key="k", model="m", feature="tutor",
                       session=FakeSession(sse_lines(FULL_JSON)), sleep=lambda _: None)


class TutorStreamTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pass12345")
        content_hash = hashlib.sha256(SOURCE.encode()).hexdigest()
        self.course = Course.objects.create(
            owner=self.user, title="Physics", content=SOURCE, content_hash=content_hash,
            language="en", analysis={"summary": "s", "source_quote": QUOTE},
            analysis_state="ready", analysis_progress=1, analysis_total=1)
        self.client.force_login(self.user)

    def test_run_tutor_stream_yields_answer_deltas_and_validates(self):
        stream = run_tutor_stream(SOURCE, "en", details="What pulls objects?", service=make_service())
        deltas = []
        validated = None
        while True:
            try:
                deltas.append(next(stream))
            except StopIteration as done:
                validated = done.value
                break
        self.assertEqual("".join(deltas), ANSWER)
        self.assertEqual(validated["answer"], ANSWER)
        self.assertEqual(validated["source_quote"], QUOTE)

    def test_tutor_stream_endpoint_deltas_done_and_persists(self):
        from unittest.mock import patch

        with patch("studyai.views.get_service", return_value=make_service()):
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({"course_id": str(self.course.id), "details": "What pulls objects?"}),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            # Streaming bodies are lazy: consume inside the patch context.
            body = b"".join(response.streaming_content).decode()
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        self.assertTrue(any(e["type"] == "delta" for e in events))
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["answer"], ANSWER)
        self.assertEqual(TutorMessage.objects.count(), 1)

    def test_tutor_stream_endpoint_requires_ready_owned_course(self):
        other = Course.objects.create(
            owner=User.objects.create_user(username="bob", password="pass12345"),
            title="X", content=SOURCE, content_hash="x" * 64, language="en",
            analysis={}, analysis_state="ready")
        response = self.client.post(
            "/api/tutor/stream/",
            data=json.dumps({"course_id": str(other.id), "details": "hi"}),
            content_type="application/json")
        self.assertEqual(response.status_code, 400)


class KeyDefinitionsTests(TestCase):
    def _analysis(self, definitions):
        quote = QUOTE
        return {
            "summary": "Gravity summary.",
            "source_quote": quote,
            "concepts": [{"title": "Gravity", "detail": "Attraction.", "source_quote": quote}],
            "revision_notes": [{"title": "Remember", "detail": "Mass attracts.", "source_quote": quote}],
            "key_definitions": definitions,
        }

    def test_valid_key_definitions_preserved(self):
        service = Mock()
        service.chat.return_value = self._analysis(
            [{"term": "Gravity", "definition": "Attraction between masses.", "source_quote": QUOTE}])
        result = run_task("analysis", SOURCE, "en", service=service)
        self.assertEqual(result["key_definitions"][0]["term"], "Gravity")

    def test_missing_definitions_regenerated_once(self):
        without = self._analysis([])
        del without["key_definitions"]
        with_defs = self._analysis(
            [{"term": "Gravity", "definition": "Attraction between masses.", "source_quote": QUOTE}])
        service = Mock()
        service.chat.side_effect = [without, with_defs]
        result = run_task("analysis", SOURCE, "en", service=service)
        self.assertEqual(len(result["key_definitions"]), 1)
        self.assertEqual(service.chat.call_count, 2)

    def test_incomplete_analysis_regenerated_once(self):
        incomplete = self._analysis(
            [{"term": "Gravity", "definition": "Attraction between masses.", "source_quote": QUOTE}])
        del incomplete["concepts"]
        complete = self._analysis(
            [{"term": "Gravity", "definition": "Attraction between masses.", "source_quote": QUOTE}])
        service = Mock()
        service.chat.side_effect = [incomplete, complete]
        result = run_task("analysis", SOURCE, "en", service=service)
        self.assertEqual(result["concepts"][0]["title"], "Gravity")
        self.assertEqual(service.chat.call_count, 2)

    def test_invented_definition_quote_rejected(self):
        service = Mock()
        service.chat.return_value = self._analysis(
            [{"term": "Gravity", "definition": "Attraction.", "source_quote": "invented text"}])
        with self.assertRaises(GroqError) as ctx:
            run_task("analysis", SOURCE, "en", service=service)
        self.assertEqual(ctx.exception.code, "ungrounded_citation")
