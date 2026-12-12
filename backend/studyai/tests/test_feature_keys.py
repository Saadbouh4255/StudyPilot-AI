import hashlib
import json
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, SimpleTestCase, TestCase, override_settings

from studyai.groq import FEATURE_ENV_VARS, GroqError, GroqService, get_service
from studyai.models import Course, CourseConcept, ConceptMastery
from studyai.workflows import run_task

QUOTE = "Gravity keeps planets in orbit."
SOURCE = (
    "Gravity keeps planets in orbit. Mass attracts mass across distance. "
    "Orbits are paths shaped by gravity. Planets move faster near the Sun. "
    "Newton described universal gravitation. Einstein later refined the model. "
    "Tides come from the Moon gravity. Satellites use orbital mechanics daily. "
    "Escape velocity breaks a gravitational hold. Black holes trap even light."
)

FEATURE_KEYS = {feature: f"key-for-{feature}" for feature in FEATURE_ENV_VARS}


def make_question(i):
    return {
        "question": f"Question {i}: What does the course say about gravity topic {i}?",
        "options": [f"Option {i}A", f"Option {i}B", f"Option {i}C", f"Option {i}D"],
        "correct_index": i % 4,
        "explanation": f"Explanation {i} grounded in the course.",
        "source_quote": QUOTE,
    }


def batch(start, count):
    return {"questions": [make_question(i) for i in range(start, start + count)]}


class FeatureKeyTests(SimpleTestCase):
    def test_every_feature_uses_only_its_own_key(self):
        with override_settings(GROQ_FEATURE_KEYS=dict(FEATURE_KEYS), GROQ_API_KEY="legacy-shared", GROQ_MODEL="m"):
            for feature, expected in FEATURE_KEYS.items():
                self.assertEqual(GroqService(feature=feature).key, expected, feature)
            # No feature (and no no-feature service) ever falls back to the legacy shared key.
            self.assertEqual(GroqService().key, "")

    def test_settings_keys_match_feature_registry(self):
        self.assertEqual(set(FEATURE_ENV_VARS), set(settings.GROQ_FEATURE_KEYS))

    def test_missing_feature_key_names_its_env_var(self):
        with override_settings(GROQ_FEATURE_KEYS={"quiz": ""}, GROQ_API_KEY="legacy-shared", GROQ_MODEL="m"):
            with self.assertRaises(GroqError) as ctx:
                GroqService(feature="quiz").chat("sys", "user")
            self.assertEqual(ctx.exception.code, "missing_api_key")
            self.assertIn("GROQ_API_KEY_QUIZ_GENERATION", str(ctx.exception))

    def test_rate_limit_cooldown_isolated_per_feature(self):
        quiz = GroqService(key="q", model="m", feature="quiz")
        tutor = GroqService(key="t", model="m", feature="tutor")
        quiz._rate_error(30)
        self.assertGreater(quiz._rate_limited_until, 0)
        self.assertEqual(tutor._rate_limited_until, 0)
        self.assertIsNot(get_service("quiz"), get_service("tutor"))
        self.assertIs(get_service("quiz"), get_service("quiz"))

    def test_run_task_resolves_feature_specific_service(self):
        service = Mock()
        service.chat.return_value = {"answer": "Gravity", "source_quote": QUOTE}
        with patch("studyai.workflows.get_service", return_value=service) as mock_get:
            result = run_task("tutor", SOURCE, details="What keeps planets in orbit?")
        mock_get.assert_called_once_with("tutor")
        self.assertEqual(result["answer"], "Gravity")


class QuizBatchTests(SimpleTestCase):
    def test_generates_exact_count_in_batches_with_difficulty_and_coverage(self):
        service = Mock()
        service.chat.side_effect = [batch(0, 5), batch(5, 2)]
        result = run_task("quiz", SOURCE, service=service, question_count=7,
                          difficulty="hard", coverage="concepts", details="Focus concepts: Gravity.")
        self.assertEqual(len(result["questions"]), 7)
        self.assertEqual(len({q["question"] for q in result["questions"]}), 7)
        self.assertEqual(service.chat.call_count, 2)
        self.assertIn("exactly 5", service.chat.call_args_list[0].args[0])
        self.assertIn("exactly 2", service.chat.call_args_list[1].args[0])
        self.assertIn("HARD", service.chat.call_args_list[0].args[0])
        self.assertIn("SPECIFIC CONCEPTS", service.chat.call_args_list[0].args[0])

    def test_duplicate_questions_are_refilled(self):
        first = [make_question(i) for i in range(4)] + [make_question(0)]
        service = Mock()
        service.chat.side_effect = [{"questions": first}, batch(4, 1)]
        result = run_task("quiz", SOURCE, service=service, question_count=5)
        self.assertEqual(len(result["questions"]), 5)
        self.assertEqual(len({q["question"] for q in result["questions"]}), 5)
        self.assertEqual(service.chat.call_count, 2)
        self.assertIn("do NOT repeat", service.chat.call_args_list[1].args[0])

    def test_repeated_duplicates_fail_instead_of_padding(self):
        service = Mock()
        service.chat.return_value = batch(0, 1)
        with self.assertRaises(GroqError) as ctx:
            run_task("quiz", SOURCE, service=service, question_count=3)
        self.assertEqual(ctx.exception.code, "invalid_response")

    def test_invalid_quiz_options_rejected_before_any_call(self):
        service = Mock()
        for kwargs in ({"question_count": 51}, {"question_count": 0},
                       {"question_count": 5, "difficulty": "extreme"},
                       {"question_count": 5, "coverage": "chapter2"}):
            with self.assertRaises(ValueError):
                run_task("quiz", SOURCE, service=service, **kwargs)
        service.chat.assert_not_called()


def make_course(user):
    content_hash = hashlib.sha256(SOURCE.encode()).hexdigest()
    return Course.objects.create(
        owner=user, title="Physics", content=SOURCE, content_hash=content_hash,
        language="en", analysis={"summary": "Gravity summary", "source_quote": QUOTE,
                                  "concepts": [{"title": "Gravity", "detail": "Attraction."}]},
        analysis_state="ready", analysis_progress=1, analysis_total=1,
    )


class QuizApiTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="alice", password="pass12345")
        self.other = User.objects.create_user(username="bob", password="pass12345")
        self.course = make_course(self.user)
        self.assertTrue(self.client.login(username="alice", password="pass12345"))

    def post_json(self, path, payload):
        return self.client.post(path, data=json.dumps(payload), content_type="application/json")

    def seed_concept(self, title="Gravity"):
        concept = CourseConcept.objects.create(
            course=self.course, source_version=self.course.content_hash, stable_key="gravity-1",
            title=title, detail="Attraction between masses.", source_quote=QUOTE,
        )
        ConceptMastery.objects.create(
            user=self.user, concept=concept, category="needs_practice",
            evidence_count=3, observed_correct=1,
        )
        return concept

    def test_sync_quiz_exact_count_then_server_grading(self):
        service = Mock()
        service.chat.side_effect = [batch(0, 5)]
        with patch("studyai.views.get_service", return_value=service) as mock_get:
            res = self.post_json("/api/quiz/generate/", {
                "course_id": str(self.course.id), "question_count": 5,
                "difficulty": "easy", "coverage": "entire_course"})
        self.assertEqual(res.status_code, 200, res.content)
        data = res.json()
        self.assertEqual(len(data["questions"]), 5)
        self.assertTrue(data["quiz_id"])
        mock_get.assert_called_once_with("quiz")
        answers = [i % 4 for i in range(5)]
        graded = self.post_json("/api/quiz/submit/", {"quiz_id": data["quiz_id"], "answers": answers})
        self.assertEqual(graded.status_code, 200, graded.content)
        self.assertEqual(graded.json()["correct"], 5)
        self.assertEqual(graded.json()["total"], 5)

    def test_large_quiz_runs_as_visible_background_job(self):
        from studyai.course_processing import process_quiz_job
        from studyai.models import QuizGenerationJob

        service = Mock()
        service.chat.side_effect = [batch(0, 5), batch(5, 5)]
        with patch("studyai.views.get_service", return_value=service):
            res = self.post_json("/api/quiz/generate/", {
                "course_id": str(self.course.id), "question_count": 10,
                "difficulty": "mixed", "coverage": "entire_course"})
        self.assertEqual(res.status_code, 202, res.content)
        job_id = res.json()["job_id"]
        self.assertEqual(res.json()["generated_count"], 0)

        job = QuizGenerationJob.objects.get(id=job_id)
        process_quiz_job(job, service=service)

        status = self.client.get(f"/api/quiz/generate/{job_id}/status/")
        self.assertEqual(status.status_code, 200)
        data = status.json()
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["generated_count"], 10)
        self.assertEqual(data["requested_count"], 10)
        self.assertEqual(len(data["questions"]), 10)
        self.assertTrue(data["quiz_id"])

        other = Client()
        self.assertTrue(other.login(username="bob", password="pass12345"))
        self.assertEqual(other.get(f"/api/quiz/generate/{job_id}/status/").status_code, 404)

    def test_quiz_validation_errors(self):
        for payload in (
            {"question_count": 51}, {"question_count": 0},
            {"question_count": 5, "difficulty": "extreme"},
            {"question_count": 5, "coverage": "chapter2"},
            {"question_count": 5, "coverage": "concepts", "concepts": ["Nonexistent"]},
            {"question_count": 5, "coverage": "concepts", "concepts": []},
        ):
            res = self.post_json("/api/quiz/generate/", {"course_id": str(self.course.id), **payload})
            self.assertEqual(res.status_code, 400, (payload, res.content))

    def test_corrective_practice_endpoint(self):
        service = Mock()
        service.chat.side_effect = [batch(10, 4)]
        with patch("studyai.views.get_service", return_value=service) as mock_get:
            res = self.post_json("/api/quiz/corrective/", {
                "course_id": str(self.course.id),
                "details": "Missed question: What keeps planets in orbit? Correct answer: Gravity"})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()["questions"]), 4)
        mock_get.assert_called_once_with("corrective_practice")

    def test_shared_context_reaches_tutor_and_weak_point_quiz(self):
        self.seed_concept()
        tutor_service = Mock()
        tutor_service.chat.return_value = {"answer": "Gravity does.", "source_quote": QUOTE}
        with patch("studyai.views.get_service", return_value=tutor_service):
            res = self.post_json("/api/tutor/", {
                "course_id": str(self.course.id), "details": "Why is Gravity weak for me?"})
        self.assertEqual(res.status_code, 200, res.content)
        tutor_prompt = tutor_service.chat.call_args.args[1]
        self.assertIn("SHARED LEARNING CONTEXT", tutor_prompt)
        self.assertIn("Gravity", tutor_prompt)
        self.assertIn("needs_practice", tutor_prompt)

        quiz_service = Mock()
        quiz_service.chat.side_effect = [batch(20, 5)]
        with patch("studyai.views.get_service", return_value=quiz_service):
            res = self.post_json("/api/quiz/generate/", {
                "course_id": str(self.course.id), "question_count": 5, "coverage": "weak_points"})
        self.assertEqual(res.status_code, 200, res.content)
        quiz_prompts = "".join(
            call.args[0] + call.args[1] for call in quiz_service.chat.call_args_list
        )
        self.assertIn("weak_points", quiz_prompts)
        self.assertIn("Gravity", quiz_prompts)  # weak concept titles flow into quiz focus
