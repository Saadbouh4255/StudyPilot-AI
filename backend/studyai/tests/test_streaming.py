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

    def test_tutor_stream_invalid_json_falls_through_to_next_candidate(self):
        # Regression (2026-12-15 prod): the first candidate streamed
        # malformed (non-JSON) output; the parse failure in workflows
        # raised invalid_json immediately and the student saw no answer.
        # With nothing yielded yet, the next candidate must be tried.
        class BadCandidate:
            calls = 0

            def chat_stream(self, system, prompt, context=None, structured=True):
                type(self).calls += 1
                yield "this is not JSON at all"

        class GoodCandidate:
            calls = 0

            def chat_stream(self, system, prompt, context=None, structured=True):
                type(self).calls += 1
                yield FULL_JSON

        class FakeRouter:
            def __init__(self, candidates):
                self.candidates = candidates

        router = FakeRouter([BadCandidate(), GoodCandidate()])
        stream = run_tutor_stream(SOURCE, "en", details="What pulls objects?", service=router)
        deltas = []
        validated = None
        while True:
            try:
                deltas.append(next(stream))
            except StopIteration as done:
                validated = done.value
                break
        self.assertEqual(BadCandidate.calls, 1)
        self.assertEqual(GoodCandidate.calls, 1)
        self.assertEqual("".join(deltas), ANSWER)
        self.assertEqual(validated["answer"], ANSWER)

    def test_tutor_stream_invalid_json_raises_after_last_candidate_and_never_retries_after_deltas(self):
        class BadCandidate:
            calls = 0

            def chat_stream(self, system, prompt, context=None, structured=True):
                type(self).calls += 1
                yield "still not json"

        class FakeRouter:
            def __init__(self, candidates):
                self.candidates = candidates

        router = FakeRouter([BadCandidate(), BadCandidate()])
        stream = run_tutor_stream(SOURCE, "en", details="What pulls objects?", service=router)
        with self.assertRaises(GroqError) as ctx:
            for _ in stream:
                pass
        self.assertEqual(ctx.exception.code, "invalid_json")
        self.assertEqual(BadCandidate.calls, 2)

        # Once answer deltas have been emitted, retrying would corrupt the
        # client stream: the failure must surface instead of a 2nd attempt.
        class TruncatedCandidate:
            calls = 0

            def chat_stream(self, system, prompt, context=None, structured=True):
                type(self).calls += 1
                yield FULL_JSON[:60]  # valid prefix (deltas flow), then EOF: malformed

        class GoodCandidate:
            calls = 0

            def chat_stream(self, system, prompt, context=None, structured=True):
                type(self).calls += 1
                yield FULL_JSON

        router = FakeRouter([TruncatedCandidate(), GoodCandidate()])
        stream = run_tutor_stream(SOURCE, "en", details="What pulls objects?", service=router)
        with self.assertRaises(GroqError) as ctx:
            for _ in stream:
                pass
        self.assertEqual(ctx.exception.code, "invalid_json")
        self.assertEqual(TruncatedCandidate.calls, 1)
        self.assertEqual(GoodCandidate.calls, 0)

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

    def test_global_tutor_stream_retrieves_other_owned_course_and_persists_sources(self):
        from unittest.mock import patch

        java = Course.objects.create(
            owner=self.user, title="Java Basics",
            content="Java programs run on the JVM. Classes describe objects.",
            content_hash=hashlib.sha256(b"java-course").hexdigest(), language="en",
            analysis={"summary": "Java", "source_quote": "Java programs run on the JVM."},
            analysis_state="ready", analysis_progress=1, analysis_total=1)
        Course.objects.create(
            owner=User.objects.create_user(username="mallory", password="pass12345"),
            title="Secret Java", content="Java secret tokens should never leak.",
            content_hash=hashlib.sha256(b"secret-java").hexdigest(), language="en",
            analysis={}, analysis_state="ready")

        class GlobalService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                self.prompt = prompt
                payload = json.dumps({
                    "answer": "Java programs run on the JVM.",
                    "source_refs": ["S1"], "web_refs": [], "basis": "course",
                })
                yield payload[:30]
                yield payload[30:]

        service = GlobalService()
        with patch("studyai.views.get_service", return_value=service), \
                patch("studyai.views.search_web") as mock_search:
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({
                    "scope": "all", "course_id": str(self.course.id),
                    "details": "How do Java programs run?",
                }),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            body = b"".join(response.streaming_content).decode()
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["basis"], "course")
        self.assertEqual(done["sources"][0]["course_id"], str(java.id))
        self.assertIn("Java programs run on the JVM", done["sources"][0]["excerpt"])
        self.assertNotIn("secret tokens", service.prompt)
        mock_search.assert_not_called()
        message = TutorMessage.objects.get()
        self.assertEqual(str(message.course_id), str(java.id))
        self.assertEqual(message.basis, "course")
        self.assertEqual(message.sources[0]["course_title"], "Java Basics")

    def test_global_tutor_stream_uses_real_web_results_only_when_needed(self):
        from unittest.mock import patch

        class WebService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                yield json.dumps({
                    "answer": "The retrieved release page lists the current Python release.",
                    "source_refs": [], "web_refs": ["W1"], "basis": "web",
                })

        with patch("studyai.views.get_service", return_value=WebService()), \
                patch("studyai.views.search_web", return_value=[{
                    "title": "Python Release downloads", "url": "https://www.python.org/downloads/latest/",
                    "domain": "python.org", "snippet": "The latest stable release is listed here.",
                }]) as mock_search:
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({"scope": "all", "details": "What is the latest stable Python version today?"}),
                content_type="application/json")
            body = b"".join(response.streaming_content).decode()
        done = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")][-1]
        self.assertEqual(done["basis"], "web")
        self.assertEqual(done["web_sources"][0]["url"], "https://www.python.org/downloads/latest/")
        self.assertTrue(done["web_search"]["available"])
        mock_search.assert_called_once()
        self.assertIn("latest stable Python", mock_search.call_args.args[0])
        self.assertNotIn("Gravity keeps planets", mock_search.call_args.args[0])

    def test_global_tutor_stream_reports_web_unavailable_and_answers_generally(self):
        from unittest.mock import patch

        class GeneralService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                yield json.dumps({
                    "answer": "Photosynthesis converts light energy into chemical energy in plants.",
                    "source_refs": [], "web_refs": [], "basis": "general",
                })

        with patch("studyai.views.get_service", return_value=GeneralService()), \
                patch("studyai.views.search_web", side_effect=RuntimeError("down")):
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({"scope": "all", "details": "What is the latest news about photosynthesis today?"}),
                content_type="application/json")
            body = b"".join(response.streaming_content).decode()
        done = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")][-1]
        self.assertEqual(done["basis"], "general")
        self.assertFalse(done["web_search"]["available"])
        message = TutorMessage.objects.get()
        self.assertIsNone(message.course)

    def test_teachback_stream_endpoint_persists_session(self):
        from unittest.mock import patch

        class TeachService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                yield json.dumps({
                    "answer": "Gravity keeps planets in orbit.",
                    "source_refs": ["S1"], "feedback": "Correct core idea.",
                    "follow_up_question": "What happens during one orbit?",
                })

        with patch("studyai.views.get_service", return_value=TeachService()):
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({
                    "mode": "teach_back", "course_id": str(self.course.id),
                    "details": "Gravity pulls planets around the Sun.",
                }),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            body = b"".join(response.streaming_content).decode()
        done = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")][-1]
        self.assertEqual(done["feedback"], "Correct core idea.")
        self.assertTrue(done["session_id"])
        from studyai.models import TeachBackSession
        self.assertEqual(TeachBackSession.objects.count(), 1)

    def test_teachback_stream_with_empty_refs_completes_and_persists_as_general(self):
        from unittest.mock import patch

        class GeneralTeachService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                yield json.dumps({
                    "answer": "Les attributs ne sont pas obligatoirement publics.",
                    "source_refs": [], "feedback": "Le point principal est ailleurs.",
                    "follow_up_question": "Comment marquer un attribut privé ?",
                })

        with patch("studyai.views.get_service", return_value=GeneralTeachService()):
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({
                    "mode": "teach_back", "course_id": str(self.course.id),
                    "details": "Tout est public en Python.",
                }),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            body = b"".join(response.streaming_content).decode()
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["basis"], "general")
        self.assertEqual(done["sources"], [])
        self.assertIn("marquer un attribut privé", done["follow_up_question"])
        from studyai.models import TeachBackSession
        session = TeachBackSession.objects.get()
        self.assertEqual(session.turn_records.count(), 2)
        self.assertEqual(session.turn_count, 1)

    def test_teachback_stream_persists_even_if_client_disconnects_mid_stream(self):
        from unittest.mock import patch

        class DisconnectTeachService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                yield json.dumps({
                    "answer": "Les attributs ne sont pas obligatoirement publics.",
                    "source_refs": [], "feedback": "Le point principal est ailleurs.",
                    "follow_up_question": "Comment marquer un attribut privé ?",
                })

        with patch("studyai.views.get_service", return_value=DisconnectTeachService()):
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({
                    "mode": "teach_back", "course_id": str(self.course.id),
                    "details": "Tout est public en Python.",
                }),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            iterator = iter(response.streaming_content)
            first = next(iterator)
            self.assertIn(b"delta", first)
            close = getattr(iterator, "close", None)
            if close is not None:
                close()
            del iterator
            del response
            import gc

            gc.collect()
        from studyai.models import TeachBackSession
        session = TeachBackSession.objects.get()
        self.assertEqual(session.turn_records.count(), 2)
        self.assertEqual(session.turn_count, 1)

    def test_teachback_latest_endpoint_returns_persisted_session(self):
        from unittest.mock import patch

        class GeneralTeachService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                yield json.dumps({
                    "answer": "Les attributs ne sont pas obligatoirement publics.",
                    "source_refs": [], "feedback": "Le point principal est ailleurs.",
                    "follow_up_question": "Comment marquer un attribut privé ?",
                })

        with patch("studyai.views.get_service", return_value=GeneralTeachService()):
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({
                    "mode": "teach_back", "course_id": str(self.course.id),
                    "details": "Tout est public en Python.",
                }),
                content_type="application/json")
            b"".join(response.streaming_content)
        latest = self.client.get("/api/teach-back/latest/", {"course_id": str(self.course.id)})
        self.assertEqual(latest.status_code, 200)
        data = latest.json()
        self.assertTrue(data["session_id"])
        self.assertEqual(data["turn_count"], 1)
        self.assertEqual([t["role"] for t in data["turns"]], ["student", "ai"])
        self.assertIn("marquer un attribut privé", data["evaluation"]["follow_up_question"])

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
