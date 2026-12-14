"""Tutor intent: greetings/social messages must not trigger course
retrieval or a model call; course-unrelated questions in course scope
fall back to global retrieval. Zero provider calls in social tests."""
import hashlib
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from studyai.models import Course, TutorMessage
from studyai.tutor_intent import detect_social_reply, is_course_relevant

SOURCE = "Gravity keeps planets in orbit. Mass attracts mass across distance. Hello World prints text."


class SocialDetectionTests(TestCase):
    def test_english_greetings(self):
        self.assertIn("Hello!", detect_social_reply("Hello"))
        self.assertIn("doing well", detect_social_reply("Hello, how are you?"))
        self.assertIn("welcome", detect_social_reply("Thanks!").lower())

    def test_french_greetings(self):
        self.assertTrue(detect_social_reply("Bonjour").startswith("Bonjour"))
        self.assertIn("merci", detect_social_reply("Comment ça va ?"))
        self.assertIn("Avec plaisir", detect_social_reply("Merci beaucoup"))

    def test_arabic_greetings(self):
        self.assertIn("مرحباً", detect_social_reply("السلام عليكم"))
        self.assertIn("بخير", detect_social_reply("كيف حالك؟"))

    def test_requests_are_not_social(self):
        for text in ("Hello, explain gravity", "Bonjour, explique les lois de Newton",
                     "Explique la gravité", "What is gravity?", "Hello World python code example",
                     "Merci, explique la gravité"):
            self.assertIsNone(detect_social_reply(text), text)

    def test_relevance(self):
        self.assertTrue(is_course_relevant("What is gravity?", [], SOURCE))
        self.assertFalse(is_course_relevant("What is the capital of France?", [], SOURCE))
        # Meta/short follow-ups with no topic token stay course-relevant.
        self.assertTrue(is_course_relevant("Explain", [], SOURCE))
        self.assertTrue(is_course_relevant("Pourquoi ?", [], SOURCE))
        self.assertTrue(is_course_relevant(
            "Explique-moi ça davantage",
            [{"role": "user", "content": "What is gravity?"}],
            SOURCE))
        # Meta-questions about the course itself stay course-scoped even
        # with zero vocabulary overlap (tiny/scanned courses).
        self.assertTrue(is_course_relevant(
            "What is this course about? Name one key idea from the text.", [], SOURCE))
        self.assertTrue(is_course_relevant("De quoi parle ce cours ?", [], SOURCE))


class TutorIntentEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="greeter", password="pass12345")
        self.course = Course.objects.create(
            owner=self.user, title="Physics", content=SOURCE,
            content_hash=hashlib.sha256(SOURCE.encode()).hexdigest(),
            language="en", analysis={"summary": "s", "source_quote": "Gravity keeps planets in orbit."},
            analysis_state="ready", analysis_progress=1, analysis_total=1)
        self.client.force_login(self.user)

    def _stream(self, details):
        with patch("studyai.views.get_service") as mock_service:
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({"course_id": str(self.course.id), "details": details}),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            body = b"".join(response.streaming_content).decode()
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        return events, mock_service

    def test_hello_gets_conversational_reply_without_model_call(self):
        events, mock_service = self._stream("Hello")
        done = events[-1]
        self.assertEqual(done["type"], "done")
        self.assertIn("Hello!", done["answer"])
        self.assertEqual(done["sources"], [])
        self.assertNotEqual(done.get("basis"), "course")
        mock_service.assert_not_called()
        message = TutorMessage.objects.get()
        self.assertEqual(message.answer, done["answer"])
        self.assertEqual(message.course_id, self.course.id)
        self.assertEqual(message.sources, [])

    def test_bonjour_gets_french_reply_without_model_call(self):
        events, mock_service = self._stream("Bonjour")
        self.assertTrue(events[-1]["answer"].startswith("Bonjour"))
        mock_service.assert_not_called()

    def test_arabic_greeting_gets_arabic_reply_without_model_call(self):
        events, mock_service = self._stream("السلام عليكم")
        self.assertIn("مرحباً", events[-1]["answer"])
        mock_service.assert_not_called()

    def test_json_tutor_greeting_without_model_call(self):
        with patch("studyai.views.get_service") as mock_service:
            response = self.client.post(
                "/api/tutor/",
                data=json.dumps({"scope": "all", "details": "Bonjour"}),
                content_type="application/json")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()["answer"].startswith("Bonjour"))
        self.assertEqual(response.json()["sources"], [])
        mock_service.assert_not_called()

    def test_unrelated_question_in_course_scope_uses_global_retrieval(self):
        class GlobalService:
            def chat_stream(self, system, prompt, context=None, structured=True):
                self.prompt = prompt
                yield json.dumps({
                    "answer": "Paris is the capital of France.",
                    "source_refs": [], "web_refs": [], "basis": "general",
                })

        service = GlobalService()
        with patch("studyai.views.get_service", return_value=service), \
                patch("studyai.views.search_web", return_value=[]) as mock_search:
            response = self.client.post(
                "/api/tutor/stream/",
                data=json.dumps({
                    "course_id": str(self.course.id), "scope": "course",
                    "details": "What is the capital of France?",
                }),
                content_type="application/json")
            self.assertEqual(response.status_code, 200)
            body = b"".join(response.streaming_content).decode()
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        self.assertEqual(events[-1]["type"], "done")
        self.assertIn("Paris", events[-1]["answer"])
        # The Physics course passages were not forced into the prompt.
        self.assertNotIn("Gravity keeps planets", service.prompt)
