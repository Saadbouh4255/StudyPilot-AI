"""Mistake Detective corrective-practice tracking.

Regression suite for: completing a corrective practice quiz must not
replace/overwrite the original quiz's mistakes. Each corrective quiz
is linked to one original wrong answer; that mistake moves
unresolved → in_progress → corrected (≥75%) independently, all other
mistakes and attempts stay intact, and no provider call is spent on
already-saved diagnoses. Provider is always mocked.
"""
import hashlib
import json
from unittest.mock import Mock, patch

from django.contrib.auth.models import User
from django.test import Client, TestCase

from studyai.models import (
    Course, MistakeCase, MistakeObservation, Quiz, QuizAttempt,
)

SOURCE = "Gravity keeps planets in orbit. Mass attracts mass across distance."


def _question(text, correct_index, quote):
    return {
        "question": text,
        "options": ["Wind", "Gravity", "Mass", "Sound"],
        "correct_index": correct_index,
        "explanation": quote,
        "source_quote": quote,
    }


def _corrective_payload():
    return {"questions": [
        _question(f"Practice question {i + 1}: what attracts mass?", 1, SOURCE)
        for i in range(4)
    ]}


class MistakeCorrectiveTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="learner3", password="pass12345")
        self.other = User.objects.create_user(username="outsider3", password="pass12345")
        self.client.login(username="learner3", password="pass12345")
        self.course = Course.objects.create(
            owner=self.user, title="Physics", content=SOURCE,
            content_hash=hashlib.sha256(SOURCE.encode()).hexdigest(),
            language="en",
            analysis={
                "summary": "s", "source_quote": "Gravity keeps planets in orbit.",
                "concepts": [{"title": "Gravity", "detail": "Mass attracts mass.",
                              "source_quote": "Gravity keeps planets in orbit."}],
                "revision_notes": [], "key_definitions": [],
            },
            analysis_state="ready", analysis_progress=1, analysis_total=1)
        # Original attempt: q0 wrong, q1 correct, q2 wrong, q3 wrong.
        self.original_quiz = Quiz.objects.create(course=self.course, questions=[
            _question("What keeps planets in orbit?", 1, "Gravity keeps planets in orbit."),
            _question("What attracts mass?", 2, "Mass attracts mass across distance."),
            _question("Which force pulls masses together?", 2, "Mass attracts mass across distance."),
            _question("What shape is an orbit?", 1, "Gravity keeps planets in orbit."),
        ])
        self.original_attempt = QuizAttempt.objects.create(
            user=self.user, quiz=self.original_quiz,
            answers=[0, 2, 0, 3], correct=1, total=4)
        self.case_q0 = MistakeCase.objects.create(
            user=self.user, originating_attempt=self.original_attempt,
            question_index=0, hypothesis="May credit moving air for orbits.",
            supporting_quotes=["Gravity keeps planets in orbit."], confidence="low")
        MistakeObservation.objects.create(
            case=self.case_q0, attempt=self.original_attempt, question_index=0,
            selected_option=0, is_correct=False)

    # -- helpers ------------------------------------------------------
    def _post(self, path, payload):
        return self.client.post(
            path, data=json.dumps(payload), content_type="application/json")

    def _generate_corrective(self, question_index, case_id=None, attempt_id=None):
        payload = {
            "course_id": str(self.course.id), "question_count": 4,
            "difficulty": "mixed", "coverage": "weak_points",
            "attempt_id": str(attempt_id or self.original_attempt.id),
            "question_index": question_index,
            "details": "Corrective practice for a missed question.",
        }
        if case_id:
            payload["mistake_case_id"] = str(case_id)
        with patch("studyai.views.run_task", return_value=_corrective_payload()) as mock_run, \
                patch("studyai.views.get_service", return_value=Mock()):
            res = self._post("/api/quiz/corrective/", payload)
        self.assertEqual(res.status_code, 200, res.content)
        mock_run.assert_called_once()
        return res.json()

    def _submit(self, quiz_id, answers):
        res = self._post("/api/quiz/submit/", {"quiz_id": str(quiz_id), "answers": answers})
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()

    def _detective(self, **params):
        res = self.client.get("/api/mistake-detective/", params)
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()

    @staticmethod
    def _statuses(data):
        return {item["question_index"]: item["status"] for item in data["wrong_items"]}

    # -- the complete workflow ----------------------------------------
    def test_corrective_sessions_never_replace_original_mistakes(self):
        # Baseline: 3 mistakes, all unresolved, original is the default.
        data = self._detective()
        self.assertEqual(data["selected_attempt"]["id"], str(self.original_attempt.id))
        self.assertEqual((data["wrong_count"], data["corrected_count"], data["remaining_count"]), (3, 0, 3))
        self.assertEqual(self._statuses(data), {0: "unresolved", 2: "unresolved", 3: "unresolved"})

        # Session 1 for q0: partial success (2/4) → in_progress only.
        first = self._generate_corrective(0, case_id=self.case_q0.id)
        self.assertEqual(first["corrective_for"], {
            "attempt_id": str(self.original_attempt.id), "question_index": 0,
            "mistake_case_id": str(self.case_q0.id)})
        quiz1 = Quiz.objects.get(id=first["quiz_id"])
        self.assertEqual(quiz1.corrective_origin_attempt_id, self.original_attempt.id)
        self.assertEqual(quiz1.corrective_question_index, 0)
        result1 = self._submit(first["quiz_id"], [1, 1, 0, 0])
        self.assertEqual(result1["mistake_status"], "in_progress")
        self.assertEqual(result1["corrective_for"]["question_index"], 0)

        # The corrective attempt has 2 NEW wrong answers and is the most
        # recent attempt — but the default view must stay the original.
        data = self._detective()
        self.assertEqual(data["selected_attempt"]["id"], str(self.original_attempt.id))
        self.assertEqual(self._statuses(data), {0: "in_progress", 2: "unresolved", 3: "unresolved"})
        self.assertEqual((data["wrong_count"], data["corrected_count"], data["remaining_count"]), (3, 0, 3))
        attempts = {a["id"]: a for a in data["attempts"]}
        corrective_attempt = attempts[result1["attempt_id"]]
        self.assertTrue(corrective_attempt["is_corrective"])
        self.assertEqual(corrective_attempt["corrective_for"], {
            "attempt_id": str(self.original_attempt.id), "question_index": 0})
        self.assertFalse(attempts[str(self.original_attempt.id)]["is_corrective"])
        # Course mistake total counts original attempts only.
        self.assertEqual(data["courses"][0]["wrong_count"], 3)

        # Case q0: not resolved yet, observations recorded per question.
        self.case_q0.refresh_from_db()
        self.assertFalse(self.case_q0.resolved)
        corrective_obs = MistakeObservation.objects.filter(
            case=self.case_q0, attempt_id=result1["attempt_id"]).order_by("question_index")
        self.assertEqual([o.is_correct for o in corrective_obs], [True, True, False, False])

        # Session 2 for q0 (successive): 3/4 → corrected, case resolved.
        second = self._generate_corrective(0, case_id=self.case_q0.id)
        result2 = self._submit(second["quiz_id"], [1, 1, 1, 0])
        self.assertEqual(result2["mistake_status"], "corrected")
        self.case_q0.refresh_from_db()
        self.assertTrue(self.case_q0.resolved)
        self.assertEqual(str(self.case_q0.verified_attempt_id), result2["attempt_id"])
        self.assertIn("3/4", self.case_q0.resolution)

        # Idempotent resubmit: no duplicate observations, still corrected.
        obs_before = MistakeObservation.objects.filter(case=self.case_q0).count()
        again = self._submit(second["quiz_id"], [0, 0, 0, 0])
        self.assertTrue(again["already_submitted"])
        self.assertEqual(again["mistake_status"], "corrected")
        self.assertEqual(MistakeObservation.objects.filter(case=self.case_q0).count(), obs_before)

        data = self._detective(attempt_id=str(self.original_attempt.id))
        self.assertEqual(self._statuses(data), {0: "corrected", 2: "unresolved", 3: "unresolved"})
        self.assertEqual((data["wrong_count"], data["corrected_count"], data["remaining_count"]), (3, 1, 2))
        self.assertEqual(data["wrong_items"][0]["corrective"], {
            "attempts": 2, "best_correct": 3, "best_total": 4})
        self.assertIsNone(data["wrong_items"][1]["corrective"])

        # q2 has NO diagnosed case: status still derives from its linked
        # corrective attempt (4/4), without creating a diagnosis.
        third = self._generate_corrective(2)
        result3 = self._submit(third["quiz_id"], [1, 1, 1, 1])
        self.assertEqual(result3["mistake_status"], "corrected")
        self.assertFalse(MistakeCase.objects.filter(
            originating_attempt=self.original_attempt, question_index=2).exists())
        data = self._detective(attempt_id=str(self.original_attempt.id))
        self.assertEqual(self._statuses(data), {0: "corrected", 2: "corrected", 3: "unresolved"})
        self.assertEqual((data["corrected_count"], data["remaining_count"]), (2, 1))

        # The corrective attempt itself remains explicitly accessible.
        data = self._detective(attempt_id=result3["attempt_id"])
        self.assertEqual(data["selected_attempt"]["id"], result3["attempt_id"])
        self.assertEqual(data["wrong_count"], 0)

        # Original attempt and quiz untouched throughout.
        self.original_attempt.refresh_from_db()
        self.assertEqual(self.original_attempt.answers, [0, 2, 0, 3])
        self.assertEqual(QuizAttempt.objects.filter(user=self.user).count(), 4)

    def test_attempt_payload_labels_quiz_title_type_and_date(self):
        # Original quiz is the first created for this course → "Quiz 1".
        data = self._detective()
        selected = data["selected_attempt"]
        self.assertEqual(selected["quiz_title"], "Quiz 1")
        self.assertEqual(selected["quiz_type"], "original")
        self.assertEqual(selected["quiz_created_at"],
                         self.original_quiz.created_at.isoformat())
        self.assertEqual(selected["correct"], 1)

        generated = self._generate_corrective(0, case_id=self.case_q0.id)
        result = self._submit(generated["quiz_id"], [1, 1, 0, 0])
        corrective_quiz = Quiz.objects.get(id=generated["quiz_id"])

        # Default selection is STILL the original quiz, and each attempt
        # is labelled with title/type/date/score for the selector.
        data = self._detective()
        self.assertEqual(data["selected_attempt"]["id"], str(self.original_attempt.id))
        attempts = {a["id"]: a for a in data["attempts"]}
        corrective = attempts[result["attempt_id"]]
        self.assertEqual(corrective["quiz_title"], "Quiz 2")
        self.assertEqual(corrective["quiz_type"], "corrective")
        self.assertEqual(corrective["quiz_created_at"], corrective_quiz.created_at.isoformat())
        self.assertEqual((corrective["correct"], corrective["total"]), (2, 4))
        self.assertEqual(corrective["corrective_for"], {
            "attempt_id": str(self.original_attempt.id), "question_index": 0})

        # Explicitly selecting the corrective attempt still works.
        data = self._detective(attempt_id=result["attempt_id"])
        self.assertEqual(data["selected_attempt"]["quiz_type"], "corrective")

    def test_invalid_corrective_links_rejected_without_provider_call(self):
        other_attempt = QuizAttempt.objects.create(
            user=self.other, quiz=self.original_quiz, answers=[0, 2, 0, 3],
            correct=1, total=4)
        bad_payloads = [
            # other user's attempt
            {"attempt_id": str(other_attempt.id), "question_index": 0},
            # attempt without question index
            {"attempt_id": str(self.original_attempt.id)},
            # question_index without attempt
            {"question_index": 0},
            # q1 was answered correctly — nothing to correct
            {"attempt_id": str(self.original_attempt.id), "question_index": 1},
            # out of range
            {"attempt_id": str(self.original_attempt.id), "question_index": 9},
            # unknown case id
            {"attempt_id": str(self.original_attempt.id), "question_index": 0,
             "mistake_case_id": "00000000-0000-0000-0000-000000000000"},
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                with patch("studyai.views.run_task") as mock_run, \
                        patch("studyai.views.get_service", return_value=Mock()):
                    res = self._post("/api/quiz/corrective/", {
                        "course_id": str(self.course.id), "details": "x", **payload})
                self.assertEqual(res.status_code, 400, res.content)
                mock_run.assert_not_called()

    def test_unlinked_corrective_practice_still_works(self):
        with patch("studyai.views.run_task", return_value=_corrective_payload()), \
                patch("studyai.views.get_service", return_value=Mock()):
            res = self._post("/api/quiz/corrective/", {
                "course_id": str(self.course.id),
                "details": "Missed question: What keeps planets in orbit?"})
        self.assertEqual(res.status_code, 200, res.content)
        quiz = Quiz.objects.get(id=res.json()["quiz_id"])
        self.assertIsNone(quiz.corrective_origin_attempt_id)
        self.assertIsNone(quiz.corrective_question_index)
        self.assertNotIn("corrective_for", res.json())

    def test_saved_diagnosis_reused_after_correction_without_provider_call(self):
        generated = self._generate_corrective(0, case_id=self.case_q0.id)
        self._submit(generated["quiz_id"], [1, 1, 1, 1])
        with patch("studyai.views.run_task") as mock_run, \
                patch("studyai.views.get_service", return_value=Mock()):
            res = self._post("/api/mistake-diagnosis/", {
                "course_id": str(self.course.id),
                "attempt_id": str(self.original_attempt.id), "question_index": 0})
            detective = self.client.get("/api/mistake-detective/")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(res.json()["cached"])
        self.assertEqual(res.json()["mistake_case_id"], str(self.case_q0.id))
        mock_run.assert_not_called()
        item = [i for i in detective.json()["wrong_items"] if i["question_index"] == 0][0]
        self.assertEqual(item["status"], "corrected")
        self.assertTrue(item["diagnosis"]["resolved"])
        self.assertEqual(item["diagnosis"]["hypothesis"], "May credit moving air for orbits.")
