"""AI response-language policy (2026-12-15): the latest user message
decides the response language; explicit requests win; course language
and history never override; artifacts keep interface language.
All tests are offline (fake services capture prompts; zero AI calls).
"""
import json

from django.test import SimpleTestCase

from studyai.language_policy import (
    detect_message_language, explicit_language_request, resolve_conversation_language,
)
from studyai.workflows import run_global_tutor, run_tutor_stream

SOURCE = "Gravity keeps planets in orbit. Mass attracts mass across distance in space."


class DetectionTests(SimpleTestCase):
    def test_english_french_arabic_messages(self):
        self.assertEqual(detect_message_language("How does gravity work in this course?"), "en")
        self.assertEqual(detect_message_language("Comment fonctionne la gravité dans ce cours ?"), "fr")
        self.assertEqual(detect_message_language("كيف تعمل الجاذبية في هذا المقرر؟"), "ar")

    def test_code_only_and_short_ambiguous_are_undetected(self):
        self.assertIsNone(detect_message_language("```python\nprint('hello')\n```"))
        self.assertIsNone(detect_message_language("OK"))
        self.assertIsNone(detect_message_language("`db.posts.find()`"))
        self.assertIsNone(detect_message_language(""))

    def test_technical_terms_do_not_skew_detection(self):
        self.assertEqual(detect_message_language(
            "Explique-moi pourquoi MongoDB utilise BSON et pas du JSON classique"), "fr")

    def test_explicit_requests(self):
        self.assertEqual(explicit_language_request("Explain this concept in French please"), "fr")
        self.assertEqual(explicit_language_request("Réponds en anglais s'il te plaît"), "en")
        self.assertEqual(explicit_language_request("أجب بالعربية"), "ar")
        self.assertEqual(explicit_language_request("What is gravity?"), None)


class ResolutionMatrixTests(SimpleTestCase):
    def resolve(self, details, interface, history=None):
        return resolve_conversation_language(details, history, interface)

    def test_interface_does_not_override_message_language(self):
        self.assertEqual(self.resolve("How does gravity work?", "fr"), "en")
        self.assertEqual(self.resolve("How does gravity work?", "ar"), "en")
        self.assertEqual(self.resolve("Comment fonctionne la gravité ?", "en"), "fr")
        self.assertEqual(self.resolve("Comment fonctionne la gravité ?", "ar"), "fr")
        self.assertEqual(self.resolve("كيف تعمل الجاذبية؟", "en"), "ar")
        self.assertEqual(self.resolve("كيف تعمل الجاذبية؟", "fr"), "ar")

    def test_explicit_request_overrides_message_and_interface(self):
        self.assertEqual(self.resolve("Explain gravity in French", "en"), "fr")
        self.assertEqual(self.resolve("Explique la gravité en anglais", "fr"), "en")
        self.assertEqual(self.resolve("اشرح الجاذبية بالإنجليزية", "ar"), "en")

    def test_language_switch_within_conversation(self):
        history = [
            {"role": "user", "content": "Comment fonctionne la gravité ?"},
            {"role": "assistant", "content": "La gravité attire les masses."},
        ]
        self.assertEqual(self.resolve("And how does mass affect it?", "fr", history), "en")
        history2 = history + [
            {"role": "user", "content": "And how does mass affect it?"},
            {"role": "assistant", "content": "Mass attracts other masses."},
        ]
        self.assertEqual(self.resolve("وكيف تؤثر الكتلة عليها؟", "fr", history2), "ar")

    def test_short_message_falls_back_to_history_then_interface(self):
        history = [{"role": "user", "content": "Comment fonctionne la gravité ?"},
                   {"role": "assistant", "content": "La gravité attire."}]
        self.assertEqual(self.resolve("OK", "en", history), "fr")
        self.assertEqual(self.resolve("OK", "ar"), "ar")
        self.assertEqual(self.resolve("OK", "en"), "en")

    def test_history_assistant_language_alone_does_not_force(self):
        history = [{"role": "assistant", "content": "La gravité attire les masses."}]
        self.assertEqual(self.resolve("How does gravity work?", "en", history), "en")


class TutorPromptLanguageTests(SimpleTestCase):
    def _capture_system(self, details, interface_language, history=None):
        captured = {}

        class FakeService:
            def chat_stream(self, system, prompt, **kwargs):
                captured["system"] = system
                payload = json.dumps({
                    "answer": "Gravity attracts masses.",
                    "source_quote": "Gravity keeps planets in orbit.",
                })
                yield payload[:20]
                yield payload[20:]

        stream = run_tutor_stream(
            SOURCE, interface_language, details=details,
            history=history, service=FakeService())
        try:
            while True:
                next(stream)
        except StopIteration:
            pass
        return captured["system"]

    def test_english_question_with_french_interface_responds_english(self):
        system = self._capture_system("How does gravity work in this course?", "fr")
        self.assertIn("Respond in English.", system)

    def test_french_question_with_english_interface_responds_french(self):
        system = self._capture_system("Comment fonctionne la gravité dans ce cours ?", "en")
        self.assertIn("Respond in French.", system)

    def test_arabic_question_responds_arabic(self):
        system = self._capture_system("كيف تعمل الجاذبية في هذا المقرر؟", "en")
        self.assertIn("Respond in Arabic.", system)

    def test_explicit_english_request_inside_french_message(self):
        system = self._capture_system("Explique la gravité en anglais", "fr")
        self.assertIn("Respond in English.", system)

    def test_history_does_not_force_previous_language(self):
        history = [{"role": "user", "content": "Comment fonctionne la gravité ?"},
                   {"role": "assistant", "content": "La gravité attire les masses."}]
        system = self._capture_system("And what about mass?", "fr", history=history)
        self.assertIn("Respond in English.", system)

    def test_global_tutor_uses_same_policy(self):
        captured = {}

        class FakeService:
            def chat(self, system, prompt, **kwargs):
                captured["system"] = system
                return {"answer": "Gravity attracts masses.", "source_refs": [], "web_refs": [], "basis": "general"}

        run_global_tutor([], [], "ar", details="How does gravity work?", service=FakeService())
        self.assertIn("Respond in English.", captured["system"])
