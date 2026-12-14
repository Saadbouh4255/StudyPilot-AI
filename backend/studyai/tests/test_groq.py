import json
from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase, override_settings

from studyai.ai_scheduler import get_scheduler
from studyai.groq import GroqError, GroqService
from studyai.workflows import run_task

SOURCE = "The Earth orbits the Sun. One orbit takes approximately 365 days."
QUOTE = "The Earth orbits the Sun."


def response(data=None, status=200, headers=None):
    result = Mock()
    result.status_code = status
    result.ok = status < 400
    result.headers = headers or {}
    result.json.return_value = data
    return result


def completion(result, *, finish="stop"):
    return response({"choices": [{"message": {"content": json.dumps(result)}, "finish_reason": finish}]})


class GroqServiceTests(SimpleTestCase):
    def setUp(self):
        get_scheduler().reset()

    def make_service(self, *responses):
        session = Mock()
        session.request.side_effect = responses
        service = GroqService(key="test-secret", model="test-model", session=session, sleep=lambda _: None)
        return service, session

    def test_real_prompt_without_catalog_or_json_probe_and_user_conversation(self):
        service, session = self.make_service(
            completion({"answer": "hello"}),
            completion({"answer": "again"}),
        )
        result = service.chat("System", "Question", context=[{"role": "user", "content": "Earlier"}])
        self.assertEqual(result["answer"], "hello")
        self.assertEqual(service.chat("System", "Again")["answer"], "again")
        self.assertEqual(session.request.call_count, 2)
        request = session.request.call_args_list[0]
        self.assertEqual(request.args[0], "POST")
        self.assertTrue(request.args[1].endswith("/chat/completions"))
        self.assertEqual(request.kwargs["json"]["messages"][1]["content"], "Earlier")
        self.assertEqual(request.kwargs["json"]["model"], "test-model")
        self.assertEqual(request.kwargs["timeout"], (5, 30))
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer test-secret")

    def test_invalid_model_and_unsupported_json(self):
        service, _ = self.make_service(response({"data": [{"id": "different"}]}))
        with self.assertRaises(GroqError) as context:
            service.verify_model()
        self.assertEqual(context.exception.code, "unsupported_model")
        service, _ = self.make_service(
            response({"data": [{"id": "test-model"}]}),
            response(status=400),
        )
        with self.assertRaises(GroqError) as context:
            service.verify_model(structured=True)
        self.assertEqual(context.exception.code, "unsupported_model")

    def test_rate_limit_stops_immediately_and_catalog_timeout_is_bounded(self):
        service, session = self.make_service(
            response(status=429, headers={"Retry-After": "0"}),
            response({"data": [{"id": "test-model"}]}),
        )
        with self.assertRaises(GroqError) as context:
            service.verify_model()
        self.assertEqual(context.exception.code, "rate_limited")
        self.assertEqual(session.request.call_count, 1)
        get_scheduler().reset()
        service, _ = self.make_service(requests.Timeout(), requests.Timeout(), requests.Timeout())
        with self.assertRaises(GroqError) as context:
            service.verify_model()
        self.assertEqual(context.exception.code, "timeout")

    def test_long_provider_cooldown_waits_then_retries_the_catalog_request(self):
        limited = response(status=429, headers={"Retry-After": "47"})
        service, session = self.make_service(
            limited, response({"data": [{"id": "test-model"}]}))
        service.verify_model()
        self.assertEqual(session.request.call_count, 2)
        self.assertEqual(service._retry_after(limited), 47)
        # Verified state is cached: a second verification makes no HTTP call.
        service.verify_model()
        self.assertEqual(session.request.call_count, 2)

    def test_oversized_request_is_compacted_before_http_for_allam(self):
        service, session = self.make_service(completion({"answer": "ok"}))
        service.model = "allam-2-7b"
        with patch.object(service, "_model_chain", return_value=["allam-2-7b"]):
            result = service.chat("System", "x" * 30000, structured=False)
        self.assertIn("ok", result)
        self.assertEqual(session.request.call_count, 1)
        sent = session.request.call_args.kwargs["json"]
        self.assertLess(len(sent["messages"][1]["content"]), 30000)
        self.assertGreaterEqual(sent["max_tokens"], 512)
        self.assertLessEqual(sent["max_tokens"], 4096)

    def test_completion_budget_is_capped_to_remaining_context_window(self):
        service, session = self.make_service(completion({"answer": "ok"}))
        service.model = "allam-2-7b"
        result = service.chat("System", "y" * 6000, structured=False)
        self.assertIn("ok", result)
        sent = session.request.call_args.kwargs["json"]
        self.assertLess(sent["max_tokens"], 1800)
        self.assertLessEqual(sent["max_tokens"], 4096)

    def test_context_length_400_is_distinguished_from_rate_limit(self):
        limited = response(
            {"error": {"code": "context_length_exceeded",
                       "message": "This model's maximum context length is 4096 tokens."}},
            status=400)
        service, session = self.make_service(limited)
        with self.assertRaises(GroqError) as context:
            service.chat("System", "hello")
        self.assertEqual(context.exception.code, "context_too_large")
        self.assertNotIn("maximum context length is 4096", str(context.exception))
        self.assertEqual(session.request.call_count, 1)

    def test_smaller_fallback_model_receives_compacted_prompt_not_the_oversized_one(self):
        passages = "\n\n".join(
            f"[S{i}] {'gravity orbit planet mass attraction ' * 30}" for i in range(1, 21))
        prompt = f"COURSE SOURCE:\n{passages}\nSTUDENT QUESTION TAIL"
        service, session = self.make_service(completion({"answer": "ok"}))
        service.model = "allam-2-7b"
        with patch.object(service, "_model_chain", return_value=["allam-2-7b"]):
            service.chat("System", prompt, structured=False)
        sent = session.request.call_args.kwargs["json"]
        sent_text = sent["messages"][1]["content"]
        self.assertLess(len(sent_text), len(prompt))
        self.assertIn("STUDENT QUESTION TAIL", sent_text)
        self.assertGreaterEqual(sent["max_tokens"], 512)
        self.assertLessEqual(sent["max_tokens"], 4096)

    @override_settings(GROQ_FEATURE_FALLBACK_MODELS={"weaknesses": ["openai/gpt-oss-20b"]})
    def test_fallback_transition_recalculates_budget_for_the_next_model(self):
        passages = "\n\n".join(
            f"[S{i}] {'gravity orbit planet mass attraction ' * 30}" for i in range(1, 21))
        prompt = f"COURSE SOURCE:\n{passages}\nSTUDENT QUESTION TAIL"
        context_error = response(
            {"error": {"message": "context_length_exceeded: maximum context length is 4096 tokens"}},
            status=400)
        service, session = self.make_service(context_error, completion({"answer": "fallback ok"}))
        service.model = "allam-2-7b"
        service.feature = "weaknesses"
        with patch.object(service, "_model_chain", return_value=["allam-2-7b", "openai/gpt-oss-20b"]):
            result = service.chat("System", prompt, structured=False)
        self.assertIn("fallback ok", result)
        first, second = [call.kwargs["json"] for call in session.request.call_args_list]
        self.assertEqual(first["model"], "allam-2-7b")
        self.assertEqual(second["model"], "openai/gpt-oss-20b")
        # The fallback receives its own recalculated (uncompacted) request.
        self.assertGreater(len(second["messages"][1]["content"]), len(first["messages"][1]["content"]))
        self.assertGreater(second["max_tokens"], first["max_tokens"])

    def test_request_layer_rejects_oversized_payload_before_http(self):
        session = Mock()
        service = GroqService(key="k", model="allam-2-7b", session=session, sleep=lambda _: None)
        with patch.object(service, "_model_chain", return_value=["allam-2-7b"]):
            with self.assertRaises(GroqError) as context:
                service._request("POST", "chat/completions", payload={
                    "model": "allam-2-7b", "max_tokens": 1800,
                    "messages": [{"role": "user", "content": "z" * 30000}],
                })
        self.assertEqual(context.exception.code, "context_too_large")
        session.request.assert_not_called()

    def test_fenced_or_prefaced_json_is_recovered_without_another_request(self):
        for content in (
            '```json\n{"answer": "recovered"}\n```',
            'Here is the result: {"answer": "recovered"}',
        ):
            with self.subTest(content=content[:12]):
                raw = response({"choices": [{"message": {"content": content}, "finish_reason": "stop"}]})
                service, session = self.make_service(raw)
                self.assertEqual(service.chat("System", "hello"), {"answer": "recovered"})
                self.assertEqual(session.request.call_count, 1)

    def test_truncated_json_is_still_rejected(self):
        raw = response({"choices": [{"message": {"content": '{"answer": "cut off'}, "finish_reason": "stop"}]})
        service, _ = self.make_service(raw)
        with self.assertRaises(GroqError) as context:
            service.chat("System", "hello")
        self.assertEqual(context.exception.code, "invalid_json")

    def test_429_waits_for_retry_after_and_retries_same_request_once(self):
        service, session = self.make_service(
            response(status=429, headers={"Retry-After": "2"}),
            completion({"answer": "ok"}),
        )
        service.sleep = Mock()
        result = service.chat("System", "hello", structured=False)
        self.assertIn("ok", result)
        self.assertEqual(session.request.call_count, 2)
        service.sleep.assert_called_once_with(2.0)

    def test_stream_429_waits_and_retries_before_first_token(self):
        payload = json.dumps({"answer": "streamed"})
        ok_stream = Mock(status_code=200, ok=True, headers={})
        ok_stream.iter_lines.return_value = [
            f'data: {json.dumps({"choices": [{"delta": {"content": payload}, "finish_reason": None}]})}',
            'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}',
            "data: [DONE]",
        ]
        limited = response(status=429, headers={"Retry-After": "2"})
        session = Mock()
        session.post.side_effect = [limited, ok_stream]
        service = GroqService(key="k", model="allam-2-7b", session=session)
        service.sleep = Mock()
        with patch.object(service, "_model_chain", return_value=["allam-2-7b"]), \
                patch.object(service, "_cooldown_block", return_value=0):
            pieces = list(service.chat_stream("System", "hello"))
        self.assertIn("streamed", "".join(pieces))
        self.assertEqual(session.post.call_count, 2)
        service.sleep.assert_called_once_with(2.0)

    def test_cooldown_also_blocks_smaller_requests_and_other_feature_keys(self):
        service, session = self.make_service(response({"data": [{"id": "test-model"}]}))
        # A 429 on a large request arms a long cooldown sized for that request.
        service._rate_error(600, "tokens", model="test-model", est=5000)
        self.assertGreater(service._cooldown_block("test-model", 5000), 0)
        self.assertGreater(service._cooldown_block("test-model", 4000), 0)
        self.assertGreater(service._cooldown_block("test-model", 2600), 0)
        self.assertGreater(service._cooldown_block("test-model", 1000), 0)
        other = GroqService(key="other-key", model="test-model", feature="quiz", session=session)
        with self.assertRaises(GroqError) as context:
            other.chat("System", "Small")
        self.assertEqual(context.exception.code, "rate_limited")
        self.assertEqual(session.request.call_count, 0)

    def test_rate_limit_message_can_supply_cooldown_without_leaking_provider_text(self):
        limited = response({"error": {"message": "Account details: Please try again in 2.4s."}}, status=429)
        service, session = self.make_service(limited, response({"data": [{"id": "test-model"}]}))
        # The 429 wait is honored and the catalog request then succeeds;
        # provider message text never reaches callers.
        service.verify_model()
        self.assertEqual(session.request.call_count, 2)
        self.assertEqual(service._retry_after(limited), 3)
        limited.json.return_value["error"]["message"] = "Please try again in 1m20s."
        self.assertEqual(service._retry_after(limited), 80)

    def test_truncated_completion_retries_within_model_limit(self):
        service, session = self.make_service(
            completion({"partial": True}, finish="length"),
            completion({"answer": "complete"}),
        )
        self.assertIn("complete", service.chat("System", "Question", structured=False))
        budgets = [call.kwargs["json"]["max_tokens"] for call in session.request.call_args_list]
        self.assertEqual(budgets, [1800, 3600])

    def test_truncation_at_model_limit_is_clear_and_bounded(self):
        service, session = self.make_service(
            completion({"partial": True}, finish="length"),
            completion({"partial": True}, finish="length"),
        )
        service._state("test-model")["max_tokens"] = 2200
        with self.assertRaises(GroqError) as context:
            service.chat("System", "Question", structured=False)
        self.assertEqual(context.exception.code, "response_truncated")
        self.assertIn("shorter course", str(context.exception))
        self.assertEqual(session.request.call_count, 2)

    def test_provider_restriction_and_malformed_choice_are_not_retried(self):
        for answer, code in (
            (completion({}, finish="content_filter"), "provider_restricted"),
            (response({"choices": []}), "invalid_response"),
        ):
            service, session = self.make_service(answer)
            with self.assertRaises(GroqError) as context:
                service.chat("System", "Question", structured=False)
            self.assertEqual(context.exception.code, code)
            self.assertEqual(session.request.call_count, 1)

    def test_empty_answer_retries_once_then_raises_clear_error(self):
        empty = response({"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]})
        service, session = self.make_service(empty, empty)
        with self.assertRaises(GroqError) as context:
            service.chat("System", "Question", structured=False)
        self.assertEqual(context.exception.code, "empty_response")
        self.assertEqual(session.request.call_count, 2)

    def test_invalid_key_quota_network_and_malformed_response(self):
        for status, code in ((401, "invalid_api_key"), (402, "quota_exceeded"), (403, "provider_restricted")):
            service, _ = self.make_service(response(status=status))
            with self.assertRaises(GroqError) as context:
                service.verify_model()
            self.assertEqual(context.exception.code, code)
        service, _ = self.make_service(*[requests.ConnectionError()] * 3)
        with self.assertRaises(GroqError) as context:
            service.verify_model()
        self.assertEqual(context.exception.code, "network_error")
        service, _ = self.make_service(response({"data": [{"id": "test-model"}]}), completion({"ready": True}))
        service.verify_model(structured=True)
        bad = completion({})
        bad.json.return_value["choices"][0]["message"]["content"] = "not json"
        service.session.request.side_effect = [bad]
        with self.assertRaises(GroqError) as context:
            service.chat("system", "prompt")
        self.assertEqual(context.exception.code, "invalid_json")

    def test_missing_key_is_demonstration_not_fake_completion(self):
        service = GroqService(key="", model="test-model")
        self.assertTrue(service.demo_mode)
        with self.assertRaises(GroqError) as context:
            service.chat("system", "hello")
        self.assertEqual(context.exception.code, "missing_api_key")
        with self.assertRaises(GroqError) as context:
            GroqService(key="test-secret", model="").verify_model()
        self.assertEqual(context.exception.code, "missing_model")

    @override_settings(GROQ_FEATURE_FALLBACK_MODELS={"quiz": ["fallback", "third"]})
    def test_nested_fallback_truncation_and_validation_never_exceed_two_http_attempts(self):
        invalid = {"questions": [{"question": "What?", "options": ["A", "B", "C", "D"],
                                 "correct_index": 0, "explanation": "Unsupported.",
                                 "source_quote": "Invented reference"}]}
        cases = [
            [response(status=400), completion({}, finish="length")],
            [response(status=500), completion(invalid)],
            [completion(invalid), completion(invalid)],
            [requests.Timeout(), requests.Timeout()],
        ]
        for replies in cases:
            with self.subTest(replies=replies):
                service, session = self.make_service(*replies)
                service.feature = "quiz"
                with self.assertRaises(GroqError):
                    run_task("quiz", SOURCE, service=service, question_count=2)
                self.assertEqual(session.request.call_count, 2)
                self.assertTrue(all(c.args[0] == "POST" for c in session.request.call_args_list))

    def test_quiz_budget_is_per_batch_and_success_does_not_probe_or_retry(self):
        service, session = self.make_service()
        service._max_completion_tokens = 1024
        counter = 0

        def reply(method, url, **kwargs):
            nonlocal counter
            import re

            prompt = kwargs["json"]["messages"][0]["content"]
            ask = int(re.search(r"exactly (\d+)", prompt).group(1))
            questions = []
            for _ in range(ask):
                counter += 1
                questions.append({
                    "question": f"Earth question {counter}: what does Earth orbit?",
                    "options": ["Sun", "Moon", "Mars", "Venus"], "correct_index": 0,
                    "explanation": "The Earth orbits the Sun.", "source_refs": ["S1"],
                })
            return completion({"questions": questions})

        session.request.side_effect = reply
        result = run_task("quiz", SOURCE, service=service, question_count=5)
        self.assertEqual(len(result["questions"]), 5)
        self.assertEqual(session.request.call_count, 3)

    @override_settings(GROQ_FEATURE_FALLBACK_MODELS={"analysis": ["fallback", "third"]})
    def test_analysis_quality_fallback_shares_transport_budget(self):
        service, session = self.make_service(
            response(status=500),
            completion({"summary": "Bad", "source_quote": "Invented reference"}),
        )
        service.feature = "analysis"
        with self.assertRaises(GroqError):
            run_task("analysis", SOURCE, service=service)
        self.assertEqual(session.request.call_count, 2)

    @override_settings(GROQ_FEATURE_FALLBACK_MODELS={"quiz": ["fallback", "third"]})
    def test_two_provider_429s_defer_without_third_model_or_immediate_replay(self):
        service, session = self.make_service(
            response(status=429, headers={"Retry-After": "3"}),
            response(status=429, headers={"Retry-After": "7"}),
        )
        service.feature = "quiz"
        service.sleep = Mock()
        with self.assertRaises(GroqError) as error:
            run_task("quiz", SOURCE, service=service, question_count=2)
        self.assertEqual(error.exception.code, "rate_limited")
        # Fail-fast policy: non-last models no longer sleep-retry a 429
        # in-request; the soonest genuine retry (3s) wins over the later
        # model's 7s when the budget stops the chain.
        self.assertEqual(error.exception.retry_after, 3)
        self.assertEqual(session.request.call_count, 2)
        service.sleep.assert_not_called()


class WorkflowTests(SimpleTestCase):
    def test_three_languages_and_all_features_use_service(self):
        fixtures = {
            "analysis": {"summary": "Summary", "source_quote": QUOTE,
                         "concepts": [{"title": "Orbit", "detail": "Sun", "source_quote": QUOTE}],
                         "revision_notes": [{"title": "Remember", "detail": "Sun", "source_quote": QUOTE}]},
            "quiz": {"questions": [{"question": "What?", "options": ["Sun", "Moon", "Mars", "Venus"],
                                    "correct_index": 0, "explanation": "Orbit", "source_quote": QUOTE}]},
            "tutor": {"answer": "The Sun", "source_quote": QUOTE},
            "explanation": {"explanation": "The Sun", "source_quote": QUOTE},
        }
        for kind in ("weaknesses", "study_plan", "follow_ups", "recommendations"):
            fixtures[kind] = {"items": [{"title": "Orbit", "detail": "Review", "source_quote": QUOTE}]}
        for language in ("en", "fr", "ar"):
            for kind, fixture in fixtures.items():
                with self.subTest(language=language, kind=kind):
                    service = Mock()
                    service.chat.return_value = fixture
                    result = run_task(kind, SOURCE, language, details="Question", service=service)
                    self.assertEqual(result, fixture)
                    system, prompt = service.chat.call_args.args
                    self.assertIn({"en": "English", "fr": "French", "ar": "Arabic"}[language], system)
                    self.assertIn(SOURCE, prompt)
                    self.assertTrue(service.chat.call_args.kwargs["structured"])

    def test_rejects_invented_quotes_and_incomplete_quiz(self):
        service = Mock()
        service.chat.return_value = {"answer": "The Sun", "source_quote": "invented reference"}
        with self.assertRaises(GroqError) as context:
            run_task("tutor", SOURCE, details="Question", service=service)
        self.assertEqual(context.exception.code, "ungrounded_citation")
        self.assertEqual(service.chat.call_count, 2)
        service.chat.return_value = {"questions": [{"question": "Question", "options": ["A"],
                                                     "correct_index": 0, "explanation": "Why",
                                                     "source_quote": QUOTE}]}
        with self.assertRaises(GroqError):
            run_task("quiz", SOURCE, service=service)

    def test_language_specific_responses_keep_original_source_quote(self):
        answers = {"en": "The Earth orbits the Sun.",
                   "fr": "La Terre tourne autour du Soleil.",
                   "ar": "تدور الأرض حول الشمس."}
        for language, answer in answers.items():
            with self.subTest(language=language):
                service = Mock()
                service.chat.return_value = {"answer": answer, "source_quote": QUOTE}
                self.assertEqual(
                    run_task("tutor", SOURCE, language, details="What does Earth orbit?", service=service),
                    {"answer": answer, "source_quote": QUOTE},
                )

    def test_pdf_whitespace_punctuation_and_typography_become_verbatim_excerpts(self):
        source = "The Earth,\norbits the Sun. L’eau nourrit la plante."
        service = Mock()
        service.chat.return_value = {
            "summary": "Earth and plants.",
            "source_quote": "The Earth orbits the Sun.",
            "concepts": [{"title": "Orbit", "detail": "Earth orbits.",
                          "source_quote": "The Earth orbits the Sun"}],
            "revision_notes": [{"title": "Water", "detail": "Plants need water.",
                                "source_quote": "L'eau nourrit la plante."}],
            "key_definitions": [{"term": "Orbit", "definition": "Path around the Sun.",
                                 "source_quote": "The Earth orbits the Sun"}],
        }
        result = run_task("analysis", source, service=service)
        for citation in [result["source_quote"], result["concepts"][0]["source_quote"],
                         result["revision_notes"][0]["source_quote"]]:
            self.assertIn(citation, source)
        self.assertIn("\n", result["source_quote"])
        self.assertIn("’", result["revision_notes"][0]["source_quote"])
        self.assertEqual(service.chat.call_count, 1)

    def test_retry_after_hallucinated_citation_recovers_without_faking_a_source(self):
        service = Mock()
        service.chat.side_effect = [
            {"answer": "The Moon", "source_quote": "Invented reference"},
            {"answer": "The Sun", "source_quote": QUOTE},
        ]
        result = run_task("tutor", SOURCE, details="What does Earth orbit?", service=service)
        self.assertEqual(result["source_quote"], QUOTE)
        self.assertEqual(service.chat.call_count, 2)
        self.assertIn("previous answer cited a passage", service.chat.call_args.args[0])

    def test_numeric_citation_must_not_change_quantity_or_match_inside_number(self):
        service = Mock()
        service.chat.return_value = {"answer": "A dose", "source_quote": "Dose 50 mg"}
        with self.assertRaises(GroqError) as context:
            run_task("tutor", "Dose 5.0 mg", details="What dose?", service=service)
        self.assertEqual(context.exception.code, "ungrounded_citation")
        service.chat.return_value = {"answer": "A dose", "source_quote": "5%"}
        with self.assertRaises(GroqError):
            run_task("tutor", "The concentration is 15%", details="What concentration?", service=service)
