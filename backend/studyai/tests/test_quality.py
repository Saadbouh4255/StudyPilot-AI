import hashlib
import json
import re
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import Client, TestCase

from studyai.groq import GroqError
from studyai.models import Course
from studyai.workflows import run_task

QUOTE = "Gravity keeps planets in orbit."
SOURCE = "Gravity keeps planets in orbit. Mass attracts mass across distance."


def make_course(user, content=SOURCE, analysis=None, state="ready"):
    return Course.objects.create(
        owner=user, title="Physics", content=content,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        language="en",
        analysis=analysis if analysis is not None else {
            "summary": "s", "source_quote": QUOTE,
            "concepts": [{"title": "Gravity", "detail": "Attraction.", "source_quote": QUOTE}],
            "revision_notes": [{"title": "N", "detail": "D.", "source_quote": QUOTE}],
        },
        analysis_state=state, analysis_progress=1, analysis_total=1)


class CitationRecoveryTests(TestCase):
    def test_cited_passage_split_mid_word_is_accepted(self):
        from studyai.workflows import _passage_index, _validate_item

        source = "gravity planets orbit " * 40
        passages = _passage_index(source)
        split_pid = None
        for pid, text in passages.items():
            position = source.find(text)
            if position > 0 and source[position - 1].isalnum() and text[0].isalnum():
                split_pid = pid
                break
        self.assertIsNotNone(split_pid)
        item = {"title": "Gravity", "detail": "gravity planets orbit",
                "source_refs": [split_pid]}
        _validate_item(item, ("title", "detail", "source_quote"), source, passages)
        self.assertEqual(item["source_quote"], passages[split_pid])

    def test_refs_are_normalized_and_support_uses_union(self):
        from studyai.workflows import _passage_index, _validate_item

        source = "Alpha passage about gravity planets.\n\nBeta passage about slicing strings."
        passages = _passage_index(source)
        item = {"title": "Slicing", "detail": "slicing strings practice",
                "source_refs": ["[S1]", "s2"]}
        _validate_item(item, ("title", "detail", "source_quote"), source, passages)
        self.assertEqual(item["source_refs"], ["S1", "S2"])
        self.assertEqual(item["source_quote"], passages["S1"])

    def test_quote_recovery_requires_high_token_coverage(self):
        from studyai.workflows import _passage_index, _validate_item

        source = "Gravity keeps planets in orbit. Mass attracts mass across distance."
        passages = _passage_index(source)
        item = {"title": "Gravity", "detail": "gravity planets orbit",
                "source_quote": "gravity keeps planets orbiting mass"}
        _validate_item(item, ("title", "detail", "source_quote"), source, passages)
        self.assertEqual(item["source_quote"], passages["S1"])
        bad = {"title": "Quantum", "detail": "quantum photons entanglement",
               "source_quote": "quantum photons entanglement laboratory"}
        with self.assertRaises(GroqError):
            _validate_item(bad, ("title", "detail", "source_quote"), source, passages)

    def test_teachback_without_any_citation_completes_as_general_when_topic_is_outside_course(self):
        # Reproduces the exact failure: model returns complete JSON with
        # empty source_refs and no source_quote (finish_reason=stop), because
        # the explained topic is not in the course passages.
        service = Mock()
        service.chat.return_value = {
            "answer": "Les attributs ne sont pas obligatoirement publics.",
            "source_refs": [],
            "feedback": "Vous avez correctement identifié le rôle de l'encapsulation, mais tous les attributs ne sont pas publics.",
            "follow_up_question": "Comment indiquer qu'un attribut est destiné à être privé ?",
        }
        result = run_task("teach_back", SOURCE, "fr", details="L'encapsulation signifie que tout est public.", service=service)
        self.assertEqual(result["source_quote"], "")
        self.assertEqual(result["basis"], "general")
        self.assertIn("privé", result["follow_up_question"])

    def test_teachback_recovers_supporting_passage_when_model_cites_nothing(self):
        service = Mock()
        service.chat.return_value = {
            "answer": "Gravity keeps planets in orbit.",
            "feedback": "Gravity keeps planets in orbit correctly.",
            "follow_up_question": "What attracts mass across distance?",
        }
        result = run_task("teach_back", SOURCE, "en", details="Gravity keeps planets in orbit.", service=service)
        self.assertEqual(result["source_quote"], SOURCE)
        self.assertEqual(result["basis"], "course")

    def test_teachback_missing_follow_up_is_rejected(self):
        service = Mock()
        service.chat.return_value = {
            "answer": "Gravity keeps planets in orbit.",
            "source_refs": ["S1"], "feedback": "Correct.",
        }
        with self.assertRaises(GroqError):
            run_task("teach_back", SOURCE, "en", details="Gravity.", service=service)

    def test_run_task_weaknesses_recovers_citation_to_split_passage(self):
        from studyai.workflows import _passage_index

        source = "gravity planets orbit attraction mass " * 30
        passages = _passage_index(source)
        pid = list(passages)[1]
        service = Mock()
        service.chat.return_value = {"items": [{
            "title": "Gravity", "detail": "gravity planets orbit attraction",
            "source_refs": [pid]}]}
        result = run_task("weaknesses", source, "en", service=service)
        self.assertEqual(result["items"][0]["source_quote"], passages[pid])


class AdaptiveQuizBatchTests(TestCase):
    def test_full_budget_keeps_default_batch_and_context(self):
        from studyai.course_processing import _adaptive_quiz_batch

        # With the gate-aligned estimate (2.5 chars/token + 2,600-char fixed
        # overhead), a full 8,000-token bucket fits ask=9 only with the
        # context sliced to 5,650 chars — previously the optimistic /3.5
        # estimate claimed a fit the scheduler gate then always deferred.
        ask, cap = _adaptive_quiz_batch(9, 8000, 8000, 2500, details_chars=500)
        self.assertEqual(ask, 9)
        self.assertEqual(cap, 5650)

    def test_unknown_budget_keeps_default_batch(self):
        from studyai.course_processing import _adaptive_quiz_batch

        self.assertEqual(_adaptive_quiz_batch(9, 8000, None, 2500), (9, None))

    def test_drained_bucket_shrinks_batch_and_context(self):
        from studyai.course_processing import _adaptive_quiz_batch

        ask, cap = _adaptive_quiz_batch(9, 8000, 3679, 2500, details_chars=500)
        self.assertEqual(ask, 1)
        self.assertEqual(cap, 1500)
        # Gate-aligned estimate shrinks further than the old optimistic one:
        # ask=3 with a 1,750-char slice is what truly fits 6,000 remaining.
        ask, cap = _adaptive_quiz_batch(9, 8000, 6000, 2500, details_chars=500)
        self.assertEqual(ask, 3)
        self.assertEqual(cap, 1750)

    def test_slice_window_is_verbatim_and_rotates(self):
        from studyai.course_processing import _slice_context_window

        text = "".join(f"line {i}\n" for i in range(200))
        first = _slice_context_window(text, 500, 0)
        second = _slice_context_window(text, 500, 1)
        self.assertIn(first, text)
        self.assertIn(second, text)
        self.assertNotEqual(first, second)
        self.assertLessEqual(len(first), 500)


class GreetingTutorTests(TestCase):
    def test_greeting_answer_needs_no_source_quote(self):
        service = Mock()
        service.chat.return_value = {"answer": "Bonjour ! Comment puis-je vous aider ?", "source_quote": ""}
        result = run_task("tutor", SOURCE, "fr", details="Bonjour", service=service)
        self.assertEqual(result["source_quote"], "")

    def test_non_greeting_answer_still_requires_quote(self):
        service = Mock()
        service.chat.return_value = {"answer": "Gravity is a force described in detail here.", "source_quote": ""}
        with self.assertRaises(GroqError):
            run_task("tutor", SOURCE, "en", details="What is gravity?", service=service)


class UncappedDefinitionsTests(TestCase):
    def test_all_definitions_extracted_without_numeric_cap(self):
        definitions = [
            {"term": f"Term{i}", "definition": f"Short definition {i}.", "source_quote": QUOTE}
            for i in range(12)
        ]
        service = Mock()
        service.chat.return_value = {
            "summary": "s", "source_quote": QUOTE,
            "concepts": [{"title": "Gravity", "detail": "Attraction.", "source_quote": QUOTE}],
            "revision_notes": [{"title": "N", "detail": "D.", "source_quote": QUOTE}],
            "key_definitions": definitions,
        }
        result = run_task("analysis", SOURCE, "en", service=service)
        self.assertEqual(len(result["key_definitions"]), 12)
        prompt_system = service.chat.call_args.args[0]
        self.assertNotIn("3-6 essential", prompt_system)


class SmartQuizTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pass12345")
        self.client.force_login(self.user)
        concepts = [{"title": f"Concept{i}", "detail": "D.", "source_quote": QUOTE} for i in range(10)]
        self.course = make_course(self.user, analysis={
            "summary": "s", "source_quote": QUOTE, "concepts": concepts,
            "revision_notes": [{"title": "N", "detail": "D.", "source_quote": QUOTE}],
        })

    def _fake_service(self):
        counter = {"n": 0}

        def fake_chat(system, prompt, context=None, structured=True, **kw):
            ask = int(re.search(r"exactly (\d+)", system).group(1))
            start = counter["n"]
            counter["n"] += ask
            return {"questions": [{
                "question": f"Smart question {i} about gravity?",
                "options": [f"A{i}", f"B{i}", f"C{i}", f"D{i}"],
                "correct_index": i % 4,
                "explanation": f"Because gravity topic {i}.",
                "source_quote": QUOTE,
            } for i in range(start, start + ask)]}

        service = Mock()
        service.chat.side_effect = fake_chat
        return service

    def test_smart_quiz_uses_ai_planned_count_and_topics(self):
        plan = {"question_count": 13, "topics": [f"Topic {i}" for i in range(13)]}
        with patch("studyai.views.run_smart_plan", return_value=plan), \
                patch("studyai.views.get_service", return_value=self._fake_service()):
            res = self.client.post("/api/quiz/generate/", data=json.dumps(
                {"course_id": str(self.course.id), "smart": True}), content_type="application/json")
        self.assertEqual(res.status_code, 202, res.content)  # >5 -> background job
        data = res.json()
        self.assertEqual(data["requested_count"], 13)
        self.assertEqual(data["difficulty"], "mixed")
        self.assertEqual(data["coverage"], "entire_course")
        self.assertTrue(data["smart"])

    def test_smart_quiz_falls_back_to_content_heuristic_when_plan_unusable(self):
        # 10 concepts + 0 definitions + 1 revision note = 11 examinable units.
        with patch("studyai.views.run_smart_plan", side_effect=GroqError("invalid_response", "bad plan")), \
                patch("studyai.views.get_service", return_value=self._fake_service()):
            res = self.client.post("/api/quiz/generate/", data=json.dumps(
                {"course_id": str(self.course.id), "smart": True}), content_type="application/json")
        self.assertEqual(res.status_code, 202, res.content)
        self.assertEqual(res.json()["requested_count"], 11)
        self.assertTrue(res.json()["smart"])

    def test_smart_plan_clamps_count_and_dedupes_topics(self):
        from studyai.workflows import run_smart_plan

        service = Mock()
        service.chat.return_value = {"question_count": 999, "topics": ["Gravity", "gravity", "Orbits", "", 42]}
        plan = run_smart_plan(SOURCE, "en", service=service, known_titles=["Gravity"])
        self.assertEqual(plan["question_count"], 50)
        self.assertEqual(plan["topics"], ["Gravity", "Orbits"])
        service.chat.return_value = {"question_count": 2, "topics": []}
        self.assertEqual(run_smart_plan(SOURCE, "en", service=service)["question_count"], 5)
        service.chat.return_value = {"question_count": "many", "topics": []}
        with self.assertRaises(GroqError):
            run_smart_plan(SOURCE, "en", service=service)


class ExamRescueFillTests(TestCase):
    def test_underfilled_exam_plan_rejected_for_regeneration(self):
        from studyai.workflows import _validate

        result = {
            "plan": [], "available_minutes": 120,
            "exam_at": "2026-12-20T09:00:00Z", "timezone": "UTC",
            "tasks": [
                {"task_type": "review", "detail": "Revise variables.", "duration_minutes": 30, "status": "pending"},
                {"task_type": "quiz", "detail": "Quiz on loops.", "duration_minutes": 20, "status": "pending"},
                {"task_type": "teach_back", "detail": "Explain conditions.", "duration_minutes": 20, "status": "pending"},
            ],
        }
        with self.assertRaises(GroqError):
            _validate(result, "exam_rescue", SOURCE)

    def test_well_filled_exam_plan_with_breaks_accepted(self):
        from studyai.workflows import _validate

        result = {
            "plan": [], "available_minutes": 120,
            "exam_at": "2026-12-20T09:00:00Z", "timezone": "UTC",
            "tasks": [
                {"task_type": "review", "detail": "Revise variables.", "duration_minutes": 40, "status": "pending"},
                {"task_type": "rest", "detail": "Short break.", "duration_minutes": 10, "status": "pending"},
                {"task_type": "quiz", "detail": "Quiz on loops.", "duration_minutes": 30, "status": "pending"},
                {"task_type": "teach_back", "detail": "Explain conditions.", "duration_minutes": 30, "status": "pending"},
                {"task_type": "rest", "detail": "Short break.", "duration_minutes": 10, "status": "pending"},
            ],
        }
        validated = _validate(result, "exam_rescue", SOURCE)
        self.assertEqual(sum(t["duration_minutes"] for t in validated["tasks"]), 120)


class PassageCitationTests(TestCase):
    def test_background_analysis_uses_one_alternate_without_extra_validation_calls(self):
        from studyai.groq import GroqService

        primary = GroqService(key="test", model="primary", feature="analysis")
        alternate = Mock()
        alternate.chat.return_value = {
            "summary": "Gravity summary.", "source_quote": QUOTE,
            "concepts": [{"title": "Gravity", "detail": "Attraction.", "source_quote": QUOTE}],
            "revision_notes": [{"title": "Gravity", "detail": "Review gravity.", "source_quote": QUOTE}],
            "key_definitions": [{"term": "Gravity", "definition": "Attraction.", "source_quote": QUOTE}],
        }
        with patch.object(primary, "_model_chain", return_value=["primary", "alternate", "third"]), \
                patch.object(primary, "with_model", return_value=alternate) as sibling, \
                patch.object(primary, "chat", side_effect=GroqError("ungrounded_citation", "Unsupported.")) as chat:
            result = run_task("analysis", SOURCE, "en", service=primary)
        self.assertEqual(result["summary"], "Gravity summary.")
        sibling.assert_called_once_with("alternate")
        self.assertEqual(chat.call_count + alternate.chat.call_count, 2)

    def test_background_analysis_stops_after_two_invalid_responses(self):
        from studyai.groq import GroqService

        primary = GroqService(key="test", model="primary", feature="analysis")
        alternate = Mock()
        alternate.chat.side_effect = GroqError("ungrounded_citation", "Unsupported.")
        with patch.object(primary, "_model_chain", return_value=["primary", "alternate", "third"]), \
                patch.object(primary, "with_model", return_value=alternate), \
                patch.object(primary, "chat", side_effect=GroqError("ungrounded_citation", "Unsupported.")) as chat:
            with self.assertRaises(GroqError):
                run_task("analysis", SOURCE, "en", service=primary)
        self.assertEqual(chat.call_count + alternate.chat.call_count, 2)

    def test_passage_index_splits_lines_and_resolves_verbatim(self):
        from studyai.workflows import _passage_index

        text = "Gravity keeps planets in orbit.\nMass attracts mass.\n\nOrbits are paths shaped by gravity."
        passages = _passage_index(text)
        self.assertEqual(list(passages), ["S1", "S2"])
        for passage_text in passages.values():
            self.assertIn(passage_text, text)

    def test_run_task_resolves_source_refs_to_verbatim_passage(self):
        from studyai.workflows import _passage_index

        passages = _passage_index(SOURCE)
        service = Mock()
        first_id = next(iter(passages))
        service.chat.return_value = {
            "summary": "Gravity summary.", "source_refs": [first_id],
            "concepts": [{"title": "Gravity", "detail": "Gravity attracts masses.", "source_refs": [first_id]}],
            "revision_notes": [{"title": "N", "detail": "Mass attracts.", "source_refs": [first_id]}],
            "key_definitions": [{"term": "Gravity", "definition": "Attraction between masses.", "source_refs": [first_id]}],
        }
        result = run_task("analysis", SOURCE, "en", service=service)
        self.assertEqual(result["source_quote"], passages[first_id])
        self.assertEqual(result["concepts"][0]["source_quote"], passages[first_id])

    def test_unknown_or_unsupported_ref_rejected(self):
        from studyai.workflows import _validate

        bad_ref = {"answer": "Gravity stuff.", "source_refs": ["S99"]}
        with self.assertRaises(GroqError):
            _validate(bad_ref, "tutor", SOURCE, {"S1": "Gravity keeps planets in orbit."})
        unrelated = {"answer": "Quantum chromodynamics confines quarks inside hadrons.", "source_refs": ["S1"]}
        with self.assertRaises(GroqError):
            _validate(unrelated, "tutor", SOURCE, {"S1": "Gravity keeps planets in orbit."})


class PassageToleranceTests(TestCase):
    def test_single_unsupported_definition_dropped_others_kept(self):
        from studyai.workflows import _passage_index, _validate

        source = "Gravity keeps planets in orbit.\n\nMass attracts mass across distance."
        passages = _passage_index(source)
        result = {
            "summary": "Gravity summary.", "source_refs": ["S1"],
            "concepts": [{"title": "Gravity", "detail": "Gravity attracts masses.", "source_refs": ["S1"]}],
            "revision_notes": [{"title": "N", "detail": "Mass attracts.", "source_refs": ["S2"]}],
            "key_definitions": [
                {"term": "Gravity", "definition": "Attraction between masses.", "source_refs": ["S1"]},
                {"term": "Quantum", "definition": "Unrelated quantum chromodynamics.", "source_refs": ["S1"]},
            ],
        }
        validated = _validate(result, "analysis", source, passages)
        self.assertEqual(len(validated["key_definitions"]), 1)
        self.assertEqual(validated["key_definitions"][0]["term"], "Gravity")

    def test_majority_unsupported_still_rejected(self):
        from studyai.workflows import _passage_index, _validate

        passages = _passage_index(SOURCE)
        result = {
            "summary": "Gravity summary.", "source_refs": ["S1"],
            "concepts": [{"title": "Gravity", "detail": "Gravity attracts masses.", "source_refs": ["S1"]}],
            "revision_notes": [{"title": "N", "detail": "Mass attracts.", "source_refs": ["S1"]}],
            "key_definitions": [
                {"term": "Quantum", "definition": "Quantum chromodynamics confines quarks.", "source_refs": ["S1"]},
                {"term": "Entanglement", "definition": "Quantum entanglement correlates particles.", "source_refs": ["S1"]},
            ],
        }
        with self.assertRaises(GroqError):
            _validate(result, "analysis", SOURCE, passages)


class ReanalyzeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pass12345")
        self.client.force_login(self.user)
        self.course = make_course(self.user)

    def _new_result(self):
        return {
            "summary": "Updated summary.", "source_quote": QUOTE,
            "concepts": [{"title": "Gravity", "detail": "Attraction.", "source_quote": QUOTE}],
            "revision_notes": [{"title": "N2", "detail": "D2.", "source_quote": QUOTE}],
            "key_definitions": [{"term": "Gravity", "definition": "Attraction between masses.", "source_quote": QUOTE}],
        }

    def test_short_course_reanalysis_replaces_analysis(self):
        with patch("studyai.views.run_task", return_value=self._new_result()) as mock_run:
            res = self.client.post(f"/api/courses/{self.course.id}/reanalyze/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 200, res.content)
        self.course.refresh_from_db()
        self.assertEqual(self.course.analysis["summary"], "Updated summary.")
        self.assertEqual(self.course.analysis["key_definitions"][0]["term"], "Gravity")
        self.assertEqual(mock_run.call_args.args[0], "analysis")

    def test_failed_reanalysis_preserves_existing_analysis(self):
        old = dict(self.course.analysis)
        with patch("studyai.views.run_task", side_effect=GroqError("rate_limited", "busy", 429, retry_after=30)):
            res = self.client.post(f"/api/courses/{self.course.id}/reanalyze/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 429)
        self.course.refresh_from_db()
        self.assertEqual(self.course.analysis, old)
        self.assertEqual(self.course.analysis_state, "ready")

    def test_long_course_reanalysis_queues_and_preserves_old_analysis(self):
        long_content = SOURCE + " Extra material." * 8000
        course = make_course(self.user, content=long_content)
        old = dict(course.analysis)
        res = self.client.post(f"/api/courses/{course.id}/reanalyze/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 202, res.content)
        course.refresh_from_db()
        self.assertEqual(course.analysis_state, "queued")
        self.assertEqual(course.analysis, old)
        self.assertEqual(course.analysis_parts, [])

    def test_reanalysis_ownership_and_state_guards(self):
        other = User.objects.create_user(username="bob", password="pass12345")
        other_course = make_course(other)
        res = self.client.post(f"/api/courses/{other_course.id}/reanalyze/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 404)
        busy = make_course(self.user, content=SOURCE + "unique busy content", state="queued")
        res = self.client.post(f"/api/courses/{busy.id}/reanalyze/", data="{}", content_type="application/json")
        self.assertEqual(res.status_code, 409)
