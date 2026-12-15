import json
from io import BytesIO
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from pypdf import PdfReader, PdfWriter

from studyai.models import Course, LearningActivity, Quiz, QuizAttempt, TutorMessage
from studyai.premium import statistics


ANALYSIS = {
    "summary": "Gravity keeps planets in orbit around the Sun.",
    "source_quote": "Gravity keeps planets in orbit",
    "concepts": [{"title": "Gravity", "detail": "Gravity is important.",
                  "source_quote": "Gravity keeps planets in orbit"}],
    "revision_notes": [{"title": "Orbit", "detail": "Revise gravity and orbit.",
                        "source_quote": "Gravity keeps planets in orbit"}],
    "key_definitions": [{"term": "Gravity", "definition": "Attraction between masses.",
                         "source_quote": "Gravity keeps planets in orbit"}],
}
QUESTIONS = [{"question": "What keeps planets in orbit?", "options": ["Gravity", "Wind", "Rain", "Sound"],
              "correct_index": 0, "explanation": "Gravity keeps them in orbit.",
              "source_quote": "Gravity keeps planets in orbit"}]


class PremiumTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="student", password="goodpassword123")
        self.other = User.objects.create_user(username="other", password="goodpassword123")
        self.client.force_login(self.user)

    def post(self, url, data):
        return self.client.post(url, data=json.dumps(data), content_type="application/json")

    def create_course(self, user=None, title="Physics"):
        return Course.objects.create(owner=user or self.user, title=title,
                                     content="Gravity keeps planets in orbit around the Sun.", analysis=ANALYSIS)

    def test_registration_login_csrf_and_account_boundary(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post("/api/auth/register/", {}).status_code, 403)
        csrf = client.get("/api/auth/csrf/")
        token = csrf.cookies["csrftoken"].value
        register = client.post("/api/auth/register/", data=json.dumps({
            "username": "fresh_student", "password": "long-good-password123",
        }), content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(register.status_code, 201)
        self.assertFalse(register.json()["onboarded"])
        client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(client.get("/api/dashboard/").status_code, 401)
        self.assertEqual(client.post("/api/auth/login/", data=json.dumps({
            "username": "fresh_student", "password": "wrong",
        }), content_type="application/json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).status_code, 401)
        self.assertEqual(client.post("/api/auth/login/", data=json.dumps({
            "username": "fresh_student", "password": "long-good-password123",
        }), content_type="application/json", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).status_code, 200)
        self.assertEqual(client.get("/api/auth/me/").json()["username"], "fresh_student")

    def test_me_anonymous_returns_200_not_401(self):
        # Boot probe while signed out must not surface as a console 401.
        response = Client().get("/api/auth/me/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["authenticated"])

    def test_first_login_onboarding_personalizes_dashboard_and_ai_language(self):
        self.assertEqual(self.client.get("/api/auth/me/").json()["onboarded"], False)
        self.assertEqual(self.post("/api/onboarding/", {
            "goals": "Pass my science exam", "language": "fr",
            "subjects": ["Science", "Mathematics"], "study_minutes": 45,
        }).status_code, 200)
        dashboard = self.client.get("/api/dashboard/").json()
        self.assertEqual(dashboard["profile"]["goals"], "Pass my science exam")
        self.assertEqual(dashboard["profile"]["study_minutes"], 45)
        course = self.create_course()
        with patch("studyai.views.run_task", return_value={"answer": "La gravité.", "source_quote":
                                                             "Gravity keeps planets in orbit"}) as task:
            self.post("/api/tutor/", {"course_id": str(course.id), "details": "Pourquoi?"})
            self.assertEqual(task.call_args.args[2], "fr")
        self.assertEqual(TutorMessage.objects.count(), 1)

    def test_onboarding_validates_preferences(self):
        for values in (
            {"goals": "", "language": "en", "subjects": [], "study_minutes": 30},
            {"goals": "Learn", "language": "xx", "subjects": [], "study_minutes": 30},
            {"goals": "Learn", "language": "en", "subjects": [], "study_minutes": 0},
            {"goals": "Learn", "language": "en", "subjects": "not a list", "study_minutes": 30},
        ):
            self.assertEqual(self.post("/api/onboarding/", values).status_code, 400)
        self.assertFalse(self.client.get("/api/auth/me/").json()["onboarded"])

    def test_real_rewards_idempotence_streak_and_milestones(self):
        with patch("studyai.views.run_task", return_value=ANALYSIS):
            created = self.post("/api/courses/analyze/", {
                "title": "Physics", "course_text": "Gravity keeps planets in orbit around the Sun.",
            })
            self.assertEqual(created.status_code, 200)
            duplicate = self.post("/api/courses/analyze/", {
                "title": "Another name", "course_text": "Gravity keeps planets in orbit around the Sun.",
            })
        self.assertTrue(duplicate.json()["already_exists"])
        self.assertEqual(Course.objects.filter(owner=self.user).count(), 1)
        self.assertEqual(statistics(self.user)["xp"], 20)
        course = Course.objects.get(pk=created.json()["course_id"])
        self.assertEqual(course.title, "Physics")
        quiz = Quiz.objects.create(course=course, questions=QUESTIONS)
        first = self.post("/api/quiz/submit/", {"quiz_id": str(quiz.id), "answers": [0]}).json()
        second = self.post("/api/quiz/submit/", {"quiz_id": str(quiz.id), "answers": [1]}).json()
        self.assertEqual(first["correct"], 1)
        self.assertTrue(second["already_submitted"])
        self.assertEqual(second["answers"], [0])
        self.assertEqual(statistics(self.user)["xp"], 70)
        self.assertEqual(statistics(self.user)["streak"], 1)
        self.assertIn("perfect_quiz", [b["id"] for b in statistics(self.user)["badges"]])
        for _ in range(4):
            another = Quiz.objects.create(course=course, questions=QUESTIONS)
            self.post("/api/quiz/submit/", {"quiz_id": str(another.id), "answers": [1]})
        self.assertIn("five_quizzes", [b["id"] for b in statistics(self.user)["badges"]])
        self.assertEqual(QuizAttempt.objects.filter(user=self.user).count(), 5)
        self.assertEqual(LearningActivity.objects.filter(user=self.user).count(), 6)

    def test_search_all_categories_relevance_and_owner_isolation(self):
        course = self.create_course(title="Gravity Academy")
        Quiz.objects.create(course=course, questions=QUESTIONS)
        TutorMessage.objects.create(course=course, user=self.user, question="Explain gravity",
                                    answer="Gravity is a force", source_quote=ANALYSIS["source_quote"])
        self.create_course(user=self.other, title="Private gravity diary")
        result = self.client.get("/api/search/?q=gravity")
        self.assertEqual(result.status_code, 200)
        categories = {item["type"] for item in result.json()["results"]}
        self.assertEqual(categories, {"course", "summary", "notes", "quiz", "conversation"})
        self.assertEqual(result.json()["results"][0]["type"], "course")
        self.assertTrue(all("Private" not in item["title"] for item in result.json()["results"]))
        self.assertEqual(self.client.get("/api/search/?q=x").status_code, 400)

    def test_generate_quiz_and_conversation_persist_without_cross_user_access(self):
        course = self.create_course()
        with patch("studyai.views.run_task", return_value={"questions": QUESTIONS}):
            response = self.post("/api/quiz/generate/", {"course_id": str(course.id)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(course.quizzes.count(), 1)
        self.assertNotIn("correct_index", response.json()["questions"][0])
        listed = self.client.get("/api/courses/").json()["courses"][0]["quizzes"][0]["questions"][0]
        self.assertNotIn("explanation", listed)
        self.assertEqual(statistics(self.user)["xp"], 0)  # AI generation alone earns no XP
        foreign_course = self.create_course(user=self.other)
        self.assertEqual(self.post("/api/quiz/generate/", {"course_id": str(foreign_course.id)}).status_code, 400)
        self.assertEqual(self.post("/api/quiz/submit/", {"quiz_id": "invalid", "answers": [0]}).status_code, 404)
        self.assertEqual(self.post("/api/quiz/submit/", {"quiz_id": response.json()["quiz_id"],
                                                         "answers": [9]}).status_code, 400)

    def test_pdf_exports_are_downloadable_and_scoped(self):
        course = self.create_course()
        quiz = Quiz.objects.create(course=course, questions=QUESTIONS)
        self.post("/api/quiz/submit/", {"quiz_id": str(quiz.id), "answers": [1]})
        for kind in ("summary", "notes", "quiz", "results", "analytics"):
            with self.subTest(kind=kind):
                args = f"?type={kind}&course_id={course.id}" if kind in ("summary", "notes", "quiz") else f"?type={kind}"
                response = self.client.get("/api/export/" + args)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], "application/pdf")
                self.assertIn("attachment;", response["Content-Disposition"])
                self.assertTrue(response.content.startswith(b"%PDF"))
                pages = PdfReader(BytesIO(response.content)).pages
                self.assertGreaterEqual(len(pages), 1)
                self.assertIn("StudyPilot", pages[0].extract_text())
        foreign_course = self.create_course(user=self.other)
        self.assertEqual(self.client.get(f"/api/export/?type=summary&course_id={foreign_course.id}").status_code, 404)
        self.assertEqual(self.client.get("/api/export/?type=bogus").status_code, 400)

    def test_arabic_export_uses_unicode_font(self):
        course = self.create_course(title="علوم")
        course.analysis = {**ANALYSIS, "summary": "تدور الكواكب حول الشمس."}
        course.save()
        self.post("/api/onboarding/", {"goals": "التعلم", "language": "ar", "subjects": ["Science"], "study_minutes": 30})
        response = self.client.get(f"/api/export/?type=summary&course_id={course.id}")
        self.assertEqual(response.status_code, 200)
        self.assertGreater(len(response.content), 1000)

    @patch("studyai.views.get_service")
    def test_complete_pdf_to_quiz_tutor_search_and_export_journey(self, service):
        """Exercise every AI endpoint using validated mocked Groq responses, without quota."""
        source = "Gravity keeps planets in orbit around the Sun."
        evidence = "Gravity keeps planets in orbit"
        guidance = {"items": [{"title": "Gravity", "detail": "Review gravity.", "source_quote": evidence}]}
        service.return_value.chat.side_effect = [
            json.loads(json.dumps(ANALYSIS)),
            {"questions": json.loads(json.dumps(QUESTIONS))},
            {"explanation": "Gravity is the answer.", "source_quote": evidence},
            guidance, guidance,
            {"answer": "Gravity.", "source_quote": evidence},
            guidance, guidance,
        ]
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        pdf = BytesIO()
        writer.write(pdf)
        with patch("studyai.views.PdfReader") as reader:
            reader.return_value.pages = [type("Page", (), {"extract_text": lambda self: source})()]
            analyzed = self.client.post("/api/courses/analyze/", {
                "file": SimpleUploadedFile("physics.pdf", pdf.getvalue(), content_type="application/pdf"),
            })
        self.assertEqual(analyzed.status_code, 200)
        course_id = analyzed.json()["course_id"]
        generated = self.post("/api/quiz/generate/", {"course_id": course_id})
        self.assertEqual(generated.status_code, 200)
        self.assertNotIn("correct_index", generated.json()["questions"][0])
        submitted = self.post("/api/quiz/submit/", {"quiz_id": generated.json()["quiz_id"], "answers": [0]})
        self.assertEqual(submitted.json()["correct"], 1)
        for endpoint, details in (
            ("quiz/explain/", "Why gravity?"), ("weaknesses/", "Quiz result: 1/1"),
            ("study-plan/", "Quiz result: 1/1"), ("tutor/", "What causes orbits?"),
            ("follow-ups/", "Suggest more questions"), ("recommendations/", "Progress 1/1"),
        ):
            response = self.post(f"/api/{endpoint}", {"course_id": course_id, "details": details})
            self.assertEqual(response.status_code, 200, endpoint)
        self.assertEqual(service.return_value.chat.call_count, 8)
        self.assertEqual(TutorMessage.objects.filter(user=self.user).count(), 1)
        self.assertEqual(statistics(self.user)["xp"], 70)
        self.assertTrue(self.client.get("/api/search/?q=gravity").json()["results"])
        for kind in ("summary", "notes", "quiz", "results", "analytics"):
            args = f"&course_id={course_id}" if kind in ("summary", "notes", "quiz") else ""
            self.assertEqual(self.client.get(f"/api/export/?type={kind}{args}").status_code, 200)
