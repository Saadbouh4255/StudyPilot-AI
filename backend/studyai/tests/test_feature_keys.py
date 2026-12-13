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
    def test_every_quiz_batch_receives_the_passages_used_for_validation(self):
        source = "Gravity keeps planets in orbit.\n\nMass attracts mass across distance."

        for kind in ("quiz", "corrective_practice"):
            with self.subTest(kind=kind):
                service = Mock()
                service._max_completion_tokens = 1024  # Two questions per batch.
                counter = 0

                def reply(system, prompt, **kwargs):
                    nonlocal counter
                    import re

                    self.assertIn("[S1] Gravity keeps planets in orbit.", prompt)
                    self.assertIn("[S2] Mass attracts mass across distance.", prompt)
                    self.assertIn("Review gravity", prompt)
                    self.assertIn("Practice mass", prompt)
                    ask = int(re.search(r"exactly (\d+)", system).group(1))
                    questions = []
                    for _ in range(ask):
                        counter += 1
                        questions.append({
                            "question": f"Mass question {counter}: what attracts mass?",
                            "options": ["Mass", "Wind", "Rain", "Sound"],
                            "correct_index": 0, "explanation": "Mass attracts mass.",
                            "source_refs": ["S2"],
                        })
                    return {"questions": questions}

                service.chat.side_effect = reply
                result = run_task(
                    kind, source, service=service, question_count=5,
                    coverage="weak_points", details="Review gravity",
                    shared_context="Practice mass",
                )
                self.assertEqual(service.chat.call_count, 3)
                self.assertEqual(len(result["questions"]), 5)
                for question in result["questions"]:
                    self.assertEqual(question["source_quote"], "Mass attracts mass across distance.")
                    self.assertEqual(question["options"][question["correct_index"]], "Mass")

    def test_generates_exact_count_in_batches_with_difficulty_and_coverage(self):
        import re as _re

        counter = {"n": 0}

        def fake_chat(system, prompt, context=None, structured=True):
            ask = int(_re.search(r"exactly (\d+)", system).group(1))
            start = counter["n"]
            counter["n"] += ask
            return batch(start, ask)

        service = Mock()
        service._max_completion_tokens = 8192
        service.chat.side_effect = fake_chat
        result = run_task("quiz", SOURCE, service=service, question_count=7,
                          difficulty="hard", coverage="concepts", details="Focus concepts: Gravity.",
                          concepts=["Gravity", "Orbits"])
        self.assertEqual(len(result["questions"]), 7)
        self.assertEqual(len({q["question"] for q in result["questions"]}), 7)
        self.assertGreaterEqual(service.chat.call_count, 1)
        all_systems = " ".join(c.args[0] for c in service.chat.call_args_list)
        self.assertIn("HARD", all_systems)
        self.assertIn("SPECIFIC CONCEPTS", all_systems)
        self.assertIn("Coverage plan for this batch", all_systems)

    def test_option_shuffle_remaps_correct_and_spreads_positions(self):
        from studyai.workflows import _shuffle_options

        questions = [make_question(i) for i in range(20)]  # all correct at varying pre-shuffle slots
        for q in questions:
            q["correct_index"] = 1  # model bias: always slot 1
        expected_correct_texts = [q["options"][1] for q in questions]
        shuffled = _shuffle_options([dict(q, options=list(q["options"])) for q in questions])
        for q, expected in zip(shuffled, expected_correct_texts):
            self.assertEqual(q["options"][q["correct_index"]], expected)
        positions = {q["correct_index"] for q in shuffled}
        self.assertEqual(positions, {0, 1, 2, 3})

    def test_dynamic_batch_size_uses_model_capacity_and_context(self):
        from studyai.workflows import dynamic_quiz_batch_size

        # Small model output budget -> small batches.
        self.assertEqual(dynamic_quiz_batch_size(20, 1024, 1000), 2)
        # Large budget + large context -> cap of 10 (measured: bigger
        # single requests exceed the per-minute token bucket).
        self.assertEqual(dynamic_quiz_batch_size(20, 8192, 6000), 10)
        # Small context -> cap of 6; never asks for more than remaining.
        self.assertEqual(dynamic_quiz_batch_size(20, 8192, 500), 6)
        self.assertEqual(dynamic_quiz_batch_size(3, 8192, 6000), 3)
        self.assertEqual(dynamic_quiz_batch_size(0, 8192, 6000), 0)

    def test_rate_limit_kind_uses_lowest_remaining_ratio(self):
        service = GroqService(key="k", model="m")

        class Resp:
            headers = {
                "x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "7000",
                "x-ratelimit-reset-tokens": "5s",
                "x-ratelimit-limit-requests": "1000", "x-ratelimit-remaining-requests": "0",
                "x-ratelimit-reset-requests": "3600s",
            }

        self.assertEqual(service._rate_limit_kind(Resp()), "requests")
        self.assertEqual(service._retry_after(Resp()), 3600)

    def test_provider_message_wait_and_kind_take_priority_over_headers(self):
        service = GroqService(key="k", model="m")

        class Resp:
            headers = {
                "x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "7000",
                "x-ratelimit-reset-tokens": "5s",
                "x-ratelimit-limit-requests": "1000", "x-ratelimit-remaining-requests": "0",
                "x-ratelimit-reset-requests": "3600s",
            }

            def json(self):
                return {"error": {"message": "Rate limit reached for model 'm' on tokens per minute (TPM): Limit 8000, Used 7900, please try again in 12s"}}

        self.assertEqual(service._rate_limit_kind(Resp()), "tokens")
        self.assertEqual(service._retry_after(Resp()), 12)

    def test_rate_limit_kind_and_duration_parsing(self):
        from studyai.groq import _parse_duration

        self.assertEqual(_parse_duration("24m46s"), 1486)
        self.assertEqual(_parse_duration("142ms"), 1)
        self.assertEqual(_parse_duration("30"), 30)
        service = GroqService(key="k", model="m")

        class Resp:
            headers = {"x-ratelimit-reset-tokens": "24m46s", "x-ratelimit-limit-tokens": "8000"}

        self.assertEqual(service._rate_limit_kind(Resp()), "tokens")
        self.assertEqual(service._retry_after(Resp()), 1486)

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


class CourseContextRotationTests(SimpleTestCase):
    def test_section_index_rotates_through_long_course(self):
        from studyai.course_processing import course_context

        first = "Alpha apples orchards harvest trees fruit. " * 160
        second = "Beta boats harbors sails waves ocean. " * 160
        course = Course(title="T", content=first + second)
        a = course_context(course, "quiz", "", section_index=0)
        b = course_context(course, "quiz", "", section_index=1)
        self.assertIn("Alpha", a)
        self.assertNotIn("Beta", b[:200])
        self.assertIn("Beta", b)
        self.assertNotEqual(a, b)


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
        self.assertEqual(mock_get.call_args.args[0], "quiz")
        from studyai.models import Quiz as QuizModel

        stored = QuizModel.objects.get(id=data["quiz_id"])
        answers = [q["correct_index"] for q in stored.questions]
        graded = self.post_json("/api/quiz/submit/", {"quiz_id": data["quiz_id"], "answers": answers})
        self.assertEqual(graded.status_code, 200, graded.content)
        self.assertEqual(graded.json()["correct"], 5)
        self.assertEqual(graded.json()["total"], 5)

    def test_large_quiz_runs_as_visible_background_job(self):
        from studyai.course_processing import process_quiz_job
        from studyai.models import QuizGenerationJob

        import re as _re

        counter = {"n": 0}

        def fake_chat(system, prompt, context=None, structured=True):
            ask = int(_re.search(r"exactly (\d+)", system).group(1))
            start = counter["n"]
            counter["n"] += ask
            return batch(start, ask)

        service = Mock()
        service._max_completion_tokens = 8192
        service.chat.side_effect = fake_chat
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

    def test_quiz_generate_returns_active_job_instead_of_duplicate(self):
        from studyai.models import QuizGenerationJob

        active = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=22,
            difficulty="mixed", coverage="entire_course", language="fr", smart=True)
        with patch("studyai.views._smart_plan", side_effect=AssertionError("smart plan must not run")):
            res = self.post_json("/api/quiz/generate/", {
                "course_id": str(self.course.id), "smart": True})
        self.assertEqual(res.status_code, 202, res.content)
        self.assertEqual(res.json()["job_id"], str(active.id))
        self.assertEqual(QuizGenerationJob.objects.filter(owner=self.user, course=self.course).count(), 1)

    def test_smart_quiz_generate_resumes_cancelled_job_instead_of_duplicate(self):
        from studyai.models import QuizGenerationJob

        cancelled = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=22, generated_count=5,
            difficulty="mixed", coverage="entire_course", language="fr", smart=True,
            status="cancelled", error="Cancelled by student. Saved questions can be resumed.")
        with patch("studyai.views._smart_plan", side_effect=AssertionError("smart plan must not run")):
            res = self.post_json("/api/quiz/generate/", {
                "course_id": str(self.course.id), "smart": True})
        self.assertEqual(res.status_code, 202, res.content)
        self.assertEqual(res.json()["job_id"], str(cancelled.id))
        cancelled.refresh_from_db()
        self.assertEqual(cancelled.status, "queued")
        self.assertEqual(cancelled.generated_count, 5)
        self.assertEqual(QuizGenerationJob.objects.filter(owner=self.user, course=self.course).count(), 1)

    def test_quiz_job_rate_limits_do_not_consume_transient_retry_budget(self):
        from studyai.course_processing import process_quiz_job
        from studyai.groq import GroqError as GE
        from studyai.models import QuizGenerationJob

        job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=5,
            difficulty="easy", coverage="entire_course", language="en")
        # Many rate-limit cycles first: must reschedule, never fail, attempts stay 0.
        for _ in range(4):
            with patch("studyai.course_processing.run_task",
                       side_effect=GE("rate_limited", "slow down", 429, retry_after=10)):
                process_quiz_job(job, service=Mock())
            job.refresh_from_db()
            self.assertEqual(job.status, "queued")
            self.assertEqual(job.attempts, 0)
        # A transient network failure reschedules with attempts=1, then progress resets it.
        with patch("studyai.course_processing.run_task",
                   side_effect=GE("network_error", "unreachable", 503)):
            process_quiz_job(job, service=Mock())
        job.refresh_from_db()
        self.assertEqual((job.status, job.attempts), ("queued", 1))
        with patch("studyai.course_processing.run_task", return_value=batch(40, 5)):
            process_quiz_job(job, service=Mock())
        job.refresh_from_db()
        self.assertEqual(job.status, "ready")
        self.assertEqual(job.generated_count, 5)
        self.assertEqual(job.attempts, 0)

    def test_quiz_worker_respects_all_backoffs_and_resumes_when_due(self):
        from datetime import timedelta
        from django.core.management import call_command
        from django.utils import timezone
        from studyai.course_processing import process_quiz_job
        from studyai.groq import GroqError
        from studyai.models import QuizGenerationJob

        job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=5)
        for code in ("rate_limited", "network_error", "quota_deferred"):
            with self.subTest(code=code):
                with patch("studyai.course_processing.run_task",
                           side_effect=GroqError(code, "Wait", 429, retry_after=3600)):
                    process_quiz_job(job, service=Mock())
                with patch("studyai.management.commands.process_ai_jobs.process_quiz_job") as process:
                    call_command("process_ai_jobs", once=True)
                    process.assert_not_called()
                    job.retry_at = timezone.now() - timedelta(seconds=1)
                    job.save(update_fields=["retry_at"])
                    call_command("process_ai_jobs", once=True)
                    process.assert_called_once()
                    self.assertEqual(process.call_args.args[0].pk, job.pk)

    def test_quiz_job_cancel_during_provider_call_is_not_resurrected(self):
        from studyai.course_processing import process_quiz_job
        from studyai.groq import GroqError as GE
        from studyai.models import QuizGenerationJob

        job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=5,
            difficulty="easy", coverage="entire_course", language="en")

        def cancel_then_quota(*args, **kwargs):
            QuizGenerationJob.objects.filter(pk=job.pk).update(status="cancelled")
            raise GE("quota_deferred", "waiting", 429, retry_after=60)

        with patch("studyai.course_processing.run_task", side_effect=cancel_then_quota):
            process_quiz_job(job, service=Mock())
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")

    def test_quiz_job_duplicate_batch_retries_with_focus_then_succeeds(self):
        from studyai.course_processing import process_quiz_job
        from studyai.models import QuizGenerationJob

        job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=2,
            difficulty="easy", coverage="entire_course", language="en",
            questions=[make_question(0)], generated_count=1)
        with patch("studyai.course_processing.run_task",
                   side_effect=[{"questions": [make_question(0)]}, {"questions": [make_question(9)]}]) as mock_run:
            process_quiz_job(job, service=Mock())
        job.refresh_from_db()
        self.assertEqual(job.status, "ready")
        self.assertEqual(job.generated_count, 2)
        self.assertEqual(mock_run.call_count, 2)
        self.assertIn("Focus this batch", mock_run.call_args_list[1].kwargs["details"])

    def test_quiz_job_cancel_and_resume(self):
        from studyai.models import QuizGenerationJob

        job = QuizGenerationJob.objects.create(
            owner=self.user, course=self.course, requested_count=10,
            difficulty="easy", coverage="entire_course", language="en",
            questions=[make_question(0)], generated_count=1)
        cancelled = self.client.post(f"/api/quiz/generate/{job.id}/cancel/", data="{}", content_type="application/json")
        self.assertEqual(cancelled.status_code, 200, cancelled.content)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertTrue(cancelled.json()["resumable"])
        job.refresh_from_db()
        self.assertEqual(job.status, "cancelled")

        resumed = self.client.post(f"/api/quiz/generate/{job.id}/resume/", data="{}", content_type="application/json")
        self.assertEqual(resumed.status_code, 200, resumed.content)
        self.assertEqual(resumed.json()["status"], "queued")
        self.assertEqual(resumed.json()["generated_count"], 1)

        other = Client()
        self.assertTrue(other.login(username="bob", password="pass12345"))
        self.assertEqual(other.post(f"/api/quiz/generate/{job.id}/cancel/", data="{}", content_type="application/json").status_code, 404)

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

    def test_quiz_evidence_links_realistic_questions_to_concepts(self):
        # Realistic (non-verbatim-title) question wording must still produce
        # server-graded mastery evidence for the matching DNA concept.
        self.seed_concept("Variables")
        question = {
            "question": "Pourquoi ne doit-on pas utiliser 'if' comme nom de variable en Python ?",
            "options": ["Parce que les mots-clés sont réservés", "Parce que c'est trop court",
                        "Parce qu'une variable commence par un chiffre", "Aucune raison"],
            "correct_index": 0,
            "explanation": "Les variables ne peuvent pas porter le nom d'un mot-clé réservé comme if.",
            "source_quote": QUOTE,
        }
        from studyai.models import Quiz

        quiz = Quiz.objects.create(course=self.course, questions=[question])
        graded = self.post_json("/api/quiz/submit/", {"quiz_id": str(quiz.id), "answers": [1]})
        self.assertEqual(graded.status_code, 200, graded.content)
        self.assertGreaterEqual(graded.json()["evidence"]["created_evidence"], 1)
        dna = self.client.get(f"/api/courses/{self.course.id}/knowledge-dna/").json()
        gravity = [c for c in dna["concepts"] if c["title"] == "Variables"][0]
        self.assertGreaterEqual(gravity["mastery"]["evidence_count"], 1)
        self.assertEqual(gravity["mastery"]["observed_correct"], 0)

    def test_corrective_practice_endpoint(self):
        service = Mock()
        service.chat.side_effect = [batch(10, 4)]
        with patch("studyai.views.get_service", return_value=service) as mock_get:
            res = self.post_json("/api/quiz/corrective/", {
                "course_id": str(self.course.id),
                "details": "Missed question: What keeps planets in orbit? Correct answer: Gravity"})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(len(res.json()["questions"]), 4)
        self.assertEqual(mock_get.call_args.args[0], "corrective_practice")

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
