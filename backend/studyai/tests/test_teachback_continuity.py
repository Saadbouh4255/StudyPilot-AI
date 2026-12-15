"""Teach Back continuity: later turns must remember earlier explanations,
corrections and follow-up questions (server-side session history), and
correct-but-absent-from-course explanations must not be rejected.
No provider calls: services are fakes / run_task is mocked."""
import hashlib
import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from studyai.models import Course, TeachBackSession
from studyai.workflows import TASKS

SOURCE = "Gravity keeps planets in orbit. Mass attracts mass across distance."


class CapturingTeachService:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.contexts = []
        self.systems = []

    def chat_stream(self, system, prompt, context=None, structured=True, **kwargs):
        self.systems.append(system)
        self.contexts.append(context)
        yield json.dumps(self.payloads.pop(0))


class TeachBackContinuityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="learner2", password="pass12345")
        self.course = Course.objects.create(
            owner=self.user, title="Physics", content=SOURCE,
            content_hash=hashlib.sha256(SOURCE.encode()).hexdigest(),
            language="en", analysis={"summary": "s", "source_quote": "Gravity keeps planets in orbit."},
            analysis_state="ready", analysis_progress=1, analysis_total=1)
        self.client.force_login(self.user)

    def _stream_turn(self, service, details, session_id=None):
        payload = {"mode": "teach_back", "course_id": str(self.course.id), "details": details}
        if session_id:
            payload["session_id"] = session_id
        with patch("studyai.views.get_service", return_value=service):
            response = self.client.post(
                "/api/tutor/stream/", data=json.dumps(payload), content_type="application/json")
            self.assertEqual(response.status_code, 200)
            body = b"".join(response.streaming_content).decode()
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith("data:")]
        return events[-1]

    def test_second_turn_remembers_first_and_recognizes_correction(self):
        service = CapturingTeachService([
            {"answer": "Magnetism is not the cause of orbits.",
             "source_refs": [], "feedback": "The cause is mass attraction, not magnetism.",
             "follow_up_question": "What attracts mass across distance?"},
            {"answer": "Mass attraction is correct.",
             "source_refs": ["S1"], "feedback": "You corrected the earlier magnetism mistake — well done.",
             "follow_up_question": "How does distance affect gravity?"},
        ])
        first = self._stream_turn(service, "Gravity is a force from magnetism.")
        self.assertEqual(first["type"], "done")
        second = self._stream_turn(
            service, "I corrected myself: gravity comes from mass attraction.", first["session_id"])
        self.assertEqual(second["type"], "done")
        self.assertEqual(second["session_id"], first["session_id"])

        history = service.contexts[1] or []
        joined = " ".join(entry["content"] for entry in history)
        self.assertIn("Gravity is a force from magnetism.", joined)
        self.assertIn("The cause is mass attraction, not magnetism.", joined)
        self.assertIn("What attracts mass across distance?", joined)

        session = TeachBackSession.objects.get()
        self.assertEqual(session.turn_count, 2)
        ai_turns = list(session.turn_records.filter(role="ai").order_by("turn_number"))
        self.assertEqual(ai_turns[0].feedback, "The cause is mass attraction, not magnetism.")
        self.assertEqual(ai_turns[0].follow_up_question, "What attracts mass across distance?")

    def test_teachback_prompt_prioritizes_course_but_credits_general_knowledge(self):
        prompt = TASKS["teach_back"]
        self.assertIn("corrects an earlier mistake", prompt)
        self.assertIn("general knowledge", prompt)
        self.assertNotIn("based only on the course text", prompt)
        self.assertNotIn("must be provisional", prompt)

    def test_json_teachback_history_comes_from_session(self):
        replies = [
            {"answer": "Not magnetism.", "source_quote": "", "source_refs": [],
             "feedback": "It is mass attraction.", "follow_up_question": "What causes it?"},
            {"answer": "Correct now.", "source_quote": "Gravity keeps planets in orbit.",
             "source_refs": ["S1"], "feedback": "Correction acknowledged.", "follow_up_question": "Next?"},
        ]
        with patch("studyai.views.run_task", side_effect=replies) as task:
            first = self.client.post("/api/teach-back/", data=json.dumps({
                "course_id": str(self.course.id), "details": "Gravity is magnetism."}),
                content_type="application/json")
            self.assertEqual(first.status_code, 200, first.content)
            session_id = first.json()["session_id"]
            second = self.client.post("/api/teach-back/", data=json.dumps({
                "course_id": str(self.course.id), "details": "It is mass attraction.",
                "session_id": session_id}), content_type="application/json")
            self.assertEqual(second.status_code, 200, second.content)
        history = task.call_args_list[1].kwargs["history"]
        joined = " ".join(str(entry.get("content", "")) for entry in history)
        self.assertIn("Gravity is magnetism.", joined)
        self.assertIn("It is mass attraction.", joined)
        self.assertIn("What causes it?", joined)
