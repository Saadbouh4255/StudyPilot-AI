"""Quiz generation performance/reliability regressions.

Covers the 30-question blow-up: all-or-nothing batch validation, tiny
batch caps, gate-estimate mismatch in adaptive sizing, fatal handling of
invalid batches in the worker, and smart-plan context waste. No Groq
calls: services are fakes / run_task is mocked.
"""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import TestCase

from studyai.course_processing import (
    _adaptive_quiz_batch, _quiz_est_tokens, process_quiz_job,
)
from studyai.groq import GroqError
from studyai.models import Course, QuizGenerationJob
from studyai.workflows import dynamic_quiz_batch_size, run_task

SOURCE = ("Gravity keeps planets in orbit because mass attracts mass across distance in space. "
          "The Moon stays in orbit around Earth for the same reason. "
          "Newton described gravitation as a universal force between masses.")


def _question(text, explanation="Gravity attracts mass across distance."):
    return {
        "question": text,
        "options": ["Gravity", "Wind", "Sound", "Magnetism"],
        "correct_index": 0,
        "explanation": explanation,
        "source_refs": ["S1"],
        "source_quote": "Gravity",
    }


class FakeQuizService:
    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = 0

    def chat(self, system, prompt, **kwargs):
        self.calls += 1
        return self.payloads.pop(0)


class TolerantValidationTests(TestCase):
    def test_valid_questions_survive_bad_batchmates(self):
        good1 = _question("What keeps planets in orbit?")
        good2 = _question("Why does the Moon stay near Earth?")
        ungrounded = _question("What dissolves zucchini quantum flux?",
                               "Zucchini quantum flux capacitor dissolves instantly forever.")
        bad_options = _question("What attracts mass?")
        bad_options["options"] = ["only", "two"]
        service = FakeQuizService([
            {"questions": [good1, ungrounded, bad_options]},
            {"questions": [good2]},
        ])
        result = run_task("quiz", SOURCE, "en", details="Gravity.", service=service, question_count=2)
        texts = [q["question"] for q in result["questions"]]
        self.assertEqual(texts, ["What keeps planets in orbit?", "Why does the Moon stay near Earth?"])
        # Round 1 kept the one valid question; round 2 asked only for the missing one.
        self.assertEqual(service.calls, 2)

    def test_batch_with_zero_valid_questions_still_fails(self):
        bad = _question("What dissolves zucchini quantum flux?",
                        "Zucchini quantum flux capacitor dissolves instantly forever.")
        service = FakeQuizService([{"questions": [bad]}, {"questions": [bad]}])
        with self.assertRaises(GroqError):
            run_task("quiz", SOURCE, "en", details="Gravity.", service=service, question_count=1)


class BatchSizingTests(TestCase):
    def test_batch_cap_10_for_large_contexts(self):
        # Measured live: batches of 10 fit the per-minute token bucket;
        # one whole-course request degrades into deferral chains.
        self.assertEqual(dynamic_quiz_batch_size(30, 65536, 20000), 10)
        self.assertEqual(dynamic_quiz_batch_size(30, 16384, 20000), 10)

    def test_small_output_models_still_batch(self):
        self.assertEqual(dynamic_quiz_batch_size(30, 4096, 20000), 9)

    def test_estimate_matches_scheduler_gate(self):
        # Mirror of GroqService._estimated_tokens' quiz output cap (1600).
        expected = int((10000 + 3900 + 2600) / 2.5) + 1600
        self.assertEqual(_quiz_est_tokens(10000, 10, 3900), expected)

    def test_adaptive_batch_fits_reserve_protected_budget(self):
        ask, cap = _adaptive_quiz_batch(30, 20000, 8000, 2500, details_chars=3900)
        effective_context = cap if cap is not None else 20000
        est = _quiz_est_tokens(effective_context, ask, 3900)
        self.assertLessEqual(2500 + est, 8000)
        self.assertGreaterEqual(ask, 1)


class WorkerContextTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="quizworker", password="pass12345")
        chunks = []
        for i in range(8):
            chunks.append(f"SECTION{i} " + ("Gravity keeps planets in orbit. " * 110))
        self.content = "\n".join(chunks)
        self.course = Course.objects.create(
            owner=self.user, title="Long", content=self.content,
            content_hash="long-course-hash", language="en", analysis_state="ready")

    def test_batches_rotate_sections(self):
        job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=20,
            difficulty="mixed", coverage="entire_course", details="",
            language="en", concepts=[])
        captured = []

        def fake_run_task(kind, course_text, language, **kwargs):
            captured.append(course_text)
            start = (len(captured) - 1) * 10
            return {"questions": [{"question": f"Unique question {start + i}?"} for i in range(10)]}

        service = Mock()
        service._max_completion_tokens = 65536
        with patch("studyai.course_processing.run_task", side_effect=fake_run_task):
            process_quiz_job(job, service=service)
        job.refresh_from_db()
        self.assertEqual(job.status, "ready")
        self.assertEqual(len(captured), 2)
        self.assertTrue(captured[0].startswith("SECTION0"))
        self.assertNotEqual(captured[1][:200], captured[0][:200])


class WorkerRefillTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="quizrefill", password="pass12345")
        self.course = Course.objects.create(
            owner=self.user, title="Physics", content=SOURCE,
            content_hash="physics-hash", language="en", analysis_state="ready")
        self.job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=2,
            difficulty="mixed", coverage="entire_course", details="Gravity.",
            language="en", concepts=[])

    def test_job_payload_includes_created_at_for_deadline_anchor(self):
        from studyai.views import _job_payload

        payload = _job_payload(self.job)
        self.assertEqual(payload["created_at"], self.job.created_at.isoformat())

    def test_quiz_jobs_run_at_interactive_priority(self):
        # Regression (quiz stuck in preparation): quiz jobs are always
        # user-waiting, so every batch bypasses the scheduler reserve
        # instead of deferring behind bucket refills.
        good = [_question("What keeps planets in orbit?")]
        service = Mock()
        service._max_completion_tokens = 65536
        first_job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=1,
            difficulty="mixed", coverage="entire_course", details="Gravity.",
            language="en", concepts=[])
        with patch("studyai.course_processing.get_service", return_value=service) as mock_get, \
                patch("studyai.course_processing.run_task", return_value={"questions": good}):
            process_quiz_job(first_job)
        first_job.refresh_from_db()
        self.job = first_job
        self.assertEqual(mock_get.call_args, (("quiz",), {"priority": 0}))
        self.assertEqual(self.job.status, "ready")

        resumed = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=2,
            difficulty="mixed", coverage="entire_course", details="Gravity.",
            language="en", concepts=[], questions=[_question("Saved?")], generated_count=1)
        with patch("studyai.course_processing.get_service", return_value=service) as mock_get2, \
                patch("studyai.course_processing.run_task", return_value={"questions": good}):
            process_quiz_job(resumed)
        self.assertEqual(mock_get2.call_args, (("quiz",), {"priority": 0}))

    def test_daily_quota_queues_instead_of_failing_resume_loop(self):
        # Regression (2026-12-17 iPhone): quota_exceeded fell through to the
        # failed branch, so "Resume generation" re-failed instantly with the
        # same quota error forever. Quota must queue with retry_at instead,
        # preserving saved questions.
        from datetime import timedelta

        saved = _question("Already saved?")
        self.job.questions = [saved]
        self.job.generated_count = 1
        self.job.save(update_fields=["questions", "generated_count"])
        service = Mock()
        service._max_completion_tokens = 65536
        err = GroqError("quota_exceeded", "daily quota exhausted", 429, retry_after=3600, rate_limit_kind="daily")
        with patch("studyai.course_processing.run_task", side_effect=err):
            process_quiz_job(self.job, service=service)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, "queued")
        self.assertEqual(self.job.generated_count, 1)
        self.assertEqual(self.job.questions, [saved])
        self.assertGreater(self.job.retry_at, self.job.updated_at + timedelta(minutes=30))

    def test_invalid_batch_refills_instead_of_failing_job(self):
        good = [_question("What keeps planets in orbit?"), _question("Why does the Moon stay near Earth?")]
        service = Mock()
        service._max_completion_tokens = 65536
        with patch("studyai.course_processing.run_task",
                   side_effect=GroqError("ungrounded_citation", "bad citation")) as mocked:
            process_quiz_job(self.job, service=service)
            self.job.refresh_from_db()
            self.assertEqual(self.job.status, "queued")
            self.assertEqual(self.job.attempts, 1)
            with patch("studyai.course_processing.run_task", return_value={"questions": good}):
                process_quiz_job(self.job, service=service)
            self.job.refresh_from_db()
            self.assertEqual(self.job.status, "ready")
            self.assertEqual(self.job.generated_count, 2)
            self.assertIsNotNone(self.job.quiz_id)
        self.assertEqual(mocked.call_count, 1)


class SmartPlanCompactTests(TestCase):
    def test_smart_plan_sends_compact_text(self):
        from studyai import views
        user = User.objects.create_user(username="smartplan", password="pass12345")
        course = Course.objects.create(
            owner=user, title="Big", content="x" * 10000, content_hash="big-hash",
            language="en", analysis_state="ready",
            analysis={"summary": "A summary of gravitation.", "concepts": [{"title": "Gravity"}]})
        captured = {}

        def fake_plan(text, language, **kwargs):
            captured["text"] = text
            return {"question_count": 12, "topics": ["Gravity"]}

        with patch("studyai.views.run_smart_plan", side_effect=fake_plan):
            count, _diff, _cov, topics, _suffix = views._smart_plan(course, "y" * 10000, "en")
        self.assertEqual(count, 12)
        self.assertLess(len(captured["text"]), 6000)
        self.assertIn("A summary of gravitation.", captured["text"])


class FinalizeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="quizfin", password="pass12345")
        self.client.force_login(self.user)
        self.course = Course.objects.create(
            owner=self.user, title="Physics", content=SOURCE,
            content_hash="fin-hash", language="en", analysis_state="ready")

    def _job(self, questions, status="processing"):
        return QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=30,
            difficulty="mixed", coverage="entire_course", details="Gravity.",
            language="en", status=status, questions=questions,
            generated_count=len(questions))

    def test_finalize_creates_quiz_from_saved_questions_and_is_idempotent(self):
        from studyai.models import Quiz
        job = self._job([_question("Q one?"), _question("Q two?")])
        res = self.client.post(f"/api/quiz/generate/{job.id}/finalize/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["status"], "ready")
        self.assertEqual(len(res.json()["questions"]), 2)
        quiz_id = res.json()["quiz_id"]
        again = self.client.post(f"/api/quiz/generate/{job.id}/finalize/", data="{}", content_type="application/json")
        self.assertEqual(again.json()["quiz_id"], quiz_id)
        self.assertEqual(Quiz.objects.filter(course=self.course).count(), 1)

    def test_finalize_without_questions_is_a_clear_error(self):
        job = self._job([])
        res = self.client.post(f"/api/quiz/generate/{job.id}/finalize/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["error"]["code"], "no_questions_ready")

    def test_worker_does_not_resurrect_finalized_job(self):
        from unittest.mock import patch as _patch
        job = self._job([_question("Q one?")])
        res = self.client.post(f"/api/quiz/generate/{job.id}/finalize/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 200, res.content)
        service = Mock()
        service._max_completion_tokens = 65536
        with _patch("studyai.course_processing.run_task") as mocked:
            process_quiz_job(job, service=service)
            mocked.assert_not_called()
        job.refresh_from_db()
        self.assertEqual(job.status, "ready")
