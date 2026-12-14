import hashlib
import json
import re
from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from pypdf import PdfWriter

from studyai.course_processing import course_context, course_sections, process_course
from studyai.groq import GroqError
from studyai.models import Course
from studyai.premium import statistics
from studyai.workflows import MAX_COURSE_CHARS


def grounded_reply(system, user, **kwargs):
    source = user.split("<course>\n", 1)[1].split("\n</course>", 1)[0]
    quote = re.search(r"\w{4,}", source).group()
    item = {"title": "Concept", "detail": "Supported by the source.", "source_quote": quote}
    return {
        "summary": f"Summary for {quote}.", "source_quote": quote,
        "concepts": [item.copy()], "revision_notes": [item.copy()],
        "key_definitions": [{"term": "Concept", "definition": "Supported by the source.", "source_quote": quote}],
    }


class LongCourseTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reader", password="some-valid-pass123")
        self.client.force_login(self.user)
        self.text = ("Chapter one explains gravity and planetary orbits.\n" * 280
                     + "Later chapters cover mitochondria and cellular energy.\n" * 240)
        self.assertGreater(len(self.text), MAX_COURSE_CHARS)

    def queued_course(self):
        return Course.objects.create(
            owner=self.user, title="Long science course", content=self.text,
            content_hash=hashlib.sha256(self.text.strip().encode()).hexdigest(),
            analysis_state="queued", analysis_progress=0, analysis_total=len(course_sections(self.text)),
        )

    def test_sections_preserve_document_and_ground_each_excerpt(self):
        sections = course_sections(self.text)
        self.assertEqual("".join(sections), self.text)
        self.assertTrue(all(len(chunk) <= 6000 and chunk.strip() for chunk in sections))
        course = self.queued_course()
        selected = course_context(course, "tutor", "What are mitochondria?")
        self.assertIn("mitochondria", selected)
        self.assertLessEqual(len(selected), MAX_COURSE_CHARS)
        self.assertIn(selected, self.text)
        self.assertNotEqual(selected, self.text)
        quiz_context = course_context(course, "quiz")
        self.assertTrue(quiz_context.startswith(sections[0]))
        self.assertLessEqual(len(quiz_context), MAX_COURSE_CHARS)

    def test_worker_resumes_after_groq_rate_limit_without_reprocessing_saved_sections(self):
        course = self.queued_course()
        service = Mock()
        attempts = 0

        def first_pass(system, user, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 2:
                raise GroqError("rate_limited", "Quota reached.", 429, retry_after=20)
            return grounded_reply(system, user, **kwargs)

        service.chat.side_effect = first_pass
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "queued")
        self.assertEqual(course.analysis_progress, 1)
        self.assertEqual(len(course.analysis_parts), 1)
        self.assertGreater(course.analysis_retry_at, timezone.now())
        self.assertEqual(statistics(self.user)["xp"], 0)
        first_part = course.analysis_parts[0]

        course.analysis_state = "processing"
        course.save(update_fields=["analysis_state"])
        service.chat.side_effect = grounded_reply
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")
        self.assertEqual(course.analysis_progress, course.analysis_total)
        self.assertEqual(course.analysis_parts[0], first_part)
        self.assertEqual(len(course.analysis["sections"]), course.analysis_total)
        self.assertEqual(statistics(self.user)["xp"], 20)
        self.assertTrue(all(part["source_quote"] in self.text for part in course.analysis_parts))
        process_course(course, service=service)
        self.assertEqual(statistics(self.user)["xp"], 20)

    def test_worker_retries_invalid_chunk_then_succeeds(self):
        # Regression (c2-NoSQL live failure): a chunk the provider
        # answers poorly (invalid_response) must queue a bounded retry
        # through the router, not fail the whole course terminally.
        course = self.queued_course()
        service = Mock()
        calls = {"n": 0}

        def flaky(system, user, **kwargs):
            calls["n"] += 1
            if calls["n"] <= 2:  # exhaust run_task's own 2 attempts first
                raise GroqError("invalid_response", "AI returned incomplete course material.")
            return grounded_reply(system, user, **kwargs)

        service.chat.side_effect = flaky
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "queued")
        self.assertEqual(course.analysis_progress, 0)
        self.assertEqual(course.analysis_retry_count, 1)
        self.assertGreater(course.analysis_retry_at, timezone.now())

        course.analysis_state = "processing"
        course.save(update_fields=["analysis_state"])
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")
        self.assertEqual(course.analysis_progress, course.analysis_total)

    def test_thin_section_without_revision_notes_validates(self):
        # Regression: title/table-of-contents chunks legitimately have
        # no revision notes; analysis validation must tolerate that.
        course = self.queued_course()
        service = Mock()

        def thin(system, user, **kwargs):
            reply = grounded_reply(system, user, **kwargs)
            reply["revision_notes"] = []
            return reply

        service.chat.side_effect = thin
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")

    @patch("studyai.course_processing.get_service")
    def test_worker_command_completes_queued_course_and_status_is_private(self, get_service):
        course = self.queued_course()
        get_service.return_value.chat.side_effect = grounded_reply
        call_command("process_ai_jobs", once=True)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")
        self.assertEqual(self.client.get(f"/api/courses/{course.id}/status/").json()["status"], "ready")
        self.assertEqual(statistics(self.user)["xp"], 20)
        other = User.objects.create_user(username="otherreader", password="some-valid-pass123")
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/api/courses/{course.id}/status/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/courses/{course.id}/retry/").status_code, 404)

    @patch("studyai.management.commands.process_ai_jobs.process_course")
    def test_worker_waits_for_retry_deadline_even_when_bucket_looks_refilled(self, mock_process):
        from django.conf import settings as dj_settings

        from studyai.models import AiQuotaState

        course = self.queued_course()
        course.analysis_retry_at = timezone.now() + timedelta(hours=1)
        course.analysis_error = "Waiting for scheduler reserve; retry in about 3600 seconds."
        course.save(update_fields=["analysis_retry_at", "analysis_error"])
        model = (dj_settings.GROQ_FEATURE_MODELS or {}).get("analysis") or dj_settings.GROQ_MODEL
        AiQuotaState.objects.update_or_create(
            scope=model, defaults={"remaining_tokens": 8000, "limit_tokens": 8000,
                                   "reset_tokens_at": timezone.now() - timedelta(seconds=5)})
        call_command("process_ai_jobs", once=True)
        mock_process.assert_not_called()
        course.analysis_retry_at = timezone.now() - timedelta(seconds=1)
        course.save(update_fields=["analysis_retry_at"])
        call_command("process_ai_jobs", once=True)
        mock_process.assert_called_once()
        self.assertEqual(mock_process.call_args.args[0].id, course.id)

    @patch("studyai.management.commands.process_ai_jobs.process_course")
    def test_worker_does_not_override_provider_or_failure_backoff(self, process):
        course = self.queued_course()
        for error in ("Waiting for provider rate limit; retry in about 3600 seconds.",
                      "Temporary Groq interruption; the saved sections will be resumed."):
            course.analysis_retry_at = timezone.now() + timedelta(hours=1)
            course.analysis_error = error
            course.save(update_fields=["analysis_retry_at", "analysis_error"])
            call_command("process_ai_jobs", once=True)
        process.assert_not_called()

    @patch("studyai.course_processing.run_task")
    def test_worker_saves_before_next_call_and_stops_at_first_failure(self, task):
        course = self.queued_course()
        first_part = grounded_reply("", f"<course>\n{course_sections(self.text)[0]}\n</course>")

        def reply(*args, **kwargs):
            course.refresh_from_db()
            if task.call_count == 1:
                return first_part
            self.assertEqual(course.analysis_parts, [first_part])
            self.assertEqual(course.analysis_progress, 1)
            raise GroqError("ungrounded_citation", "Unsupported citation.")

        task.side_effect = reply
        process_course(course, service=Mock())
        course.refresh_from_db()
        self.assertEqual(task.call_count, 2)
        # Invalid chunks now queue a bounded retry instead of failing the
        # course terminally; saved progress is preserved either way.
        self.assertEqual(course.analysis_state, "queued")
        self.assertEqual(course.analysis_retry_count, 1)
        self.assertEqual(course.analysis_parts, [first_part])

    @patch("studyai.course_processing.get_service")
    def test_worker_restart_recovers_interrupted_course_without_repeating_saved_sections(self, get_service):
        course = self.queued_course()
        first = course_sections(course.content)[0]
        course.analysis_parts = [grounded_reply("", f"<course>\n{first}\n</course>")]
        course.analysis_progress = 1
        course.analysis_state = "processing"
        course.save(update_fields=["analysis_parts", "analysis_progress", "analysis_state"])
        get_service.return_value.chat.side_effect = grounded_reply
        call_command("process_ai_jobs", once=True)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")
        self.assertEqual(course.analysis_progress, course.analysis_total)
        self.assertEqual(get_service.return_value.chat.call_count, course.analysis_total - 1)
        self.assertEqual(statistics(self.user)["xp"], 20)

    def test_failure_can_be_retried_from_saved_progress(self):
        course = self.queued_course()
        service = Mock()
        service.chat.side_effect = GroqError("invalid_response", "Groq returned invalid JSON.")
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "queued")
        self.assertEqual(course.analysis_retry_count, 1)
        self.assertEqual(statistics(self.user)["xp"], 0)
        self.assertEqual(course.analysis_progress, 0)
        self.assertEqual(self.client.get(f"/api/export/?type=summary&course_id={course.id}").status_code, 409)
        # Worker retry from saved progress now completes the course.
        service.chat.side_effect = grounded_reply
        course.analysis_state = "processing"
        course.save(update_fields=["analysis_state"])
        process_course(course, service=service)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")

    def test_long_pdf_upload_accepts_full_text_then_worker_finishes(self):
        pdf = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.write(pdf)
        with patch("studyai.views.PdfReader") as reader, patch("studyai.views.get_service") as service:
            reader.return_value.pages = [type("Page", (), {"extract_text": lambda self, passage=text: passage})()
                                         for text in (self.text[:9000], self.text[9000:])]
            response = self.client.post("/api/courses/analyze/", {
                "file": SimpleUploadedFile("long-course.pdf", pdf.getvalue(), content_type="application/pdf"),
            })
        self.assertEqual(response.status_code, 202)
        course = Course.objects.get(pk=response.json()["course_id"])
        self.assertEqual(course.content, self.text[:9000] + "\f" + self.text[9000:])  # form-feed keeps page breaks for citations
        self.assertEqual(course.analysis_state, "queued")
        service.assert_not_called()
        with patch("studyai.course_processing.get_service") as get_service:
            get_service.return_value.chat.side_effect = grounded_reply
            call_command("process_ai_jobs", once=True)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "ready")
        self.assertGreater(len(course.analysis["summary"]), 0)
        report = self.client.get(f"/api/export/?type=summary&course_id={course.id}")
        self.assertEqual(report.status_code, 200)
        self.assertTrue(report.content.startswith(b"%PDF"))

    @patch("studyai.views.get_service")
    def test_quiz_and_tutor_retrieve_relevant_original_passages_from_long_course(self, get_service):
        course = self.queued_course()
        course.analysis_state = "ready"
        course.save(update_fields=["analysis_state"])
        self.assertEqual(len(course.content), len(self.text))
        get_service.return_value.chat.side_effect = [
            {"questions": [{"question": "What keeps planets in orbit?",
                            "options": ["Gravity", "Wind", "Rain", "Sound"],
                            "correct_index": 0, "explanation": "Gravity does.",
                            "source_quote": "gravity and planetary orbits"}]},
            {"answer": "Mitochondria provide cellular energy.",
             "source_quote": "mitochondria and cellular energy"},
        ]
        quiz = self.client.post("/api/quiz/generate/", json.dumps({"course_id": str(course.id)}),
                                content_type="application/json")
        self.assertEqual(quiz.status_code, 200)
        tutor = self.client.post("/api/tutor/", json.dumps({
            "course_id": str(course.id), "details": "What do mitochondria do?",
        }), content_type="application/json")
        self.assertEqual(tutor.status_code, 200)
        self.assertIn(tutor.json()["source_quote"], course.content)
        calls = get_service.return_value.chat.call_args_list
        self.assertIn("mitochondria", calls[1].args[1])
        self.assertTrue(all(len(call.args[1]) < MAX_COURSE_CHARS + 150 for call in calls))
