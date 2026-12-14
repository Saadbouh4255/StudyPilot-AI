import json
from io import BytesIO
from unittest.mock import patch

from django.test import TestCase
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from pypdf import PdfWriter

from studyai.groq import GroqError
from studyai.models import Course


class ApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="student", password="long-test-pass123")
        self.client.force_login(self.user)

    def post_json(self, path, data):
        return self.client.post(path, data=json.dumps(data), content_type="application/json")

    @patch("studyai.views.get_service")
    def test_analysis_persists_source_and_tutor_receives_it(self, service):
        with patch("studyai.views.run_task") as task:
            task.side_effect = [
                {"summary": "Orbit", "source_quote": "Earth"},
                {"answer": "Earth orbits Sun.", "source_quote": "Earth"},
            ]
            result = self.post_json("/api/courses/analyze/", {"course_text": "Earth orbits Sun.", "language": "fr"})
            self.assertEqual(result.status_code, 200)
            course_id = result.json()["course_id"]
            self.assertEqual(Course.objects.get(pk=course_id).content, "Earth orbits Sun.")
            self.post_json("/api/tutor/", {"course_id": course_id, "course_text": "FAKE",
                                           "details": "Explain", "language": "ar"})
            self.assertEqual(task.call_args.args, ("tutor", "Earth orbits Sun.", "ar"))

    @patch("studyai.views.get_service")
    def test_errors_are_safe_and_no_fake_fallback(self, service):
        service.return_value.demo_mode = True
        self.assertEqual(self.client.get("/api/status/").json()["mode"], "demonstration")
        with patch("studyai.views.run_task", side_effect=GroqError("invalid_api_key", "Authentication failed", 503)):
            result = self.post_json("/api/courses/analyze/", {"course_text": "Some course text"})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()["error"]["code"], "invalid_api_key")
        self.assertEqual(Course.objects.count(), 0)
        self.assertEqual(self.post_json("/api/quiz/generate/", {"course_text": "Fake"}).status_code, 400)

    @patch("studyai.views.get_service")
    def test_status_live_when_any_router_candidate_is_configured(self, service):
        # Regression: AIRouter has no demo_mode; status() used to mark
        # every feature unconfigured (demonstration mode) whenever the
        # Groq feature key was missing, even with Gemini/OpenRouter set.
        from types import SimpleNamespace

        service.return_value = SimpleNamespace(candidates=[
            SimpleNamespace(demo_mode=True),          # Groq candidate: no key
            SimpleNamespace(key="gemini-key"),        # Gemini candidate: configured
        ])
        body = self.client.get("/api/status/").json()
        self.assertEqual(body["mode"], "live")
        self.assertTrue(all(body["features"].values()))

    def test_models_list_endpoint_for_external_checkers(self):
        # External OpenAI-compatible checkers probe /v1/models on this port;
        # it must answer 200 with the configured model(s), without a provider call.
        result = self.client.get("/v1/models")
        self.assertEqual(result.status_code, 200)
        data = result.json()
        self.assertEqual(data["object"], "list")
        self.assertTrue(data["data"])
        self.assertTrue(all(item["object"] == "model" and item["id"] for item in data["data"]))

    def test_bad_inputs(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/health/").status_code, 200)
        self.assertEqual(self.post_json("/api/tutor/", {"course_id": "nope"}).status_code, 400)
        self.assertEqual(self.post_json("/api/courses/analyze/", {"course_text": ""}).status_code, 400)
        self.assertEqual(self.client.post("/api/courses/analyze/", {"file": "not a pdf"}).status_code, 400)

    @patch("studyai.views.get_service")
    def test_rate_limit_response_exposes_only_safe_cooldown(self, service):
        with patch("studyai.views.run_task", side_effect=GroqError(
            "rate_limited", "Groq is rate limited. Please retry in about 47 seconds.", 429, retry_after=47,
        )):
            result = self.post_json("/api/courses/analyze/", {"course_text": "A course"})
        self.assertEqual(result.status_code, 429)
        self.assertEqual(result.json()["error"]["retry_after"], 47)
        self.assertEqual(result["Retry-After"], "47")
        self.assertEqual(Course.objects.count(), 0)

    def test_long_course_is_saved_and_queued_without_truncation_or_provider_call(self):
        text = "Long course. " * 1000
        with patch("studyai.views.get_service") as service:
            result = self.post_json("/api/courses/analyze/", {
                "course_text": text,
            })
        self.assertEqual(result.status_code, 202)
        self.assertEqual(result.json()["status"], "queued")
        self.assertGreater(result.json()["total"], 1)
        self.assertEqual(Course.objects.get(pk=result.json()["course_id"]).content, text)
        service.assert_not_called()

    @patch("studyai.views.get_service")
    def test_pdf_text_extraction_used_as_source(self, service):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        pdf = BytesIO()
        writer.write(pdf)
        with patch("studyai.views.PdfReader") as reader, patch("studyai.views.run_task") as task:
            reader.return_value.pages = [type("Page", (), {"extract_text": lambda self: "Real PDF course"})()]
            task.return_value = {"summary": "Course"}
            result = self.client.post("/api/courses/analyze/", {
                "file": SimpleUploadedFile("course.pdf", pdf.getvalue(), content_type="application/pdf")
            })
        self.assertEqual(result.status_code, 200)
        self.assertEqual(task.call_args.args[:2], ("analysis", "Real PDF course"))

    @patch("studyai.views.get_service")
    def test_pdf_analysis_keeps_only_exact_extracted_quotes(self, service):
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        pdf = BytesIO()
        writer.write(pdf)
        extracted = "Gravity keeps\nplanets in orbit."
        service.return_value.chat.return_value = {
            "summary": "Gravity explains orbits.",
            "source_quote": "Gravity keeps planets in orbit.",
            "concepts": [{"title": "Gravity", "detail": "Attraction",
                          "source_quote": "Gravity keeps planets in orbit."}],
            "revision_notes": [{"title": "Orbit", "detail": "Remember gravity",
                                "source_quote": "Gravity keeps planets in orbit."}],
        }
        with patch("studyai.views.PdfReader") as reader:
            reader.return_value.pages = [type("Page", (), {"extract_text": lambda self: extracted})()]
            response = self.client.post("/api/courses/analyze/", {
                "file": SimpleUploadedFile("lesson.pdf", pdf.getvalue(), content_type="application/pdf")
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source_quote"], extracted)
        self.assertEqual(Course.objects.get(pk=response.json()["course_id"]).analysis["source_quote"], extracted)
